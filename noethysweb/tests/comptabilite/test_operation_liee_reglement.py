# -*- coding: utf-8 -*-
"""Une opération de trésorerie issue d'un règlement de famille est le reflet de ce
règlement : elle ne se modifie ni ne se supprime directement."""

import datetime
import decimal

from django.test import TestCase
from django.urls import reverse

from core.models import (ComptaOperation, Famille, ModeleImpression, Payeur, Reglement)
from comptabilite.utils import utils_compta
from tests.comptabilite.test_verification_compta import ComptaFictiveMixin

D = decimal.Decimal


class TestOperationLieeAUnReglement(ComptaFictiveMixin, TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()
        cls.famille = Famille.objects.create(nom="MARTIN")
        payeur = Payeur.objects.create(famille=cls.famille, nom="MARTIN")
        modele = ModeleImpression.objects.create(nom="Recu", categorie="reglement")
        cls.reglement = Reglement.objects.create(
            famille=cls.famille, date=datetime.date(2026, 4, 1), mode=cls.mode, payeur=payeur,
            modelimp=modele, montant=D("120.00"), compte=cls.compte)
        cls.operation = ComptaOperation.objects.create(
            compte=cls.compte, type="credit", date=cls.reglement.date, montant=cls.reglement.montant,
            libelle="Règlement famille MARTIN", mode=cls.mode, num_piece=str(cls.reglement.pk),
            reglement=cls.reglement)

    def setUp(self):
        self.client.force_login(self.comptable)

    def url(self, nom):
        return reverse(nom, args=[self.compte.pk, self.operation.pk])

    # --- Redirection vers le règlement ---------------------------------------------

    def test_l_url_de_modification_pointe_vers_le_reglement(self):
        url = utils_compta.Get_url_modifier(self.operation)

        self.assertEqual(url, reverse("famille_reglements_modifier",
                                      args=[self.famille.pk, self.reglement.pk]))

    def test_une_operation_ordinaire_garde_son_propre_ecran(self):
        url = utils_compta.Get_url_modifier(self.op_dep_ok)

        self.assertEqual(url, reverse("operations_tresorerie_modifier",
                                      args=[self.compte.pk, self.op_dep_ok.pk]))

    def test_url_reglement_est_vide_pour_une_operation_ordinaire(self):
        self.assertIsNone(utils_compta.Url_reglement(self.op_dep_ok))

    # --- Verrou sur l'accès direct --------------------------------------------------

    def test_la_modification_directe_est_refusee(self):
        reponse = self.client.get(self.url("operations_tresorerie_modifier"))

        self.assertEqual(reponse.status_code, 302)
        self.assertIn(str(self.reglement.pk), reponse["Location"])

    def test_la_suppression_directe_est_refusee(self):
        reponse = self.client.get(self.url("operations_tresorerie_supprimer"))

        self.assertEqual(reponse.status_code, 302)
        self.assertTrue(ComptaOperation.objects.filter(pk=self.operation.pk).exists())

    def test_la_suppression_directe_en_post_ne_supprime_rien(self):
        self.client.post(self.url("operations_tresorerie_supprimer"))

        self.assertTrue(ComptaOperation.objects.filter(pk=self.operation.pk).exists())

    def test_une_operation_ordinaire_reste_modifiable(self):
        reponse = self.client.get(reverse("operations_tresorerie_modifier",
                                          args=[self.compte.pk, self.op_dep_ok.pk]))

        self.assertEqual(reponse.status_code, 200)

    # --- Cycle de vie ---------------------------------------------------------------

    def test_supprimer_le_reglement_supprime_son_operation(self):
        """ Régression : l'opération restait en base et faussait le rapprochement """
        self.reglement.delete()

        self.assertFalse(ComptaOperation.objects.filter(pk=self.operation.pk).exists())

    def ligne_datatable(self, nom_url, operation):
        kwargs = {"categorie": self.compte.pk}
        reponse = self.client.get(reverse(nom_url, kwargs=kwargs), HTTP_X_REQUESTED_WITH="XMLHttpRequest")
        ligne = [l for l in reponse.json()["data"] if str(operation.pk) == str(l.get("DT_RowId"))][0]
        return " ".join(str(v) for v in ligne.values())

    def test_le_tableau_ne_propose_pas_la_suppression(self):
        contenu = self.ligne_datatable("operations_tresorerie_liste", self.operation)

        self.assertNotIn(reverse("operations_tresorerie_supprimer", args=[self.compte.pk, self.operation.pk]), contenu)
        self.assertNotIn(reverse("operations_tresorerie_modifier", args=[self.compte.pk, self.operation.pk]), contenu)

    def test_le_tableau_donne_un_acces_direct_au_reglement(self):
        contenu = self.ligne_datatable("operations_tresorerie_liste", self.operation)

        url = reverse("famille_reglements_modifier", args=[self.famille.pk, self.reglement.pk])
        # Deux accès : le libellé cliquable et le bouton d'action
        self.assertGreaterEqual(contenu.count(url), 2)
        self.assertIn("Règlement famille MARTIN", contenu)

    def test_la_verification_comptable_donne_aussi_acces_au_reglement(self):
        contenu = self.ligne_datatable("verification_compta_liste", self.operation)

        self.assertIn(reverse("famille_reglements_modifier", args=[self.famille.pk, self.reglement.pk]), contenu)

    def test_une_operation_ordinaire_garde_ses_deux_boutons(self):
        contenu = self.ligne_datatable("operations_tresorerie_liste", self.op_dep_ok)

        self.assertIn(reverse("operations_tresorerie_modifier", args=[self.compte.pk, self.op_dep_ok.pk]), contenu)
        self.assertIn(reverse("operations_tresorerie_supprimer", args=[self.compte.pk, self.op_dep_ok.pk]), contenu)
