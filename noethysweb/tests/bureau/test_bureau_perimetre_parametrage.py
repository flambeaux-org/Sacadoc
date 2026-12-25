"""Cloisonnement entre structures du paramétrage des activités et des outils du module « individus ».

Chaque test hors périmètre a son témoin : la même action sur les données de sa propre structure fonctionne.
"""

import datetime
import json
from collections import namedtuple

import pytest
from core.models import Groupe, Mail, Ouverture, Sondage, Unite
from django.urls import reverse
from tests.bureau.conftest import AJAX
from tests.bureau.test_bureau_pages import ROUTES, VIEW_CLASS
from tests.bureau.test_bureau_pages_pk import construire_dans
from tests.unit.factories import ActiviteFactory, GroupeFactory, InscriptionFactory, StructureFactory, create_famille_complete

JOUR = datetime.date(2990, 3, 4)

Dossier = namedtuple("Dossier", "structure activite groupe unite famille enfant")


def bug(raison, **kwargs):
    return pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: " + raison, **kwargs)


def _dossier(activite, famille, enfant):
    groupe = GroupeFactory(activite=activite, nom="Groupe", ordre=1)
    unite = Unite.objects.create(activite=activite, ordre=1, nom="Journée", abrege="J")
    return Dossier(activite.structure, activite, groupe, unite, famille, enfant)


@pytest.fixture
def mien(famille_bureau, activite):
    famille, _titulaire, enfant = famille_bureau
    return _dossier(activite, famille, enfant)


@pytest.fixture
def voisin(db, organisateur):
    _user, famille, ratt = create_famille_complete(username="voisin")
    enfant = ratt[1].individu
    enfant.nom, enfant.prenom = "VOISINE", "Lou"
    enfant.save()
    activite = ActiviteFactory(structure=StructureFactory(nom="Structure voisine"), nom="Accueil voisin")
    InscriptionFactory(famille=famille, individu=enfant, activite=activite, date_debut=datetime.date(2020, 1, 1))
    return _dossier(activite, famille, enfant)


def _poster(client, name, data):
    return client.post(reverse(name), data, **AJAX)


# ------------------------------------------------------------------------------ Paramétrage d'une activité

ONGLETS = sorted({n for n, kw, _vc, ajax, _m in ROUTES if kw == {"idactivite"} and not ajax and n.startswith("activites_")})
ONGLETS_PK = sorted({n for n, kw, _vc, ajax, _m in ROUTES if kw == {"idactivite", "pk"} and not ajax and n.startswith("activites_")})
RAISON_ONGLET = ("les onglets d'une activité (parametrage/views/activite.py:Onglet) ne vérifient pas que l'activité appartient "
                 "aux structures de l'utilisateur")


@pytest.mark.django_db
class TestOngletsActivite:
    def test_decouverte_non_vide(self):
        assert len(ONGLETS) > 20 and len(ONGLETS_PK) > 15

    @pytest.mark.parametrize("name", ONGLETS)
    def test_mon_activite(self, directeur_client, mien, name):
        assert directeur_client.get(reverse(name, kwargs={"idactivite": mien.activite.pk})).status_code == 200

    @pytest.mark.parametrize("name", ONGLETS)
    @bug(RAISON_ONGLET)
    def test_activite_d_une_autre_structure_interdite(self, directeur_client, voisin, name):
        assert directeur_client.get(reverse(name, kwargs={"idactivite": voisin.activite.pk})).status_code in (403, 404)

    @pytest.mark.parametrize("name", ONGLETS_PK)
    @bug(RAISON_ONGLET + ", ni que l'élément ouvert appartient à l'activité de l'URL")
    def test_element_d_une_autre_structure_interdit(self, directeur_client, mien, voisin, name):
        """L'activité de l'URL est la mienne, seul l'identifiant de l'élément est celui d'une autre structure."""
        element = construire_dans(voisin.structure, VIEW_CLASS[name].model)
        url = reverse(name, kwargs={"idactivite": mien.activite.pk, "pk": element.pk})
        assert directeur_client.get(url).status_code in (403, 404)


