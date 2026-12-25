"""Cloisonnement entre structures des outils (demandes du portail, emails) et des règlements.

Chaque test hors périmètre a son témoin : la même action sur les données de sa propre structure fonctionne.
"""

import datetime
import json
from collections import namedtuple
from decimal import Decimal

import pytest
from core.models import Destinataire, Mail, PortailRenseignement, Reglement
from django.urls import reverse
from tests.bureau.conftest import AJAX
from tests.bureau.test_bureau_reglements import (  # noqa: F401
    _depot, _prestation, _reglement, _ventiler, autre_structure, compta, reglement, reglement_voisin,
)
from tests.unit.factories import ActiviteFactory, AdresseMailFactory, InscriptionFactory, StructureFactory, UtilisateurFactory, create_famille_complete

Dossier = namedtuple("Dossier", "activite famille enfant")


def bug(raison):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: " + raison)


@pytest.fixture
def mien(famille_bureau, activite):
    famille, _titulaire, enfant = famille_bureau
    return Dossier(activite, famille, enfant)


@pytest.fixture
def voisin(db, organisateur):
    _user, famille, ratt = create_famille_complete(username="voisin")
    activite = ActiviteFactory(structure=StructureFactory(nom="Structure voisine"))
    InscriptionFactory(famille=famille, individu=ratt[1].individu, activite=activite, date_debut=datetime.date(2020, 1, 1))
    return Dossier(activite, famille, ratt[1].individu)


def _poster(client, name, data):
    return client.post(reverse(name), data, **AJAX)


@pytest.mark.django_db
class TestDemandesPortail:
    def _demande(self, dossier):
        return PortailRenseignement.objects.create(famille=dossier.famille, individu=dossier.enfant, categorie="individu_coords", code="ville_resid",
                                                   nouvelle_valeur='"Lyon"', activite=dossier.activite)

    def _valider(self, client, name, dossier):
        demande = self._demande(dossier)
        _poster(client, name, {"iddemande": demande.pk, "etat": "VALIDE", "liste_demandes": json.dumps([demande.pk])})
        dossier.enfant.refresh_from_db()
        return dossier.enfant.ville_resid

    @pytest.mark.parametrize("name", ["ajax_appliquer_modification_portail", "ajax_tout_valider_portail"])
    def test_valider_la_demande_de_ma_famille(self, directeur_client, mien, name):
        assert self._valider(directeur_client, name, mien) == "Lyon"

    @pytest.mark.parametrize("name", ["ajax_appliquer_modification_portail", "ajax_tout_valider_portail"])
    @bug("outils/views/demandes_portail.py traite les demandes reçues sans vérifier leur structure : un directeur modifie la fiche "
         "d'une famille qui n'est pas la sienne")
    def test_valider_la_demande_d_une_autre_structure_interdit(self, directeur_client, voisin, name):
        assert self._valider(directeur_client, name, voisin) != "Lyon"


