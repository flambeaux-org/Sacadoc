"""Actions de masse sur les comptes internet des familles (liste_comptes_internet)."""

import json

import pytest
from core.models import Mail
from django.urls import reverse
from tests.bureau.conftest import AJAX
from tests.unit.factories import FamilleFactory


# Droit absent des groupes de directeurs : la page ne s'ouvre en production que pour les comptes qui le reçoivent à part
pytestmark = pytest.mark.droits("liste_comptes_internet")


def action(client, nom, coches):
    return client.post(reverse(nom), {"coches": json.dumps(coches)}, **AJAX)


@pytest.mark.django_db
class TestComptesInternet:
    def test_liste(self, directeur_client, famille_bureau):
        r = directeur_client.get(reverse("liste_comptes_internet"))
        assert r.status_code == 200
        assert famille_bureau[0] in list(r.context["object_list"])

    @pytest.mark.parametrize("nom", ["ajax_comptes_internet_activer", "ajax_comptes_internet_desactiver", "ajax_comptes_internet_reinitialiser_mdp", "ajax_comptes_internet_reinitialiser_identifiant", "ajax_comptes_internet_email"])
    def test_aucune_selection_refusee(self, directeur_client, nom):
        r = action(directeur_client, nom, [])
        assert r.status_code == 401 and "au moins un compte" in r.json()["erreur"]

    def test_desactiver_puis_activer_uniquement_les_familles_cochees(self, directeur_client, famille_bureau):
        famille = famille_bureau[0]
        autre = FamilleFactory(internet_actif=True)
        famille.internet_actif = True
        famille.save()
        assert action(directeur_client, "ajax_comptes_internet_desactiver", [famille.pk]).json()["url"] == reverse("liste_comptes_internet")
        famille.refresh_from_db(); autre.refresh_from_db()
        assert not famille.internet_actif and autre.internet_actif
        action(directeur_client, "ajax_comptes_internet_activer", [famille.pk])
        famille.refresh_from_db()
        assert famille.internet_actif

    def test_reinitialiser_mdp_change_le_mot_de_passe_et_force_la_mise_a_jour(self, directeur_client, famille_bureau):
        famille = famille_bureau[0]
        ancien = famille.internet_mdp
        r = action(directeur_client, "ajax_comptes_internet_reinitialiser_mdp", [famille.pk])
        assert r.status_code == 200
        famille.refresh_from_db()
        assert famille.internet_mdp and famille.internet_mdp != ancien
        assert famille.utilisateur.check_password(famille.internet_mdp)
        assert famille.utilisateur.force_reset_password and famille.utilisateur.date_expiration_mdp

    def test_reinitialiser_mdp_cree_le_compte_manquant(self, directeur_client):
        famille = FamilleFactory(internet_identifiant="fam-x")
        assert famille.utilisateur is None
        action(directeur_client, "ajax_comptes_internet_reinitialiser_mdp", [famille.pk])
        famille.refresh_from_db()
        assert famille.utilisateur.username == "fam-x" and famille.utilisateur.categorie == "famille"
        assert famille.utilisateur.check_password(famille.internet_mdp)

    def test_reinitialiser_identifiant_met_a_jour_famille_et_utilisateur(self, directeur_client, famille_bureau):
        famille = famille_bureau[0]
        r = action(directeur_client, "ajax_comptes_internet_reinitialiser_identifiant", [famille.pk])
        assert r.status_code == 200
        famille.refresh_from_db()
        assert famille.utilisateur.username == famille.internet_identifiant

    @pytest.mark.xfail(strict=True, raises=AttributeError, reason="BUG: individus/views/liste_comptes_internet.py:Reinitialiser_identifiant lit famille.utilisateur.username avant de tester `if not famille.utilisateur`")
    def test_reinitialiser_identifiant_sans_compte_utilisateur(self, directeur_client):
        famille = FamilleFactory()
        action(directeur_client, "ajax_comptes_internet_reinitialiser_identifiant", [famille.pk])
        famille.refresh_from_db()
        assert famille.utilisateur is not None

    def test_email_cree_un_mail_avec_destinataires_et_signale_les_adresses_manquantes(self, directeur_client, directeur):
        avec = FamilleFactory(nom="AVEC", mail="avec@test.org", internet_identifiant="id1", internet_mdp="mdp1")
        sans = FamilleFactory(nom="SANS", mail=None)
        r = action(directeur_client, "ajax_comptes_internet_email", [avec.pk, sans.pk])
        mail = Mail.objects.get()
        assert r.json()["url"] == reverse("editeur_emails", kwargs={"pk": mail.pk})
        assert mail.categorie == "portail" and mail.utilisateur == directeur
        dest = mail.destinataires.get()
        assert dest.adresse == "avec@test.org" and dest.famille == avec
        assert json.loads(dest.valeurs) == {"{NOM_FAMILLE}": "AVEC", "{IDENTIFIANT_INTERNET}": "id1", "{MOTDEPASSE_INTERNET}": "mdp1"}
        assert "SANS" in "".join(str(m) for m in r.wsgi_request._messages)

    def test_anonyme_refuse(self, client):
        r = action(client, "ajax_comptes_internet_desactiver", [1])
        assert r.status_code == 403
