"""Paramétrage des modèles de planning des collaborateurs (lignes saisies en JSON dans le formulaire)."""

import json

import pytest
from core.models import LigneModelePlanningCollaborateur, ModelePlanningCollaborateur
from django.urls import reverse
from tests.bureau.collaborateurs_fixtures import *  # noqa: F401,F403
from tests.bureau.collaborateurs_fixtures import AJAX, lignes_liste


def ligne(type_evenement, **extra):
    data = {"idligne": "", "jour": 0, "periode": "TOUTES", "heure_debut": "09:00:00", "heure_fin": "12:00:00",
            "type_evenement": type_evenement.pk, "titre": "Accueil"}
    data.update(extra)
    return data


def donnees(lignes, **extra):
    data = {"nom": "Semaine type", "observations": "", "lignes": json.dumps(lignes)}
    data.update(extra)
    return data


@pytest.mark.django_db
class TestModelesPlanning:
    def test_ajout(self, directeur_client, type_evenement):
        response = directeur_client.post(reverse("modeles_plannings_collaborateurs_ajouter"), donnees(
            [ligne(type_evenement), ligne(type_evenement, jour=2, heure_debut="14:00:00", heure_fin="17:30:00", titre="Atelier")], inclure_feries="on"))
        assert response.status_code == 302, response.context["form"].errors if response.context else ""
        modele = ModelePlanningCollaborateur.objects.get()
        assert (modele.nom, modele.inclure_feries) == ("Semaine type", True)
        lignes = LigneModelePlanningCollaborateur.objects.filter(modele=modele).order_by("jour")
        assert [(lg.jour, lg.titre, str(lg.heure_debut), str(lg.heure_fin), lg.type_evenement) for lg in lignes] == [
            (0, "Accueil", "09:00:00", "12:00:00", type_evenement), (2, "Atelier", "14:00:00", "17:30:00", type_evenement)]

    def test_ajout_sans_ligne_refuse(self, directeur_client, type_evenement):
        response = directeur_client.post(reverse("modeles_plannings_collaborateurs_ajouter"), donnees([]))
        assert response.status_code == 200
        assert any("au moins un évènement" in str(m) for m in response.context["messages"])
        assert not ModelePlanningCollaborateur.objects.exists()

    def test_ajout_sans_nom_refuse(self, directeur_client, type_evenement):
        response = directeur_client.post(reverse("modeles_plannings_collaborateurs_ajouter"), donnees([ligne(type_evenement)], nom=""))
        assert response.status_code == 200 and "nom" in response.context["form"].errors
        assert not LigneModelePlanningCollaborateur.objects.exists()

    def test_modification_ajoute_modifie_et_supprime_des_lignes(self, directeur_client, type_evenement):
        modele = ModelePlanningCollaborateur.objects.create(nom="Ancien")
        gardee = LigneModelePlanningCollaborateur.objects.create(modele=modele, jour=0, heure_debut="09:00", heure_fin="12:00", type_evenement=type_evenement, titre="Garde")
        supprimee = LigneModelePlanningCollaborateur.objects.create(modele=modele, jour=1, heure_debut="09:00", heure_fin="12:00", type_evenement=type_evenement)
        url = reverse("modeles_plannings_collaborateurs_modifier", args=[modele.pk])
        contexte = directeur_client.get(url).context["form"].fields["lignes"].initial
        assert {lg["idligne"] for lg in json.loads(contexte)} == {gardee.pk, supprimee.pk}

        response = directeur_client.post(url, donnees([ligne(type_evenement, idligne=gardee.pk, titre="Modifiée"), ligne(type_evenement, jour=4)], nom="Nouveau"))
        assert response.status_code == 302
        modele.refresh_from_db()
        assert modele.nom == "Nouveau"
        assert not LigneModelePlanningCollaborateur.objects.filter(pk=supprimee.pk).exists()
        assert sorted(LigneModelePlanningCollaborateur.objects.filter(modele=modele).values_list("jour", "titre")) == [(0, "Modifiée"), (4, "Accueil")]

    def test_suppression_supprime_les_lignes(self, directeur_client, type_evenement):
        modele = ModelePlanningCollaborateur.objects.create(nom="À supprimer")
        LigneModelePlanningCollaborateur.objects.create(modele=modele, jour=0, heure_debut="09:00", heure_fin="12:00", type_evenement=type_evenement)
        assert directeur_client.post(reverse("modeles_plannings_collaborateurs_supprimer", args=[modele.pk])).status_code == 302
        assert not ModelePlanningCollaborateur.objects.exists() and not LigneModelePlanningCollaborateur.objects.exists()

    def test_liste(self, directeur_client):
        ModelePlanningCollaborateur.objects.create(nom="B modèle", observations="obs")
        ModelePlanningCollaborateur.objects.create(nom="A modèle")
        lignes = lignes_liste(directeur_client, reverse("modeles_plannings_collaborateurs_liste"), ["idmodele", "nom", "observations"], ordre=1)
        assert [ligne["nom"] for ligne in lignes] == ["A modèle", "B modèle"]

    def test_ajax_formulaire_de_ligne(self, directeur_client, type_evenement):
        url = reverse("ajax_modeles_plannings_collaborateurs_form_ligne")
        html = directeur_client.post(url, {"action": "ajouter"}, **AJAX).json()["form_html"]
        assert "Présence" in html

    def test_ajax_validation_de_ligne(self, directeur_client, type_evenement):
        url = reverse("ajax_modeles_plannings_collaborateurs_form_ligne")
        response = directeur_client.post(url, {"action": "valider", "index": "3", "jour": 1, "periode": "VACANCES", "heure_debut": "08:00",
                                               "heure_fin": "10:00", "type_evenement": type_evenement.pk, "titre": "T"}, **AJAX)
        assert response.json() == {"valeur": {"idligne": "", "jour": 1, "periode": "VACANCES", "heure_debut": "08:00:00", "heure_fin": "10:00:00",
                                              "type_evenement": type_evenement.pk, "titre": "T"}, "index": "3"}

    def test_ajax_validation_de_ligne_incomplete(self, directeur_client, type_evenement):
        url = reverse("ajax_modeles_plannings_collaborateurs_form_ligne")
        response = directeur_client.post(url, {"action": "valider", "jour": 1, "periode": "TOUTES", "heure_debut": "08:00", "heure_fin": ""}, **AJAX)
        assert response.status_code == 401 and len(response.json()["erreur"]) == 2
