# -*- coding: utf-8 -*-
"""Les règlements en espèces vont en caisse, les autres en banque : sans ce contrôle
les deux trésoreries se mélangeaient sur le même compte."""

import datetime
import decimal

from django.test import TestCase

from core.models import CompteBancaire, Famille, ModeleImpression, ModeReglement, Payeur
from fiche_famille.forms.famille_reglements import Formulaire
from tests.comptabilite.test_verification_compta import ComptaFictiveMixin

D = decimal.Decimal


class RequeteFactice:
    def __init__(self, utilisateur):
        self.user = utilisateur


class TestReglementEspeces(ComptaFictiveMixin, TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()
        cls.famille = Famille.objects.create(nom="MARTIN")
        cls.payeur = Payeur.objects.create(famille=cls.famille, nom="MARTIN")
        Payeur.objects.get_or_create(idpayeur=3, defaults={"famille": cls.famille, "nom": "Parent"})
        cls.modele = ModeleImpression.objects.create(nom="Recu", categorie="reglement")
        cls.mode_especes = ModeReglement.objects.create(label="Espèces", especes=True)
        cls.caisse = CompteBancaire.objects.create(nom="Caisse du camp", structure=cls.structure, especes=True)

    def formulaire(self, mode, compte):
        donnees = {
            "famille": self.famille.pk, "date": "01/04/2026", "mode": mode.pk, "payeur": self.payeur.pk,
            "montant": "50.00", "compte": compte.pk, "modelimp": self.modele.pk, "ventilation": "[]",
        }
        return Formulaire(donnees, request=RequeteFactice(self.comptable), idfamille=self.famille.pk)

    # --- Le contrôle ----------------------------------------------------------------

    def test_especes_sur_un_compte_bancaire_est_refuse(self):
        form = self.formulaire(self.mode_especes, self.compte)

        self.assertFalse(form.is_valid())
        self.assertIn("compte", form.errors)
        self.assertIn("Caisse du camp", form.errors["compte"][0])

    def test_especes_sur_une_caisse_est_accepte(self):
        form = self.formulaire(self.mode_especes, self.caisse)

        self.assertTrue(form.is_valid(), form.errors)

    def test_un_cheque_sur_une_caisse_est_refuse(self):
        form = self.formulaire(self.mode, self.caisse)

        self.assertFalse(form.is_valid())
        self.assertIn("compte", form.errors)

    def test_un_cheque_sur_un_compte_bancaire_est_accepte(self):
        form = self.formulaire(self.mode, self.compte)

        self.assertTrue(form.is_valid(), form.errors)

    def test_sans_caisse_le_message_invite_a_en_creer_une(self):
        self.caisse.delete()

        form = self.formulaire(self.mode_especes, self.compte)

        self.assertFalse(form.is_valid())
        self.assertIn("aucune n'existe", form.errors["compte"][0])
        self.assertIn("+", form.errors["compte"][0])

    def test_une_caisse_d_une_autre_structure_n_est_pas_proposee(self):
        from core.models import Structure
        autre = Structure.objects.create(nom="Autre groupe", actif=True)
        CompteBancaire.objects.create(nom="Caisse voisine", structure=autre, especes=True)
        self.caisse.delete()

        form = self.formulaire(self.mode_especes, self.compte)

        self.assertFalse(form.is_valid())
        self.assertNotIn("Caisse voisine", form.errors["compte"][0])

    # --- L'aide à la saisie ----------------------------------------------------------

    def test_l_ajax_du_mode_indique_les_caisses(self):
        from django.urls import reverse
        self.client.force_login(self.comptable)

        reponse = self.client.post(reverse("ajax_on_selection_mode_reglement"),
                                   {"idmode": self.mode_especes.pk},
                                   HTTP_X_REQUESTED_WITH="XMLHttpRequest")

        donnees = reponse.json()
        self.assertTrue(donnees["especes"])
        self.assertEqual(donnees["comptes_especes"], [self.caisse.pk])
        self.assertIn(self.compte.pk, donnees["comptes_banque"])

    def test_l_ajax_d_un_mode_ordinaire_n_est_pas_especes(self):
        from django.urls import reverse
        self.client.force_login(self.comptable)

        reponse = self.client.post(reverse("ajax_on_selection_mode_reglement"),
                                   {"idmode": self.mode.pk},
                                   HTTP_X_REQUESTED_WITH="XMLHttpRequest")

        self.assertFalse(reponse.json()["especes"])
