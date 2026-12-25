"""Gestion des collaborateurs hors fiche : planning (AJAX), application de modèles de planning, liste des contrats,
fusion de contrats vers Word, questionnaire, emails/SMS et coordonnées GPS."""

import datetime
import json
from unittest import mock

import pytest
from core.models import (
    Collaborateur,
    ContratCollaborateur,
    DestinataireSMS,
    EvenementCollaborateur,
    GroupeCollaborateurs,
    LigneModelePlanningCollaborateur,
    Mail,
    ModeleEmail,
    ModelePlanningCollaborateur,
    ModeleWord,
    QuestionnaireQuestion,
    QuestionnaireReponse,
    SMS,
)
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse
from tests.bureau.collaborateurs_fixtures import *  # noqa: F401,F403
from tests.bureau.collaborateurs_fixtures import AJAX, dans, lignes_liste, make_docx, texte_docx

JOUR = datetime.timedelta(days=1)

# Droits commentés dans menu.py : aucun groupe ne les donne, seul un superutilisateur ouvre ces pages en production
pytestmark = pytest.mark.droits("planning_collaborateurs", "appliquer_modele_planning", "fusionner_contrats_word")


def lundi(semaine=0):
    debut = datetime.date(2999, 3, 1)
    return debut + datetime.timedelta(days=(7 - debut.weekday()) % 7 + 7 * semaine)


def fr(date):
    return date.strftime("%d/%m/%Y")


def periode(debut, fin):
    return "%s-%s" % (fr(debut), fr(fin))


def evt(collab, type_evenement, jour, h_debut=9, h_fin=11, titre="Accueil"):
    return EvenementCollaborateur.objects.create(
        collaborateur=collab, type_evenement=type_evenement, titre=titre,
        date_debut=datetime.datetime.combine(jour, datetime.time(h_debut)), date_fin=datetime.datetime.combine(jour, datetime.time(h_fin)))


def post_ajax(client, name, data):
    return client.post(reverse(name), data, **AJAX)


@pytest.fixture
def modele(db, type_evenement):
    modele = ModelePlanningCollaborateur.objects.create(nom="Lundi matin")
    LigneModelePlanningCollaborateur.objects.create(modele=modele, jour=0, heure_debut=datetime.time(9), heure_fin=datetime.time(12),
                                                    type_evenement=type_evenement, titre="Accueil")
    return modele


@pytest.fixture
def contrat_ouvert(collab, poste):
    return ContratCollaborateur.objects.create(collaborateur=collab, type_poste=poste, date_debut=lundi() - 10 * JOUR)


@pytest.fixture
def media_word(settings, tmp_path):
    """Les modèles Word sont lus à BASE_DIR + url : on pointe BASE_DIR et MEDIA_ROOT vers un répertoire jetable."""
    settings.BASE_DIR = str(tmp_path)
    settings.MEDIA_ROOT = str(tmp_path / "media")
    return tmp_path


# ------------------------------------------------------------------------------------------------ Planning

