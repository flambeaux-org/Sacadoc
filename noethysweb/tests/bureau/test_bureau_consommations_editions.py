"""Éditions des consommations : liste (PDF / Excel), état global (PDF), traitement par lot, forfaits, détail."""

import datetime
import json
from decimal import Decimal

import pytest
from core.models import Consommation, Prestation
from django.urls import reverse
from pypdf import PdfReader
from tests.bureau.consommations_helpers import (  # noqa: F401
    AJAX, JOUR, autre_grille, conso_dict, grille,
)
from tests.bureau.test_bureau_consommations_listes import creer_conso

# Droits absents des groupes de directeurs : ces pages ne s'ouvrent en production que pour un superutilisateur
pytestmark = pytest.mark.droits("edition_liste_conso", "etat_global")


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    return tmp_path


def texte_pdf(media, nom_fichier):
    return "\n".join(page.extract_text() for page in PdfReader(str(media) + nom_fichier).pages)


def parametres_liste(g, date=JOUR, **kw):
    return {
        "date": str(date), "groupes": str(g["groupe"].pk), "unites": json.dumps({str(g["activite"].pk): ["consommation_%d_afficher" % g["unite"].pk]}),
        "colonnes_perso": "[]", "orientation": "automatique", "regroupement_scolarite": "aucun", "nbre_lignes_vierges": 0,
        "couleur_fond_titre": "#D0D0D0", "couleur_fond_entetes": "#F0F0F0", "couleur_fond_total": "#D0D0D0", "activite_taille_nom": 5,
        "regroupement_groupe": "on", "afficher_age": "on", "afficher_photos": "non", "tri": "nom", "ordre": "croissant", "hauteur_ligne_individu": "automatique",
        "largeur_colonne_nom": "automatique", "largeur_colonne_age": "automatique", "largeur_colonne_unite": "automatique",
        "largeur_colonne_perso": "40", "largeur_colonne_informations": "automatique", "afficher_informations": "on", **kw,
    }


@pytest.mark.django_db
class TestEditionListeConso:
    def test_page(self, directeur_client, grille):
        r = directeur_client.get(reverse("edition_liste_conso"))
        assert r.status_code == 200 and "form_parametres" in r.context

    def test_pdf_contient_les_individus_presents(self, directeur_client, grille, media):
        creer_conso(grille, etat="reservation")
        r = directeur_client.post(reverse("ajax_edition_liste_conso_generer_pdf"), parametres_liste(grille), **AJAX)
        assert r.status_code == 200, r.content
        texte = texte_pdf(media, r.json()["nom_fichier"])
        assert grille["enfant"].nom.upper() in texte.upper() and grille["enfant"].prenom in texte
        assert "Consommations du" in texte and grille["activite"].nom in texte

    def test_pdf_nomme_pas_les_individus_absents_sauf_option(self, directeur_client, grille, media):
        creer_conso(grille, etat="absentj")
        r = directeur_client.post(reverse("ajax_edition_liste_conso_generer_pdf"), parametres_liste(grille), **AJAX)
        assert grille["enfant"].prenom not in texte_pdf(media, r.json()["nom_fichier"])
        r = directeur_client.post(reverse("ajax_edition_liste_conso_generer_pdf"), parametres_liste(grille, afficher_tous_etats="on"), **AJAX)
        assert grille["enfant"].prenom in texte_pdf(media, r.json()["nom_fichier"])

    def test_export_excel(self, directeur_client, grille, media):
        import zipfile
        creer_conso(grille, etat="present")
        r = directeur_client.post(reverse("ajax_edition_liste_conso_exporter_excel"), parametres_liste(grille), **AJAX)
        assert r.status_code == 200, r.content
        nom = r.json()["nom_fichier"]
        assert nom.endswith(".xlsx")
        with zipfile.ZipFile(str(media / nom.lstrip("/"))) as xlsx:
            textes = xlsx.read("xl/sharedStrings.xml").decode()
        assert grille["enfant"].prenom in textes and grille["activite"].nom in textes

    def test_date_manquante_refusee(self, directeur_client, grille):
        data = parametres_liste(grille)
        del data["date"]
        r = directeur_client.post(reverse("ajax_edition_liste_conso_generer_pdf"), data, **AJAX)
        assert r.status_code == 401 and "date" in r.json()["erreur"].lower()

    def test_aucune_activite_cochee_refusee(self, directeur_client, grille):
        r = directeur_client.post(reverse("ajax_edition_liste_conso_generer_pdf"), parametres_liste(grille, groupes=""), **AJAX)
        assert r.status_code == 401 and "activité" in r.json()["erreur"]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/utils/utils_impression_conso.py : les groupes postes ('groupes') ne sont pas filtres par structure, "
        "la liste des consommations d'une autre structure est editee"))
    def test_liste_dune_autre_structure_refusee(self, directeur_client, autre_grille, media):
        r = directeur_client.post(reverse("ajax_edition_liste_conso_generer_pdf"), parametres_liste(autre_grille), **AJAX)
        if r.status_code != 200:
            return
        assert autre_grille["enfant"].prenom not in texte_pdf(media, r.json()["nom_fichier"])