@pytest.mark.django_db
class TestOuvertures:
    def _ouvrir(self, client, dossier):
        cle = "ouverture_%s_%d_%d" % (JOUR, dossier.groupe.pk, dossier.unite.pk)
        _poster(client, "ajax_valider_calendrier_ouvertures", {
            "idactivite": dossier.activite.pk, "ouvertures_modifications": json.dumps({cle: True}), "remplissages_modifications": "{}"})
        return Ouverture.objects.filter(activite=dossier.activite, date=JOUR).exists()

    def test_ouvrir_mon_activite(self, directeur_client, mien):
        assert self._ouvrir(directeur_client, mien)

    @bug("parametrage/views/activites_ouvertures.py:Valider_calendrier_ouvertures ne vérifie pas la structure de l'activité")
    def test_ouvrir_l_activite_d_une_autre_structure_interdit(self, directeur_client, voisin):
        assert not self._ouvrir(directeur_client, voisin)

    def _calendrier(self, client, dossier):
        return _poster(client, "ajax_get_calendrier_ouvertures", {
            "mois": JOUR.month - 1, "annee": JOUR.year, "idactivite": dossier.activite.pk})

    def test_calendrier_de_mon_activite(self, directeur_client, mien):
        assert self._calendrier(directeur_client, mien).status_code == 200

    @bug("parametrage/views/activites_ouvertures.py:Get_calendrier_ouvertures ne vérifie pas la structure de l'activité")
    def test_calendrier_d_une_autre_structure_interdit(self, directeur_client, voisin):
        assert self._calendrier(directeur_client, voisin).status_code in (403, 404)


@pytest.mark.django_db
class TestDeplacerLignes:
    def _deplacer(self, client, groupe):
        _poster(client, "ajax_deplacer_lignes_activites_groupes", {"deplacements": json.dumps({groupe.pk: 9})})
        return Groupe.objects.get(pk=groupe.pk).ordre

    def test_mes_groupes(self, directeur_client, mien):
        assert self._deplacer(directeur_client, mien.groupe) == 9

    @bug("core/views/mydatatableview.py:Deplacer_lignes déplace n'importe quelle ligne reçue, sans vérifier sa structure")
    def test_groupes_d_une_autre_structure_interdit(self, directeur_client, voisin):
        assert self._deplacer(directeur_client, voisin.groupe) == 1


# ------------------------------------------------------------------------------------------- Familles

@pytest.mark.django_db
@pytest.mark.droits("effacer_familles")
class TestEffacerFamilles:
    @bug("individus/views/effacer_familles.py:Liste montre les familles de toutes les structures")
    def test_liste_limitee_a_mes_familles(self, directeur_client, mien, voisin):
        familles = list(directeur_client.get(reverse("effacer_familles")).context["object_list"])
        assert mien.famille in familles
        assert voisin.famille not in familles

    @bug("individus/views/effacer_familles.py:Effacer anonymise définitivement les familles reçues, sans vérifier leur structure")
    def test_effacer_une_famille_d_une_autre_structure_interdit(self, directeur_client, voisin):
        _poster(directeur_client, "ajax_effacer_familles", {"coches": json.dumps([voisin.famille.pk])})
        voisin.famille.refresh_from_db()
        assert voisin.famille.nom != "Famille effacée"


@pytest.mark.django_db
class TestActionsSansPermission:
    """Un directeur n'a ni « Effacer des familles » ni « Liste des comptes internet » : l'action AJAX doit aussi lui être refusée."""

    @bug("individus/views/effacer_familles.py:Effacer ne vérifie pas la permission core.effacer_familles")
    def test_effacer_une_famille(self, directeur_client, mien):
        _poster(directeur_client, "ajax_effacer_familles", {"coches": json.dumps([mien.famille.pk])})
        mien.famille.refresh_from_db()
        assert mien.famille.nom != "Famille effacée"

    @bug("individus/views/liste_comptes_internet.py:Reinitialiser_mdp ne vérifie pas la permission core.liste_comptes_internet")
    def test_reinitialiser_un_mot_de_passe(self, directeur_client, mien):
        ancien = mien.famille.internet_mdp
        _poster(directeur_client, "ajax_comptes_internet_reinitialiser_mdp", {"coches": json.dumps([mien.famille.pk])})
        mien.famille.refresh_from_db()
        assert mien.famille.internet_mdp == ancien