@pytest.mark.django_db
class TestPlanningAjax:
    def test_page_planning(self, directeur_client):
        assert directeur_client.get(reverse("planning_collaborateurs")).status_code == 200

    def test_ajax_exige_une_requete_ajax(self, directeur_client):
        assert directeur_client.post(reverse("ajax_planning_collaborateurs_get_collaborateurs")).status_code == 400

    def test_ajax_refuse_les_anonymes(self, client, db):
        assert client.post(reverse("ajax_planning_collaborateurs_get_collaborateurs"), **AJAX).status_code == 403

    def test_collaborateurs_periode_invalide(self, directeur_client):
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_collaborateurs", {"date_debut": "n'importe quoi", "date_fin": ""})
        assert response.status_code == 401
        assert "erronée" in response.json()["erreur"]

    def test_collaborateurs_avec_contrat_sur_la_periode(self, directeur_client, contrat_ouvert, type_evenement, poste):
        collab = contrat_ouvert.collaborateur
        sans_contrat = Collaborateur.objects.create(nom="Zéro", prenom="Z")
        contrat_fini = Collaborateur.objects.create(nom="Fini", prenom="F")
        ContratCollaborateur.objects.create(collaborateur=contrat_fini, type_poste=poste, date_debut=lundi() - 30 * JOUR, date_fin=lundi() - 20 * JOUR)
        evt(collab, type_evenement, lundi(), 9, 11)
        evt(collab, type_evenement, lundi(1), 14, 15)
        evt(collab, type_evenement, lundi(5), 9, 17)  # hors période
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_collaborateurs",
                             {"date_debut": str(lundi()), "date_fin": str(lundi(1) + 6 * JOUR)})
        assert response.status_code == 200
        assert response.json()["collaborateurs"] == [
            {"id": str(collab.pk), "title": "Martin Alice", "nom_collaborateur": "Martin Alice", "duree": "3h00"}]
        assert sans_contrat.pk and contrat_fini.pk

    def test_collaborateurs_masque_les_autres_groupes(self, directeur_client, collab, collab_prive, poste):
        for c in (collab, collab_prive):
            ContratCollaborateur.objects.create(collaborateur=c, type_poste=poste, date_debut=lundi() - JOUR)
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_collaborateurs",
                             {"date_debut": str(lundi()), "date_fin": str(lundi() + 6 * JOUR)})
        assert [c["title"] for c in response.json()["collaborateurs"]] == ["Martin Alice"]

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/planning_collaborateurs.py:Get_collaborateurs joint contrats et groupes sans "
                              "distinct : un collaborateur ayant deux contrats sur la période apparaît deux fois, durée doublée.")
    def test_collaborateurs_deux_contrats_sur_la_periode(self, directeur_client, contrat_ouvert, type_evenement, poste):
        collab = contrat_ouvert.collaborateur
        ContratCollaborateur.objects.create(collaborateur=collab, type_poste=poste, date_debut=lundi() - 5 * JOUR, date_fin=lundi() + 30 * JOUR)
        evt(collab, type_evenement, lundi(), 9, 11)
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_collaborateurs",
                             {"date_debut": str(lundi()), "date_fin": str(lundi() + 6 * JOUR)})
        assert [(c["title"], c["duree"]) for c in response.json()["collaborateurs"]] == [("Martin Alice", "2h00")]

    def test_evenements_de_la_periode(self, directeur_client, collab, type_evenement):
        dans_periode = evt(collab, type_evenement, lundi(), 9, 11, titre="")
        evt(collab, type_evenement, lundi(10))
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_evenements",
                             {"date_debut": str(lundi()), "date_fin": str(lundi() + 6 * JOUR)})
        [e] = response.json()["evenements"]
        assert e == {"id": str(dans_periode.pk), "title": "Présence", "resourceId": str(collab.pk), "start": "%s 09:00:00" % lundi(),
                     "end": "%s 11:00:00" % lundi(), "color": "#ff0000", "allDay": False}

    def test_evenements_masque_les_autres_groupes(self, directeur_client, collab, collab_prive, type_evenement):
        evt(collab, type_evenement, lundi(), titre="Visible")
        evt(collab_prive, type_evenement, lundi(), titre="Caché")
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_evenements",
                             {"date_debut": str(lundi()), "date_fin": str(lundi() + JOUR)})
        assert [e["title"] for e in response.json()["evenements"]] == ["Visible"]

    def test_evenements_periode_invalide(self, directeur_client):
        assert post_ajax(directeur_client, "ajax_planning_collaborateurs_get_evenements", {"date_debut": "x", "date_fin": "y"}).status_code == 401

    def test_formulaire_vide_et_prerempli(self, directeur_client, collab):
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_form_detail_evenement", {"idevenement": ""})
        assert "form_html" in response.json()
        data_event = json.dumps({"collaborateur": collab.pk, "date_debut": "%s 09:00" % lundi(), "date_fin": "%s 10:30" % lundi()})
        html = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_form_detail_evenement", {"idevenement": "", "data_event": data_event}).json()["form_html"]
        assert 'value="%s 09:00' % fr(lundi()) in html

    def test_formulaire_evenement_existant(self, directeur_client, collab, type_evenement):
        evenement = evt(collab, type_evenement, lundi(), titre="Mon titre")
        html = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_form_detail_evenement", {"idevenement": evenement.pk}).json()["form_html"]
        assert "Mon titre" in html and "supprimer_evenement(%d)" % evenement.pk in html

    def test_creation_depuis_le_planning(self, directeur_client, collab, type_evenement):
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_valid_form_detail_evenement", {
            "idevenement": "None", "collaborateur": collab.pk, "type_evenement": type_evenement.pk, "titre": "Permanence",
            "date_debut": "%s 08:00" % fr(lundi()), "date_fin": "%s 09:30" % fr(lundi()), "selection_periode": "UNIQUE"})
        assert response.json() == {"succes": True}
        evenement = EvenementCollaborateur.objects.get()
        assert (evenement.collaborateur, evenement.titre, evenement.date_fin.time()) == (collab, "Permanence", datetime.time(9, 30))

    def test_modification_depuis_le_planning(self, directeur_client, collab, type_evenement):
        evenement = evt(collab, type_evenement, lundi(), titre="Avant")
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_valid_form_detail_evenement", {
            "idevenement": evenement.pk, "collaborateur": collab.pk, "type_evenement": type_evenement.pk, "titre": "Après",
            "date_debut": "%s 08:00" % fr(lundi()), "date_fin": "%s 09:30" % fr(lundi()), "selection_periode": "UNIQUE"})
        assert response.json() == {"succes": True}
        evenement.refresh_from_db()
        assert (evenement.titre, evenement.date_debut.hour) == ("Après", 8)

    @pytest.mark.xfail(strict=True, raises=TypeError,
                       reason="BUG: collaborateurs/views/planning_collaborateurs.py:Valid_form_detail_evenement fait ', '.join() sur des "
                              "messages d'erreur lazy (gettext_lazy) : TypeError (HTTP 500) au lieu de la réponse JSON 401. "
                              "Même défaut dans locations/views/planning_locations.py:Valid_form_detail_location.")
    def test_creation_invalide_renvoie_les_erreurs(self, directeur_client, collab, type_evenement):
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_valid_form_detail_evenement", {
            "idevenement": "None", "collaborateur": collab.pk, "titre": "Sans catégorie",
            "date_debut": "%s 08:00" % fr(lundi()), "date_fin": "%s 09:30" % fr(lundi()), "selection_periode": "UNIQUE"})
        assert response.status_code == 401
        assert response.json()["erreur"]
        assert not EvenementCollaborateur.objects.exists()

    def test_deplacer_un_evenement(self, directeur_client, collab, type_evenement):
        autre = Collaborateur.objects.create(nom="Dest", prenom="D")
        evenement = evt(collab, type_evenement, lundi())
        data_event = {"idevenement": evenement.pk, "collaborateur": autre.pk, "date_debut": "%s 13:00" % lundi(1), "date_fin": "%s 15:00" % lundi(1)}
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_modifier_evenement", {"data_event": json.dumps(data_event)})
        assert response.json() == {"succes": True}
        evenement.refresh_from_db()
        assert (evenement.collaborateur, evenement.date_debut, evenement.date_fin) == (
            autre, datetime.datetime.combine(lundi(1), datetime.time(13)), datetime.datetime.combine(lundi(1), datetime.time(15)))

    def test_deplacer_avec_dates_invalides(self, directeur_client, collab, type_evenement):
        evenement = evt(collab, type_evenement, lundi())
        data_event = {"idevenement": evenement.pk, "date_debut": "nimporte", "date_fin": ""}
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_modifier_evenement", {"data_event": json.dumps(data_event)})
        assert response.status_code == 401
        evenement.refresh_from_db()
        assert evenement.date_debut.date() == lundi()

    def test_supprimer_un_evenement(self, directeur_client, collab, type_evenement):
        evenement = evt(collab, type_evenement, lundi())
        assert post_ajax(directeur_client, "ajax_planning_collaborateurs_supprimer_evenement", {"idevenement": evenement.pk}).json() == {"succes": True}
        assert not EvenementCollaborateur.objects.exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/planning_collaborateurs.py:Supprimer_evenement (et Modifier_evenement, "
                              "Valid_form_detail_evenement) n'appliquent pas le périmètre des groupes superviseurs : n'importe "
                              "quel utilisateur peut supprimer l'évènement d'un collaborateur qu'il ne supervise pas.")
    def test_supprimer_evenement_hors_perimetre(self, directeur_client, collab_prive, type_evenement):
        evenement = evt(collab_prive, type_evenement, lundi())
        post_ajax(directeur_client, "ajax_planning_collaborateurs_supprimer_evenement", {"idevenement": evenement.pk})
        assert EvenementCollaborateur.objects.filter(pk=evenement.pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/planning_collaborateurs.py:Modifier_evenement ne contrôle pas le périmètre "
                              "des groupes superviseurs (déplacement d'un évènement d'un collaborateur non supervisé).")
    def test_deplacer_evenement_hors_perimetre(self, directeur_client, collab_prive, type_evenement):
        evenement = evt(collab_prive, type_evenement, lundi())
        data_event = {"idevenement": evenement.pk, "date_debut": "%s 13:00" % lundi(1), "date_fin": "%s 15:00" % lundi(1)}
        post_ajax(directeur_client, "ajax_planning_collaborateurs_modifier_evenement", {"data_event": json.dumps(data_event)})
        evenement.refresh_from_db()
        assert evenement.date_debut.date() == lundi()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/forms/collaborateur_evenements.py : le champ collaborateur accepte "
                              "Collaborateur.objects.all() : on peut créer un évènement pour un collaborateur hors périmètre.")
    def test_creer_evenement_pour_collaborateur_hors_perimetre(self, directeur_client, collab_prive, type_evenement):
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_valid_form_detail_evenement", {
            "idevenement": "None", "collaborateur": collab_prive.pk, "type_evenement": type_evenement.pk, "titre": "Intrus",
            "date_debut": "%s 08:00" % fr(lundi()), "date_fin": "%s 09:30" % fr(lundi()), "selection_periode": "UNIQUE"})
        assert response.status_code == 401
        assert not EvenementCollaborateur.objects.exists()

    def test_appliquer_un_modele_depuis_le_planning(self, directeur_client, collab, modele, contrat_ouvert):
        html = post_ajax(directeur_client, "ajax_planning_collaborateurs_get_form_appliquer_modele", {}).json()["form_html"]
        assert "Lundi matin" in html and "Martin" in html
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_valid_form_appliquer_modele", {
            "periode": periode(lundi(), lundi(1) + 6 * JOUR), "collaborateurs": [collab.pk], "modeles": [modele.pk]})
        body = response.json()
        assert response.status_code == 200 and body["succes"] is True
        assert ["SUCCESS", "Martin Alice : 2 évènements ont été générés"] in body["messages"]
        assert EvenementCollaborateur.objects.filter(collaborateur=collab).count() == 2

    def test_appliquer_un_modele_formulaire_invalide(self, directeur_client, modele):
        response = post_ajax(directeur_client, "ajax_planning_collaborateurs_valid_form_appliquer_modele", {"periode": ""})
        assert response.status_code == 401 and response.json()["succes"] is False