@pytest.mark.django_db
class TestEtatGlobal:
    def test_page(self, directeur_client, grille):
        assert directeur_client.get(reverse("etat_global")).status_code == 200

    def test_parametres_listent_les_unites_ouvertes_sur_la_periode(self, directeur_client, grille):
        from core.models import Unite
        Unite.objects.filter(pk=grille["unite"].pk).update(date_debut=datetime.date(2020, 1, 1), date_fin=datetime.date(2999, 1, 1))
        periode = {"periode": "%s - %s" % (JOUR.strftime("%d/%m/%Y"), JOUR.strftime("%d/%m/%Y"))}
        activites = [{"name": "choix_activites", "value": "activites"}, {"name": "liste_activites", "value": str(grille["activite"].pk)}]
        r = directeur_client.post(reverse("ajax_etat_global_appliquer_parametres"), {"form_selection_periode": json.dumps(periode), "form_selection_activites": json.dumps(activites)}, **AJAX)
        assert r.status_code == 200
        assert list(r.context["dict_unites"].keys()) == [grille["activite"]]

    def test_parametres_sans_periode_refuses(self, directeur_client, grille):
        r = directeur_client.post(reverse("ajax_etat_global_appliquer_parametres"), {"form_selection_periode": json.dumps({}), "form_selection_activites": json.dumps([])}, **AJAX)
        assert r.status_code == 401 and "période" in r.json()["erreur"]

    def _pdf(self, client, g, type_calcul="0", coeff="2", **options):
        """Le navigateur poste `JSON.stringify($(form).serialize())` : le 1er champ du corps est donc '"liste_parametres'."""
        from urllib.parse import quote, urlencode
        unite = {"type": type_calcul, "coeff": coeff, "formule": "", "arrondi": "", "duree_seuil": "", "duree_plafond": "", "heure_seuil": "", "heure_plafond": ""}
        parametres = {str(g["unite"].pk): unite, "periode": "%s;%s" % (JOUR, JOUR)}
        champs = {"regroupement_principal": "aucun", "format_donnees": "horaire", "orientation": "portrait", "couleur_ligne_age": "#C0C0C0",
                  "couleur_ligne_total": "#EAEAEA", "couleur_case_regroupement": "#000000", "couleur_texte_regroupement": "#ffffff",
                  "etat_consommations": "reservation", "plafond_journalier_individu": 0, "jours_hors_vacances": [0, 1, 2, 3, 4, 5, 6], "jours_vacances": [0, 1, 2, 3, 4, 5, 6], **options}
        corps = '"liste_parametres=%s&%s&fin=1"' % (quote(json.dumps(parametres)), urlencode(champs, doseq=True))
        return client.post(reverse("ajax_etat_global_generer_pdf"), corps, content_type="application/x-www-form-urlencoded", **AJAX)

    def test_pdf_selon_coefficient(self, directeur_client, grille, media):
        creer_conso(grille)
        r = self._pdf(directeur_client, grille)
        assert r.status_code == 200, r.content
        texte = texte_pdf(media, r.json()["nom_fichier"])
        assert "Etat global" in texte and "1 individus | 1 familles" in texte
        assert "2h00" in texte  # une conso x coefficient 2 h

    def test_pdf_ne_compte_que_les_etats_demandes(self, directeur_client, grille, media):
        creer_conso(grille, etat="absentj")
        r = self._pdf(directeur_client, grille)
        assert "0 individus" in texte_pdf(media, r.json()["nom_fichier"])

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/views/etat_global.py Appliquer_parametres : les ids d'activites postes ne sont pas filtres "
        "par structure, les unites d'une autre structure sont listees"))
    def test_parametres_dune_autre_structure_non_listes(self, directeur_client, autre_grille):
        from core.models import Unite
        Unite.objects.filter(pk=autre_grille["unite"].pk).update(date_debut=datetime.date(2020, 1, 1), date_fin=datetime.date(2999, 1, 1))
        periode = {"periode": "%s - %s" % (JOUR.strftime("%d/%m/%Y"), JOUR.strftime("%d/%m/%Y"))}
        activites = [{"name": "choix_activites", "value": "activites"}, {"name": "liste_activites", "value": str(autre_grille["activite"].pk)}]
        r = directeur_client.post(reverse("ajax_etat_global_appliquer_parametres"), {"form_selection_periode": json.dumps(periode), "form_selection_activites": json.dumps(activites)}, **AJAX)
        assert list(r.context["dict_unites"].keys()) == []

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/utils/utils_impression_etat_global.py : les unites postees ne sont pas filtrees par structure, "
        "l'etat global d'une autre structure est calcule"))
    def test_pdf_dune_autre_structure_non_calcule(self, directeur_client, autre_grille, media):
        r = self._pdf(directeur_client, autre_grille)
        if r.status_code != 200:
            return
        assert "0 individus" in texte_pdf(media, r.json()["nom_fichier"])
