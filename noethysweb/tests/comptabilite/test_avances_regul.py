# -*- coding: utf-8 -*-
"""Régularisation des avances : plusieurs régularisations successives doivent pouvoir
coexister pour une même personne sur un même compte."""

import datetime
import decimal

from django.test import TestCase
from django.urls import reverse

from core.models import ComptaAvance, ComptaOperation
from tests.comptabilite.test_verification_compta import ComptaFictiveMixin

D = decimal.Decimal


class TestRegularisationsSuccessives(ComptaFictiveMixin, TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()
        cls.avance_martin = ComptaAvance.objects.create(nom="MARTIN", structure=cls.structure)

    def setUp(self):
        self.client.force_login(self.comptable)

    def avance_payee(self, montant, libelle):
        """ Une dépense réglée personnellement par MARTIN, en attente de remboursement """
        return ComptaOperation.objects.create(
            compte=self.compte, avance=self.avance_martin, type="debit", montant=D(montant),
            libelle=libelle, date=datetime.date(2026, 3, 10), mode=self.mode)

    def regulariser(self, operations, date="10/04/2026", regul_id=""):
        reponse = self.client.post(reverse("exporter_avances"), {
            "operations[]": [operation.pk for operation in operations],
            "date": date,
            "mode_id": self.mode.pk,
            "regul_id": regul_id,
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        self.assertEqual(reponse.status_code, 200, reponse.content[:200])
        return reponse

    def regularisations(self):
        return ComptaOperation.objects.filter(regul_avance=True, avance=self.avance_martin).order_by("pk")

    def test_une_premiere_regularisation_cree_une_operation(self):
        operation = self.avance_payee("100.00", "Courses du camp")

        reponse = self.regulariser([operation])

        self.assertTrue(reponse.json()["success"])
        regul = self.regularisations().get()
        self.assertEqual(regul.montant, D("100.00"))
        # MARTIN a avancé l'argent : la régularisation le lui rembourse, c'est une dépense
        self.assertEqual(regul.type, "debit")
        operation.refresh_from_db()
        self.assertEqual(operation.remb_avance, regul.remb_avance)

    def test_deux_regularisations_pour_la_meme_personne_coexistent(self):
        """ Régression : la seconde régularisation écrasait la première """
        premiere = self.avance_payee("100.00", "Courses du camp")
        seconde = self.avance_payee("60.00", "Essence")
        self.regulariser([premiere])
        regul_1 = self.regularisations().get()

        self.regulariser([seconde], date="20/05/2026")

        self.assertEqual(self.regularisations().count(), 2, "la seconde régularisation a écrasé la première")
        regul_1.refresh_from_db()
        self.assertEqual(regul_1.montant, D("100.00"))
        self.assertEqual(regul_1.date, datetime.date(2026, 4, 10))
        premiere.refresh_from_db()
        self.assertEqual(premiere.remb_avance, regul_1.remb_avance,
                         "la première avance a été détachée de sa régularisation")

    def test_les_deux_regularisations_portent_le_bon_montant(self):
        premiere = self.avance_payee("100.00", "Courses du camp")
        seconde = self.avance_payee("60.00", "Essence")

        self.regulariser([premiere])
        self.regulariser([seconde], date="20/05/2026")

        montants = sorted(regul.montant for regul in self.regularisations())
        self.assertEqual(montants, [D("60.00"), D("100.00")])

    def test_modifier_une_regularisation_ne_cree_pas_de_doublon(self):
        premiere = self.avance_payee("100.00", "Courses du camp")
        autre = self.avance_payee("60.00", "Essence")
        self.regulariser([premiere])
        regul = self.regularisations().get()

        self.regulariser([premiere, autre], date="20/05/2026", regul_id=regul.pk)

        self.assertEqual(self.regularisations().count(), 1)
        regul.refresh_from_db()
        self.assertEqual(regul.montant, D("160.00"))
        self.assertEqual(regul.date, datetime.date(2026, 5, 20))

    def test_modifier_detache_les_operations_retirees_de_la_selection(self):
        premiere = self.avance_payee("100.00", "Courses du camp")
        autre = self.avance_payee("60.00", "Essence")
        self.regulariser([premiere, autre])
        regul = self.regularisations().get()

        self.regulariser([premiere], regul_id=regul.pk)

        autre.refresh_from_db()
        self.assertEqual(autre.remb_avance, 0)
        regul.refresh_from_db()
        self.assertEqual(regul.montant, D("100.00"))

    def test_une_regularisation_inaccessible_est_refusee(self):
        from core.models import CompteBancaire, Structure
        autre_structure = Structure.objects.create(nom="Autre groupe", actif=True)
        compte_etranger = CompteBancaire.objects.create(nom="Compte voisin", structure=autre_structure)
        regul_etrangere = ComptaOperation.objects.create(
            compte=compte_etranger, avance=self.avance_martin, type="debit", montant=D("10.00"),
            libelle="Regul voisine", date=datetime.date(2026, 3, 10), mode=self.mode,
            regul_avance=True, remb_avance=999)
        operation = self.avance_payee("100.00", "Courses du camp")

        reponse = self.regulariser([operation], regul_id=regul_etrangere.pk)

        self.assertFalse(reponse.json()["success"])
        regul_etrangere.refresh_from_db()
        self.assertEqual(regul_etrangere.montant, D("10.00"))

    def test_une_avance_deja_regularisee_n_est_plus_proposee(self):
        """ Le formulaire ne propose que les avances non encore rattachées """
        from comptabilite.forms.avances_regul import Formulaire

        operation = self.avance_payee("100.00", "Courses du camp")
        self.regulariser([operation])

        class FauxRequest:
            user = None

        requete = FauxRequest()
        requete.user = self.comptable
        formulaire = Formulaire(request=requete)
        self.assertNotIn(operation, formulaire.fields["operations"].queryset)