# --------------------------------------------------------------------------------- Appliquer un modèle

@pytest.mark.django_db
class TestAppliquerModele:
    def test_depuis_la_fiche(self, directeur_client, collab, modele, contrat_ouvert):
        url = reverse("collaborateur_appliquer_modele_planning", args=[collab.pk])
        response = directeur_client.post(url, {"periode": periode(lundi(), lundi(2) + 6 * JOUR), "modeles": [modele.pk]})
        assert response.status_code == 302 and response.url == reverse("collaborateur_evenements_liste", args=[collab.pk])
        assert EvenementCollaborateur.objects.filter(collaborateur=collab).count() == 3
        messages = [str(m) for m in directeur_client.get(response.url).context["messages"]]
        assert "3 évènements ont été générés" in messages

    def test_depuis_la_fiche_hors_contrat(self, directeur_client, collab, modele):
        url = reverse("collaborateur_appliquer_modele_planning", args=[collab.pk])
        response = directeur_client.post(url, {"periode": periode(lundi(), lundi(1) + 6 * JOUR), "modeles": [modele.pk]})
        messages = [str(m) for m in directeur_client.get(response.url).context["messages"]]
        assert any("2 évènements n'ont pas été générés" in m for m in messages)
        assert not EvenementCollaborateur.objects.exists()

    def test_depuis_la_fiche_sans_evenement_a_generer(self, directeur_client, collab, modele, contrat_ouvert):
        url = reverse("collaborateur_appliquer_modele_planning", args=[collab.pk])
        response = directeur_client.post(url, {"periode": periode(lundi() + JOUR, lundi() + 5 * JOUR), "modeles": [modele.pk]})
        assert response.status_code == 200
        assert any("Il n'existe aucun évènement" in str(m) for m in response.context["messages"])

    def test_depuis_la_fiche_sans_modele(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_appliquer_modele_planning", args=[collab.pk]), {"periode": periode(lundi(), lundi(1))})
        assert response.status_code == 200
        assert not EvenementCollaborateur.objects.exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/collaborateur_appliquer_modele_planning.py:get_context_data écrase context['form'] "
                              "par un formulaire vierge : après un POST invalide, les erreurs de validation ne sont jamais affichées "
                              "(idem collaborateurs/views/appliquer_modele_planning.py).")
    def test_erreurs_de_validation_affichees(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_appliquer_modele_planning", args=[collab.pk]), {"periode": periode(lundi(), lundi(1))})
        assert "modeles" in response.context["form"].errors

    def test_en_masse_page(self, directeur_client, collab, collab_prive, modele):
        response = directeur_client.get(reverse("appliquer_modele_planning"))
        assert response.status_code == 200
        assert list(response.context["form"].fields["collaborateurs"].queryset) == [collab]

    def test_en_masse(self, directeur_client, collab, modele, contrat_ouvert, poste):
        autre = Collaborateur.objects.create(nom="Bernard", prenom="Luc")
        ContratCollaborateur.objects.create(collaborateur=autre, type_poste=poste, date_debut=lundi() - JOUR)
        response = directeur_client.post(reverse("appliquer_modele_planning"), {
            "periode": periode(lundi(), lundi() + 6 * JOUR), "collaborateurs": [collab.pk, autre.pk], "modeles": [modele.pk]})
        assert response.status_code == 302 and response.url == reverse("collaborateurs_toc")
        assert EvenementCollaborateur.objects.filter(collaborateur=collab).count() == 1
        assert EvenementCollaborateur.objects.filter(collaborateur=autre).count() == 1

    def test_en_masse_collaborateur_hors_perimetre_refuse(self, directeur_client, collab_prive, modele, poste):
        ContratCollaborateur.objects.create(collaborateur=collab_prive, type_poste=poste, date_debut=lundi() - JOUR)
        response = directeur_client.post(reverse("appliquer_modele_planning"), {
            "periode": periode(lundi(), lundi() + 6 * JOUR), "collaborateurs": [collab_prive.pk], "modeles": [modele.pk]})
        assert response.status_code == 200
        assert not EvenementCollaborateur.objects.exists()


# ------------------------------------------------------------------------------------------------- Contrats

@pytest.mark.django_db
class TestListeContrats:
    COLONNES = ["idcontrat", "date_debut", "date_fin", "collaborateur", "type_poste"]

    def test_liste_filtree_par_perimetre(self, directeur_client, contrat, collab_prive, poste):
        ContratCollaborateur.objects.create(collaborateur=collab_prive, type_poste=poste, date_debut=dans(0))
        lignes = lignes_liste(directeur_client, reverse("contrats_liste"), self.COLONNES)
        assert [(ligne["collaborateur"], ligne["type_poste"]) for ligne in lignes] == [("Martin Alice", "Animateur")]

    def test_superviseur_voit_ses_contrats(self, autre_client, contrat, collab_prive, poste):
        ContratCollaborateur.objects.create(collaborateur=collab_prive, type_poste=poste, date_debut=dans(0))
        lignes = lignes_liste(autre_client, reverse("contrats_liste"), self.COLONNES)
        assert sorted(ligne["collaborateur"] for ligne in lignes) == ["Martin Alice", "Secret Bob"]

    def test_pas_de_doublon_avec_deux_groupes(self, directeur_client, directeur, contrat):
        for nom in ("G1", "G2"):
            groupe = GroupeCollaborateurs.objects.create(nom=nom)
            groupe.superviseurs.add(directeur)
            contrat.collaborateur.groupes.add(groupe)
        assert len(lignes_liste(directeur_client, reverse("contrats_liste"), self.COLONNES)) == 1

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/fusionner_contrats_word.py:Liste ne filtre pas sur les groupes superviseurs "
                              "(contrairement à liste_contrats) : les contrats de tous les collaborateurs sont listés.")
    def test_liste_de_fusion_filtree_par_perimetre(self, directeur_client, contrat, collab_prive, poste):
        ContratCollaborateur.objects.create(collaborateur=collab_prive, type_poste=poste, date_debut=dans(0))
        colonnes = ["check"] + self.COLONNES
        lignes = lignes_liste(directeur_client, reverse("fusionner_contrats_word"), colonnes, ordre=1)
        assert [ligne["collaborateur"] for ligne in lignes] == ["Martin Alice"]

    def test_liste_de_fusion(self, directeur_client, contrat):
        assert directeur_client.get(reverse("fusionner_contrats_word")).status_code == 200
        lignes = lignes_liste(directeur_client, reverse("fusionner_contrats_word"), ["check"] + self.COLONNES)
        assert [ligne["collaborateur"] for ligne in lignes] == ["Martin Alice"]


