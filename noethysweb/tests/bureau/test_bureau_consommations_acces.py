"""Cloisonnement par structure : un directeur ne doit ni voir ni modifier les consommations d'une autre structure."""

import json

import pytest
from core.models import Consommation, Prestation
from django.urls import reverse
from tests.bureau.consommations_helpers import (  # noqa: F401
    AJAX, COLONNES_LISTE_CONSO, JOUR, autre_grille, conso_dict, datatable, enregistrer, grille,
)

# Droits absents des groupes de directeurs : ces pages ne s'ouvrent en production que pour un superutilisateur
pytestmark = pytest.mark.droits("gestionnaire_conso", "liste_consommations")

AUCUNE_SUPPRESSION = {"consommations": [], "prestations": [], "memos": []}


@pytest.mark.django_db
class TestListeConsommations:
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: consommations/views/liste_consommations.py Liste.get_queryset ne filtre pas par structure : la liste montre les consommations de toutes les structures")
    def test_la_liste_ne_montre_que_les_consommations_de_ses_structures(self, directeur_client, grille, autre_grille):
        from core.models import Consommation as C
        propre = C.objects.create(individu=grille["enfant"], inscription=grille["inscription"], activite=grille["activite"], date=JOUR,
                                  unite=grille["unite"], groupe=grille["groupe"], etat="reservation")
        pks = {int(ligne["pk"]) for ligne in datatable(directeur_client, reverse("liste_consommations"), COLONNES_LISTE_CONSO)}
        assert propre.pk in pks
        assert autre_grille["conso"].pk not in pks

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: consommations/views/liste_consommations.py Modifier : aucune verification de structure, le formulaire d'une consommation d'une autre structure s'ouvre")
    def test_modifier_une_conso_dune_autre_structure_est_refuse(self, directeur_client, autre_grille):
        r = directeur_client.get(reverse("liste_consommations_modifier", args=[autre_grille["conso"].pk]))
        assert r.status_code in (403, 404, 302)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: consommations/views/liste_consommations.py Supprimer : aucune verification de structure, un directeur supprime la consommation d'une autre structure")
    def test_supprimer_une_conso_dune_autre_structure_est_refuse(self, directeur_client, autre_grille):
        Consommation.objects.filter(pk=autre_grille["conso"].pk).update(prestation=None)
        directeur_client.post(reverse("liste_consommations_supprimer", args=[autre_grille["conso"].pk]))
        assert Consommation.objects.filter(pk=autre_grille["conso"].pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: consommations/views/liste_consommations.py Supprimer_plusieurs : aucune verification de structure")
    def test_supprimer_plusieurs_conso_dune_autre_structure_est_refuse(self, directeur_client, autre_grille):
        Consommation.objects.filter(pk=autre_grille["conso"].pk).update(prestation=None)
        directeur_client.post(reverse("consommations_supprimer_plusieurs", args=[autre_grille["conso"].pk]))
        assert Consommation.objects.filter(pk=autre_grille["conso"].pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: consommations/views/liste_consommations.py Dissocier_prestation : update(prestation=None) sur des pk fournis par le client, sans controle de structure")
    def test_dissocier_la_prestation_dune_autre_structure_est_refuse(self, directeur_client, autre_grille):
        r = directeur_client.post(reverse("ajax_consommations_dissocier_prestation"), {"liste_lignes": json.dumps([autre_grille["conso"].pk])}, **AJAX)
        assert r.status_code in (200, 403)
        autre_grille["conso"].refresh_from_db()
        assert autre_grille["conso"].prestation_id == autre_grille["prestation"].pk


@pytest.mark.django_db
class TestGrille:
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: consommations/views/grille.py Save_grille : supprime les consommations et prestations dont les pk sont postes, sans controle de structure")
    def test_supprimer_une_conso_dune_autre_structure_depuis_la_grille(self, directeur_client, autre_grille):
        enregistrer(directeur_client, {"consommations": {}, "prestations": {}, "memos": {},
                                       "suppressions": {"consommations": [autre_grille["conso"].pk], "prestations": [autre_grille["prestation"].pk], "memos": []}})
        assert Consommation.objects.filter(pk=autre_grille["conso"].pk).exists()
        assert Prestation.objects.filter(pk=autre_grille["prestation"].pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: consommations/views/grille.py Save_grille : modifie les consommations dont les pk sont postes, sans controle de structure")
    def test_modifier_une_conso_dune_autre_structure_depuis_la_grille(self, directeur_client, autre_grille):
        c = conso_dict(autre_grille, pk=autre_grille["conso"].pk, etat="absentj", prestation=None)
        enregistrer(directeur_client, {"consommations": {"k": [c]}, "prestations": {}, "memos": {}, "suppressions": AUCUNE_SUPPRESSION})
        autre_grille["conso"].refresh_from_db()
        assert autre_grille["conso"].etat == "reservation"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: consommations/views/gestionnaire.py Get_data_grille : si aucune activite du directeur n'est ouverte, l'activite postee (Activite.objects.get(pk=...)) d'une autre structure reste selectionnee")
    def test_la_grille_naffiche_pas_une_activite_dune_autre_structure(self, directeur_client, grille, autre_grille):
        """Aucune activité du directeur n'est ouverte ce jour-là : la grille ne doit pas se rabattre sur l'activité voisine."""
        from core.models import Ouverture
        Ouverture.objects.filter(activite=grille["activite"]).delete()
        donnees = {"consommations": {}, "prestations": {}, "memos": {}, "suppressions": AUCUNE_SUPPRESSION, "options": {},
                   "periode": {"mode": "jour", "selections": {"jour": str(JOUR)}, "periodes": ["%s;%s" % (JOUR, JOUR)]},
                   "activite": autre_grille["activite"].pk}
        r = directeur_client.post(reverse("gestionnaire_conso"), {"type_submit": "MAJ", "donnees": json.dumps(donnees)})
        assert r.status_code == 200
        assert r.context["data"]["selection_activite"] != autre_grille["activite"]
        assert str(autre_grille["conso"].pk) not in [str(o["pk"]) for o in json.loads(r.context["data"]["liste_conso_json"])]


@pytest.mark.django_db
class TestRecherche:
    """Listes de choix de la grille, alimentées en AJAX."""

    @pytest.mark.parametrize("name, cle", [
        pytest.param("ajax_get_individus", "enfant", marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
            "BUG (données personnelles): consommations/views/grille.py Get_individus renvoie les individus de toutes les structures"))),
        pytest.param("ajax_get_familles", "famille", marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
            "BUG (données personnelles): consommations/views/grille_forfaits.py Get_familles renvoie les familles de toutes les structures"))),
    ])
    def test_seules_les_fiches_de_ses_structures_sont_proposees(self, directeur_client, grille, autre_grille, name, cle):
        ids = {resultat["id"] for resultat in directeur_client.get(reverse(name), {"term": ""}, **AJAX).json()["results"]}
        assert grille[cle].pk in ids
        assert autre_grille[cle].pk not in ids

    def test_seules_les_activites_de_ses_structures_sont_proposees(self, directeur_client, grille, autre_grille):
        html = directeur_client.get(reverse("ajax_get_activites"), **AJAX).content.decode()
        assert grille["activite"].nom in html
        assert autre_grille["activite"].nom not in html