@pytest.mark.django_db
class TestEmailExpress:
    def _ouvrir(self, client, dossier):
        dossier.enfant.mail = "parent@test.org"
        dossier.enfant.save()
        return _poster(client, "ajax_get_view_editeur_email", {
            "donnees": json.dumps({"idfamille": dossier.famille.pk, "categorie": "saisie_libre", "champs": {}})})

    def test_ecrire_a_ma_famille(self, directeur_client, mien):
        assert "parent@test.org" in self._ouvrir(directeur_client, mien).content.decode()

    @bug("outils/views/editeur_emails_express.py:Get_view_editeur_email ne vérifie pas la structure de la famille : les "
         "adresses email de ses membres sont affichées")
    def test_ecrire_a_la_famille_d_une_autre_structure_interdit(self, directeur_client, voisin):
        assert "parent@test.org" not in self._ouvrir(directeur_client, voisin).content.decode()

    @bug("outils/views/editeur_emails_express.py:Envoyer_email modifie et envoie n'importe quel email par son identifiant, avec "
         "ses valeurs de fusion et ses pièces jointes")
    def test_envoyer_l_email_d_un_autre_utilisateur_interdit(self, directeur_client, voisin, monkeypatch):
        from outils.views import editeur_emails_express

        monkeypatch.setattr(editeur_emails_express.utils_email, "Envoyer_model_mail", lambda **kwargs: [])
        mail = Mail.objects.create(categorie="saisie_libre", objet="Confidentiel", html="<p>x</p>", adresse_exp=AdresseMailFactory(),
                                   utilisateur=UtilisateurFactory(username="collegue"))
        mail.destinataires.add(Destinataire.objects.create(categorie="famille", famille=voisin.famille, adresse="parent@test.org"))
        _poster(directeur_client, "ajax_envoyer_email_express", {
            "idmail": mail.pk, "objet": "Détourné", "html": "<p>y</p>", "adresse_exp": mail.adresse_exp_id, "dest": "pirate@example.com"})
        mail.refresh_from_db()
        assert mail.objet == "Confidentiel"
        assert not mail.destinataires.filter(adresse="pirate@example.com").exists()


@pytest.mark.django_db
class TestReglements:
    def _supprimer(self, client, reglement):
        client.post(reverse("reglements_supprimer_plusieurs", args=[str(reglement.pk)]))
        return not Reglement.objects.filter(pk=reglement.pk).exists()

    def test_supprimer_mes_reglements(self, directeur_client, reglement):
        assert self._supprimer(directeur_client, reglement)

    @bug("reglements/views/liste_reglements.py:Supprimer_plusieurs supprime les règlements reçus sans vérifier leur structure")
    def test_supprimer_les_reglements_d_une_autre_structure_interdit(self, directeur_client, reglement_voisin):
        assert not self._supprimer(directeur_client, reglement_voisin)

    def _imprimer(self, client, depot, settings, tmp_path):
        settings.MEDIA_ROOT = str(tmp_path)
        return _poster(client, "ajax_depots_reglements_impression_pdf", {"iddepot": depot.pk, "tri_colonne": "famille", "tri_sens": "asc"})

    @bug("reglements/views/depots_reglements.py:Impression_pdf ne vérifie pas la structure du dépôt")
    def test_imprimer_le_depot_d_une_autre_structure_interdit(self, directeur_client, compta, reglement_voisin, voisin, settings, tmp_path):
        depot = _depot(compta, voisin.activite)
        Reglement.objects.filter(pk=reglement_voisin.pk).update(depot=depot)
        assert self._imprimer(directeur_client, depot, settings, tmp_path).status_code in (403, 404)

    @bug("reglements/views/depots_reglements.py:Impression_pdf ne vérifie pas la permission core.depots_reglements_liste, qu'aucun "
         "groupe de directeurs ne donne")
    def test_imprimer_un_depot_sans_permission_interdit(self, directeur_client, compta, reglement, activite, settings, tmp_path):
        depot = _depot(compta, activite)
        Reglement.objects.filter(pk=reglement.pk).update(depot=depot)
        assert self._imprimer(directeur_client, depot, settings, tmp_path).status_code == 403


@pytest.mark.django_db
class TestFamillePartagee:
    """Une famille inscrite dans deux structures : sa fiche est commune, mais chaque directeur ne voit que ses règlements."""

    def test_liste_des_reglements(self, directeur_client, compta, reglement, mien, voisin):
        prestation = _prestation(mien.famille, voisin.activite, Decimal("55"))
        autre = _reglement(compta, mien.famille, Decimal("55"))
        _ventiler(autre, prestation, Decimal("55"))
        lignes = directeur_client.get(reverse("liste_reglements"), {"draw": 1, "start": 0, "length": 100}, **AJAX).json()["data"]
        assert {int(ligne["DT_RowId"]) for ligne in lignes} == {reglement.pk}