@pytest.fixture
def modele_word(db, media_word):
    champs = ["{CONTRAT_TYPE_POSTE}", "{COLLABORATEUR_NOM}", "{COLLABORATEUR_PRENOM}", "{COLLABORATEUR_VILLE}", "{CONTRAT_DATE_DEBUT}",
              "{ORGANISATEUR_NOM}", "{QUESTION}"]
    chemin = media_word / "modele.docx"
    make_docx(chemin, champs)
    return ModeleWord.objects.create(categorie="contrat_collaborateur", nom="Contrat type", defaut=True,
                                     fichier=SimpleUploadedFile("modele.docx", chemin.read_bytes()))


def fichier_genere(media_word, url):
    return media_word / url.replace("/media/", "media/", 1).lstrip("/")


@pytest.mark.django_db
class TestFusionWord:
    def test_page_voir_contrat(self, directeur_client, contrat, modele_word):
        response = directeur_client.get(reverse("collaborateur_voir_contrat", args=[contrat.collaborateur_id, contrat.pk]))
        assert response.status_code == 200
        assert response.context["idcontrat"] == contrat.pk

    def test_page_voir_contrat_hors_perimetre(self, directeur_client, collab_prive, poste):
        contrat = ContratCollaborateur.objects.create(collaborateur=collab_prive, type_poste=poste, date_debut=dans(0))
        assert directeur_client.get(reverse("collaborateur_voir_contrat", args=[collab_prive.pk, contrat.pk])).status_code == 403

    def test_fusion_d_un_contrat(self, directeur_client, contrat, modele_word, media_word):
        contrat.collaborateur.ville_resid = "LYON"
        contrat.collaborateur.save()
        response = post_ajax(directeur_client, "ajax_collaborateur_fusionner_contrat",
                             {"idcontrat": contrat.pk, "form_modele": json.dumps({"modele": modele_word.pk})})
        assert response.status_code == 200, response.content
        texte = texte_docx(fichier_genere(media_word, response.json()["nom_fichier"]))
        for attendu in ("Animateur", "Martin", "Alice", "LYON", dans(-30).strftime("%d/%m/%Y")):
            assert attendu in texte

    def test_fusion_avec_reponse_de_questionnaire(self, directeur_client, contrat, modele_word, media_word, structure):
        question = QuestionnaireQuestion.objects.create(categorie="collaborateur", ordre=1, label="Taille", controle="bloc_texte", structure=structure)
        QuestionnaireReponse.objects.create(question=question, collaborateur=contrat.collaborateur, reponse="Grande")
        ModeleWord.objects.filter(pk=modele_word.pk).update(defaut=True)
        response = post_ajax(directeur_client, "ajax_collaborateur_fusionner_contrat",
                             {"idcontrat": contrat.pk, "form_modele": json.dumps({"modele": modele_word.pk})})
        assert response.status_code == 200

    def test_fusion_sans_modele(self, directeur_client, contrat, modele_word):
        response = post_ajax(directeur_client, "ajax_collaborateur_fusionner_contrat", {"idcontrat": contrat.pk, "form_modele": json.dumps({"modele": ""})})
        assert response.status_code == 401
        assert "modèle" in response.json()["erreur"]

    def test_fusion_de_plusieurs_contrats(self, directeur_client, contrat, modele_word, media_word, poste):
        autre = Collaborateur.objects.create(nom="Durand", prenom="Paul")
        contrat2 = ContratCollaborateur.objects.create(collaborateur=autre, type_poste=poste, date_debut=dans(-3))
        response = post_ajax(directeur_client, "ajax_collaborateur_fusionner_contrats",
                             {"contrats_coches": json.dumps([contrat.pk, contrat2.pk]), "form_modele": json.dumps({"modele": modele_word.pk})})
        assert response.status_code == 200, response.content
        texte = texte_docx(fichier_genere(media_word, response.json()["nom_fichier"]))
        assert "Martin" in texte and "Durand" in texte

    def test_fusion_sans_contrat_coche(self, directeur_client, modele_word):
        response = post_ajax(directeur_client, "ajax_collaborateur_fusionner_contrats",
                             {"contrats_coches": "[]", "form_modele": json.dumps({"modele": modele_word.pk})})
        assert response.status_code == 401
        assert "cocher" in response.json()["erreur"]

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG (données personnelles): collaborateurs/views/collaborateur_voir_contrat.py:Fusionner et "
                              "fusionner_contrats_word.py:Fusionner fusionnent n'importe quel contrat reçu (nom, adresse, tél, mail "
                              "du collaborateur) sans contrôler le périmètre des groupes superviseurs.")
    def test_fusion_contrat_hors_perimetre(self, directeur_client, collab_prive, poste, modele_word):
        contrat = ContratCollaborateur.objects.create(collaborateur=collab_prive, type_poste=poste, date_debut=dans(0))
        response = post_ajax(directeur_client, "ajax_collaborateur_fusionner_contrat",
                             {"idcontrat": contrat.pk, "form_modele": json.dumps({"modele": modele_word.pk})})
        assert response.status_code in (401, 403, 404)


