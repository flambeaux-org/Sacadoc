"""Outils > Demandes du portail: the pending inscription requests the director processes.

Business rules under test: the list only shows the pending "inscrire_activite" requests aimed at the
director's activities; accepting one redirects to the inscription form (the inscription itself is covered by
test_bureau_inscriptions); refusing one stores who/when, flags it REFUS and emails the family;
"tout valider" applies the profile changes but leaves the inscription requests for manual handling.
"""

import json

import pytest
from core.models import Famille, PortailRenseignement
from django.core import mail as djangomail
from django.urls import reverse
from outils.views import demandes_portail
from tests.bureau.conftest import AJAX
from tests.unit.factories import ActiviteFactory, AdresseMailFactory, GroupeFactory, StructureFactory, create_famille_complete


@pytest.fixture
def demande(famille_bureau, activite):
    """A pending inscription request of the director's family for his activity."""
    famille, _t, enfant = famille_bureau
    groupe = GroupeFactory(activite=activite)
    return PortailRenseignement.objects.create(
        famille=famille, individu=enfant, categorie="activites", code="inscrire_activite", activite=activite,
        nouvelle_valeur='"%d;%d;[]"' % (activite.pk, groupe.pk))


def _traiter(client, demande, etat, **extra):
    return client.post(reverse("ajax_appliquer_modification_portail"), dict({"iddemande": demande.pk, "etat": etat}, **extra), **AJAX)


@pytest.mark.django_db
class TestListeDemandes:
    def _ids(self, client):
        rows = client.get(reverse("demandes_portail_liste"), {"draw": 1, "start": 0, "length": 50}, **AJAX).json()["data"]
        return {int(r["DT_RowId"]) for r in rows}

    def test_demande_en_attente_listee(self, directeur_client, demande):
        assert self._ids(directeur_client) == {demande.pk}

    def test_demandes_traitees_non_listees(self, directeur_client, demande):
        PortailRenseignement.objects.filter(pk=demande.pk).update(etat="REFUS")
        assert self._ids(directeur_client) == set()

    def test_demande_pour_une_autre_structure_masquee(self, directeur_client, demande):
        voisine = ActiviteFactory(structure=StructureFactory())
        _u, famille, ratt = create_famille_complete(username="famille_voisine")
        autre = PortailRenseignement.objects.create(
            famille=famille, individu=ratt[1].individu, categorie="activites", code="inscrire_activite", activite=voisine,
            nouvelle_valeur='"%d;1;[]"' % voisine.pk)
        assert self._ids(directeur_client) == {demande.pk}
        assert autre.pk not in self._ids(directeur_client)

    def test_demande_autre_que_inscription_non_listee(self, directeur_client, famille_bureau, activite):
        famille, _t, enfant = famille_bureau
        PortailRenseignement.objects.create(famille=famille, individu=enfant, categorie="individu_coords", code="tel_mobile",
                                            nouvelle_valeur='"0611111111"', activite=activite)
        assert self._ids(directeur_client) == set()