@pytest.mark.django_db
@pytest.mark.droits("liste_comptes_internet")
class TestComptesInternet:
    # Le filtre par structure est commenté dans la vue : à confirmer si c'est volontaire
    @bug("(À CONFIRMER) individus/views/liste_comptes_internet.py:Liste montre les comptes des familles de toutes les structures")
    def test_liste_limitee_a_mes_familles(self, directeur_client, mien, voisin):
        familles = list(directeur_client.get(reverse("liste_comptes_internet")).context["object_list"])
        assert mien.famille in familles
        assert voisin.famille not in familles

    @pytest.mark.parametrize("name", ["ajax_comptes_internet_desactiver", "ajax_comptes_internet_reinitialiser_mdp",
                                      "ajax_comptes_internet_reinitialiser_identifiant"])
    @bug("individus/views/liste_comptes_internet.py modifie les comptes reçus sans vérifier la structure des familles")
    def test_modifier_le_compte_d_une_autre_structure_interdit(self, directeur_client, voisin, name):
        type(voisin.famille).objects.filter(pk=voisin.famille.pk).update(internet_actif=True)
        champs = ("internet_actif", "internet_identifiant", "internet_mdp")
        voisin.famille.refresh_from_db()
        avant = [getattr(voisin.famille, champ) for champ in champs]
        _poster(directeur_client, name, {"coches": json.dumps([voisin.famille.pk])})
        voisin.famille.refresh_from_db()
        assert [getattr(voisin.famille, champ) for champ in champs] == avant

    @bug("individus/views/liste_comptes_internet.py:Envoyer_email prépare un email avec l'identifiant et le mot de passe de "
         "familles d'une autre structure")
    def test_recevoir_les_codes_d_une_autre_structure_interdit(self, directeur_client, voisin):
        type(voisin.famille).objects.filter(pk=voisin.famille.pk).update(mail="voisin@test.org")
        _poster(directeur_client, "ajax_comptes_internet_email", {"coches": json.dumps([voisin.famille.pk])})
        assert not Mail.objects.filter(destinataires__famille=voisin.famille).exists()


@pytest.mark.django_db
class TestRecherches:
    # La recherche sert aussi à éviter les doublons entre structures : à confirmer
    @bug("(À CONFIRMER) individus/views/recherche_avancee.py cherche dans les individus de toutes les structures")
    def test_recherche_avancee_limitee_a_mes_familles(self, directeur_client, mien, voisin):
        response = directeur_client.post(reverse("individus_recherche_avancee"), {"type_recherche": "TEXTE", "nom": "VOISINE"})
        assert voisin.enfant not in [r.individu for r in response.context["rattachements"]]

    @bug("individus/views/importation_photos.py:Get_individus renvoie les individus de toutes les structures")
    def test_individus_proposes_pour_les_photos(self, directeur_client, mien, voisin):
        resultats = directeur_client.get(reverse("ajax_importation_photos_get_individus"), {"term": ""}, **AJAX).json()["results"]
        ids = {resultat["id"] for resultat in resultats}
        assert mien.enfant.pk in ids
        assert voisin.enfant.pk not in ids


@pytest.mark.django_db
class TestRelanceSondage:
    def _relancer(self, client, dossier):
        type(dossier.famille).objects.filter(pk=dossier.famille.pk).update(mail="famille@test.org")
        sondage = Sondage.objects.create(titre="Enquête", structure=dossier.structure)
        _poster(client, "ajax_sondages_relance", {"idsondage": sondage.pk})
        return Mail.objects.filter(destinataires__famille=dossier.famille).exists()

    def test_mon_sondage(self, directeur_client, mien):
        assert self._relancer(directeur_client, mien)

    @bug("individus/views/sondages_reponses.py:traiter_relance ne vérifie pas la structure du sondage : l'email préparé donne "
         "les adresses des familles d'une autre structure")
    def test_sondage_d_une_autre_structure_interdit(self, directeur_client, voisin):
        assert not self._relancer(directeur_client, voisin)