# ---------------------------------------------------------------------------- Questionnaire, emails, SMS

@pytest.mark.django_db
class TestQuestionnaireEtCommunication:
    def test_questionnaire_filtre_par_structure_et_enregistre(self, directeur_client, collab, structure):
        from tests.unit.factories import StructureFactory

        q = QuestionnaireQuestion.objects.create(categorie="collaborateur", ordre=1, label="Permis", controle="ligne_texte", structure=structure)
        autre = QuestionnaireQuestion.objects.create(categorie="collaborateur", ordre=2, label="Autre structure", controle="ligne_texte", structure=StructureFactory())
        QuestionnaireQuestion.objects.create(categorie="famille", ordre=3, label="Pas collab", controle="ligne_texte", structure=structure)
        url = reverse("collaborateur_questionnaire_modifier", args=[collab.pk])
        form = directeur_client.get(url).context["form"]
        assert list(form.fields) == ["question_%d" % q.pk]

        response = directeur_client.post(url, {"question_%d" % q.pk: "Oui, B", "question_%d" % autre.pk: "ignoré"})
        assert response.status_code == 302 and response.url == reverse("collaborateur_questionnaire", args=[collab.pk])
        assert QuestionnaireReponse.objects.get(collaborateur=collab).reponse == "Oui, B"
        assert directeur_client.get(reverse("collaborateur_questionnaire", args=[collab.pk])).context["form"].fields["question_%d" % q.pk].initial == "Oui, B"

    def test_questionnaire_non_parametre(self, directeur_client, collab):
        response = directeur_client.get(reverse("collaborateur_questionnaire", args=[collab.pk]))
        assert "Aucun questionnaire" in response.content.decode()

    def test_page_email_cree_un_mail_pour_le_collaborateur(self, directeur_client, directeur, collab):
        collab.mail = "alice@perso.test"
        collab.save()
        ModeleEmail.objects.create(categorie="saisie_libre", nom="Libre", objet="Bonjour", html="<p>Salut</p>", defaut=True)
        response = directeur_client.get(reverse("collaborateur_emails_ajouter", args=[collab.pk]))
        assert response.status_code == 200
        mail = Mail.objects.get()
        assert (mail.categorie, mail.objet, mail.utilisateur, mail.verrouillage_destinataires) == ("saisie_libre", "Bonjour", directeur, True)
        [destinataire] = mail.destinataires.all()
        assert (destinataire.collaborateur, destinataire.adresse, destinataire.categorie) == (collab, "alice@perso.test", "collaborateur")

    def test_page_sms_cree_un_sms_pour_le_collaborateur(self, directeur_client, directeur, collab):
        collab.tel_mobile = "06.01.02.03.04"
        collab.save()
        response = directeur_client.get(reverse("collaborateur_sms_ajouter", args=[collab.pk]))
        assert response.status_code == 200
        sms = SMS.objects.get()
        assert sms.utilisateur == directeur
        assert list(DestinataireSMS.objects.filter(sms=sms).values_list("collaborateur_id", "mobile")) == [(collab.pk, "06.01.02.03.04")]

    @pytest.mark.parametrize("name", ["collaborateur_emails_ajouter", "collaborateur_sms_ajouter"])
    def test_communication_hors_perimetre_refusee(self, directeur_client, collab_prive, name):
        assert directeur_client.get(reverse(name, args=[collab_prive.pk])).status_code == 403
        assert not Mail.objects.exists() and not SMS.objects.exists()