@pytest.mark.django_db
class TestTraiterDemande:
    def test_accepter_redirige_vers_le_formulaire_d_inscription(self, directeur_client, demande, activite):
        response = _traiter(directeur_client, demande, "VALIDE")
        assert response.status_code == 200
        redirection = response.json()["redirection"]
        assert redirection == reverse("individu_inscriptions_ajouter1", kwargs={
            "idfamille": demande.famille_id, "idindividu": demande.individu_id, "idactivite": activite.pk,
            "idgroupe": int(demande.nouvelle_valeur.strip('"').split(";")[1]), "iddemande": demande.pk})
        demande.refresh_from_db()
        assert demande.etat == "ATTENTE"  # only the inscription form validates it

    def test_accepter_avec_tarifs_choisis(self, directeur_client, demande, activite):
        PortailRenseignement.objects.filter(pk=demande.pk).update(nouvelle_valeur='"%d;%d;[7, 8]"' % (activite.pk, 3))
        redirection = _traiter(directeur_client, demande, "VALIDE").json()["redirection"]
        assert "/7,8/" in redirection

    def test_refuser_envoie_un_email_et_memorise_le_traitement(self, directeur_client, directeur, demande, famille_bureau, set_parametre_portail, monkeypatch):
        famille, _t, _e = famille_bureau
        famille.mail = "parents@test.org"
        famille.save()
        set_parametre_portail("connexion_adresse_exp", AdresseMailFactory(adresse="asso@sacadoc.test").pk)
        real = djangomail.get_connection
        monkeypatch.setattr(demandes_portail.djangomail, "get_connection", lambda *a, **k: real("django.core.mail.backends.locmem.EmailBackend"))
        djangomail.outbox = []
        response = _traiter(directeur_client, demande, "REFUS", email_objet="Dossier incomplet", email_corps="Il manque la fiche sanitaire")
        assert response.json() == {"succes": True, "redirection": None}
        demande.refresh_from_db()
        assert (demande.etat, demande.traitement_utilisateur) == ("REFUS", directeur) and demande.traitement_date
        (message,) = djangomail.outbox
        assert (message.to, message.subject, message.body, message.from_email) == (["parents@test.org"], "Dossier incomplet", "Il manque la fiche sanitaire", "asso@sacadoc.test")

    def test_refus_sans_texte_utilise_le_message_par_defaut(self, directeur_client, demande, famille_bureau, set_parametre_portail, monkeypatch):
        famille, _t, enfant = famille_bureau
        famille.mail = "parents@test.org"
        famille.save()
        set_parametre_portail("connexion_adresse_exp", AdresseMailFactory().pk)
        real = djangomail.get_connection
        monkeypatch.setattr(demandes_portail.djangomail, "get_connection", lambda *a, **k: real("django.core.mail.backends.locmem.EmailBackend"))
        djangomail.outbox = []
        _traiter(directeur_client, demande, "REFUS")
        (message,) = djangomail.outbox
        assert message.subject == "Refus de votre inscription"
        assert "Centre de loisirs" in message.body and str(enfant) in message.body

    @pytest.mark.xfail(strict=True, raises=NameError,
                       reason="BUG: outils/views/demandes_portail.py:envoyer_email_refus utilise `_()` sans l'importer : "
                              "sans adresse d'expédition paramétrée le refus plante (500) et la demande reste en attente")
    def test_refus_sans_adresse_d_expedition_marque_quand_meme_la_demande(self, directeur_client, demande, famille_bureau):
        _traiter(directeur_client, demande, "REFUS")
        demande.refresh_from_db()
        assert demande.etat == "REFUS"

    def test_tout_valider_applique_les_changements_de_profil_sauf_les_inscriptions(self, directeur_client, demande, famille_bureau, activite):
        famille, _t, enfant = famille_bureau
        profil = PortailRenseignement.objects.create(famille=famille, individu=enfant, categorie="individu_coords", code="ville_resid",
                                                     nouvelle_valeur='"Lyon"', activite=activite)
        response = directeur_client.post(reverse("ajax_tout_valider_portail"), {"liste_demandes": json.dumps([profil.pk, demande.pk])}, **AJAX)
        assert response.json() == {"resultat": "ok"}
        enfant.refresh_from_db()
        assert enfant.ville_resid == "Lyon"
        demande.refresh_from_db()
        assert demande.etat == "ATTENTE"

    def test_accepter_un_changement_de_caisse_famille(self, directeur_client, famille_bureau, activite):
        famille, _t, _e = famille_bureau
        demande = PortailRenseignement.objects.create(famille=famille, categorie="famille_caisse", code="num_allocataire",
                                                      nouvelle_valeur='"1234567"', activite=activite)
        _traiter(directeur_client, demande, "VALIDE")
        famille.refresh_from_db()
        assert famille.num_allocataire == "1234567"

    def test_requete_ajax_obligatoire(self, directeur_client, demande):
        assert directeur_client.post(reverse("ajax_appliquer_modification_portail"), {"iddemande": demande.pk, "etat": "REFUS"}).status_code == 400