class TestCoordonneesGps:
    def _requete(self, **post):
        from django.test import RequestFactory

        return RequestFactory().post("/", post)

    def test_adresse_trouvee(self):
        from collaborateurs.views.collaborateur_coords import Get_coords_gps

        reponse = mock.Mock(content=json.dumps({"features": [{"geometry": {"coordinates": [4.83, 45.76]}}]}).encode())
        with mock.patch("collaborateurs.views.collaborateur_coords.requests.get", return_value=reponse) as get:
            resultat = Get_coords_gps(self._requete(rue="12 rue des Acacias", cp="69001", ville="LYON"))
        assert json.loads(json.loads(resultat.content)["coords"]) == {"lon": 4.83, "lat": 45.76}
        assert "12%20rue%20des%20Acacias%2069001%20LYON" in get.call_args[0][0]

    def test_adresse_introuvable(self):
        from collaborateurs.views.collaborateur_coords import Get_coords_gps

        reponse = mock.Mock(content=json.dumps({"features": []}).encode())
        with mock.patch("collaborateurs.views.collaborateur_coords.requests.get", return_value=reponse):
            resultat = Get_coords_gps(self._requete(rue="?", cp="", ville=""))
        assert resultat.status_code == 401 and json.loads(resultat.content) == {"erreur": "Localisation introuvable"}

    def test_service_indisponible(self):
        from collaborateurs.views.collaborateur_coords import Get_coords_gps

        with mock.patch("collaborateurs.views.collaborateur_coords.requests.get", side_effect=ConnectionError):
            assert Get_coords_gps(self._requete(rue="1", cp="1", ville="1")).status_code == 401
