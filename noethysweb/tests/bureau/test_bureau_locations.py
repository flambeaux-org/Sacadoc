"""App locations : liste, suppression groupée, planning (AJAX), impression PDF et envoi par email des locations,
et paramétrage des produits loués (catégories, produits, tarifs avancés)."""

import datetime
import json
from decimal import Decimal

import pytest
from core.models import (
    CategorieProduit,
    DocumentJoint,
    Facture,
    Location,
    Mail,
    ModeleDocument,
    ModeleEmail,
    Prestation,
    Produit,
    TarifProduit,
)
from django.urls import reverse
from pypdf import PdfReader
from tests.bureau.collaborateurs_fixtures import AJAX, dans, lignes_liste
from tests.unit.factories import FamilleFactory

JOUR = datetime.timedelta(days=1)
# Droits commentés dans menu.py : aucun groupe ne les donne, seul un superutilisateur ouvre ces pages en production
pytestmark = pytest.mark.droits("planning_locations", "locations_impression", "locations_email")
COLONNES = ["check", "idlocation", "nom_produit", "date_debut", "date_fin", "famille"]


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    settings.MEDIA_ROOT = str(tmp_path)
    return tmp_path


@pytest.fixture
def produit(db):
    categorie = CategorieProduit.objects.create(nom="Matériel")
    return Produit.objects.create(categorie=categorie, nom="Minibus", couleur="#00ff00", montant=Decimal("50"))


@pytest.fixture
def famille(db):
    return FamilleFactory(nom="DUPONT", mail="dupont@famille.test")


def louer(famille, produit, debut, fin, **extra):
    return Location.objects.create(famille=famille, produit=produit, date_debut=debut, date_fin=fin, **extra)


def maintenant(**delta):
    return datetime.datetime.now() + datetime.timedelta(**delta)


def post_ajax(client, name, data):
    return client.post(reverse(name), data, **AJAX)


def facturer(location):
    facture = Facture.objects.create(numero=1, famille=location.famille, date_edition=dans(0), date_debut=dans(-5), date_fin=dans(5))
    Prestation.objects.create(famille=location.famille, location=location, date=dans(0), label="Location", montant=Decimal("50"),
                              categorie="location", facture=facture)
    return facture


# ---------------------------------------------------------------------------------------------------- Liste

@pytest.mark.django_db
class TestListeLocations:
    def test_page(self, directeur_client):
        response = directeur_client.get(reverse("locations_liste"))
        assert response.status_code == 200 and response.context["afficher_locations_actuelles"] is True

    def test_anonyme_redirige(self, client, db):
        assert client.get(reverse("locations_liste")).status_code == 302

    def test_par_defaut_seules_les_locations_en_cours(self, directeur_client, famille, produit):
        en_cours = louer(famille, produit, maintenant(days=-1), maintenant(days=1))
        sans_fin = louer(famille, produit, maintenant(days=-3), None)
        louer(famille, produit, maintenant(days=-10), maintenant(days=-5))
        louer(famille, produit, maintenant(days=5), maintenant(days=6))
        lignes = lignes_liste(directeur_client, reverse("locations_liste"), COLONNES)
        assert sorted(int(ligne["idlocation"]) for ligne in lignes) == sorted([en_cours.pk, sans_fin.pk])

    def test_toutes_les_locations_si_le_parametre_est_desactive(self, directeur_client, directeur, famille, produit):
        from core.utils import utils_parametres

        louer(famille, produit, maintenant(days=-10), maintenant(days=-5))
        louer(famille, produit, maintenant(days=5), maintenant(days=6))
        utils_parametres.Set(nom="afficher_locations_actuelles", categorie="liste_locations", utilisateur=directeur, valeur=False)
        lignes = lignes_liste(directeur_client, reverse("locations_liste"), COLONNES)
        assert len(lignes) == 2

    def test_contenu_des_colonnes(self, directeur_client, famille, produit):
        debut = datetime.datetime(2999, 3, 5, 9, 30)
        louer(famille, produit, debut, datetime.datetime(2999, 3, 6, 18, 0))
        # le filtre « en cours » masque 2999 : on désactive le paramètre
        from core.models import Utilisateur
        from core.utils import utils_parametres

        utils_parametres.Set(nom="afficher_locations_actuelles", categorie="liste_locations", utilisateur=Utilisateur.objects.get(username="directeur"), valeur=False)
        [ligne] = lignes_liste(directeur_client, reverse("locations_liste"), COLONNES)
        assert (ligne["nom_produit"], ligne["famille"], ligne["date_debut"], ligne["date_fin"]) == (
            "Minibus", "DUPONT", "05/03/2999 09:30", "06/03/2999 18:00")

    def test_suppression_groupee(self, directeur_client, famille, produit):
        a, b, c = (louer(famille, produit, maintenant(days=-1), maintenant(days=1)) for _ in range(3))
        url = reverse("locations_supprimer_plusieurs", args=["%d;%d" % (a.pk, b.pk)])
        assert directeur_client.get(url).status_code == 200
        response = directeur_client.post(url)
        assert response.status_code == 302 and response.url == reverse("locations_liste")
        assert list(Location.objects.all()) == [c]

    def test_suppression_groupee_supprime_les_prestations(self, directeur_client, famille, produit):
        location = louer(famille, produit, maintenant(days=-1), maintenant(days=1))
        Prestation.objects.create(famille=famille, location=location, date=dans(0), label="Location", montant=Decimal("50"), categorie="location")
        directeur_client.post(reverse("locations_supprimer_plusieurs", args=[str(location.pk)]))
        assert not Prestation.objects.exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: locations/views/liste_locations.py:Supprimer_plusieurs n'a pas la protection de la fiche famille "
                              "(fiche_famille/views/famille_locations.py:Check_protections) : une location facturée est supprimée "
                              "avec ses prestations, la facture n'est plus à jour.")
    def test_suppression_groupee_d_une_location_facturee_refusee(self, directeur_client, famille, produit):
        location = louer(famille, produit, maintenant(days=-1), maintenant(days=1))
        facturer(location)
        directeur_client.post(reverse("locations_supprimer_plusieurs", args=[str(location.pk)]))
        assert Location.objects.filter(pk=location.pk).exists()
        assert Prestation.objects.filter(location=location).exists()


# -------------------------------------------------------------------------------------------------- Planning

@pytest.mark.django_db
class TestPlanningLocations:
    def test_page(self, directeur_client):
        assert directeur_client.get(reverse("planning_locations")).status_code == 200

    def test_ajax_exige_ajax_et_authentification(self, directeur_client, client):
        assert directeur_client.post(reverse("ajax_planning_locations_get_produits")).status_code == 400
        client.logout()
        assert client.post(reverse("ajax_planning_locations_get_produits"), **AJAX).status_code == 403

    def test_produits_tries_par_categorie_puis_nom(self, directeur_client, produit):
        divers = CategorieProduit.objects.create(nom="Divers")
        Produit.objects.create(categorie=divers, nom="Barnum")
        Produit.objects.create(categorie=produit.categorie, nom="Camion")
        resultat = post_ajax(directeur_client, "ajax_planning_locations_get_produits", {}).json()["produits"]
        assert [(p["categorie"], p["title"]) for p in resultat] == [("Divers", "Barnum"), ("Matériel", "Camion"), ("Matériel", "Minibus")]
        assert resultat[-1] == {"id": str(produit.pk), "categorie": "Matériel", "title": "Minibus", "eventColor": "#00ff00"}

    def test_locations_de_la_periode(self, directeur_client, famille, produit):
        debut = datetime.datetime(2999, 3, 5, 9)
        location = louer(famille, produit, debut, datetime.datetime(2999, 3, 6, 18))
        louer(famille, produit, datetime.datetime(2999, 6, 1, 9), datetime.datetime(2999, 6, 2, 9))
        response = post_ajax(directeur_client, "ajax_planning_locations_get_locations", {"date_debut": "2999-03-01", "date_fin": "2999-03-31"})
        assert response.json()["locations"] == [{
            "id": str(location.pk), "title": "Minibus - DUPONT", "resourceId": str(produit.pk), "start": "2999-03-05 09:00:00",
            "end": "2999-03-06 18:00:00", "eventColor": "#00ff00", "allDay": False}]

    def test_periode_invalide(self, directeur_client):
        response = post_ajax(directeur_client, "ajax_planning_locations_get_locations", {"date_debut": "?", "date_fin": ""})
        assert response.status_code == 401

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: locations/views/planning_locations.py:Get_locations filtre date_fin__gte : une location sans date "
                              "de fin (autorisée par le formulaire : « laissez vide pour une location sans durée définie ») "
                              "n'apparaît jamais sur le planning.")
    def test_location_sans_date_de_fin_visible(self, directeur_client, famille, produit):
        louer(famille, produit, datetime.datetime(2999, 3, 5, 9), None)
        response = post_ajax(directeur_client, "ajax_planning_locations_get_locations", {"date_debut": "2999-03-01", "date_fin": "2999-03-31"})
        assert len(response.json()["locations"]) == 1

    def test_formulaire_prerempli(self, directeur_client, produit):
        data_event = json.dumps({"produit": produit.pk, "date_debut": "2999-03-05 09:00", "date_fin": "2999-03-05 12:00"})
        html = post_ajax(directeur_client, "ajax_planning_locations_get_form_detail_location", {"idlocation": "", "data_event": data_event}).json()["form_html"]
        assert "05/03/2999 09:00" in html

    def test_formulaire_location_existante(self, directeur_client, famille, produit):
        location = louer(famille, produit, datetime.datetime(2999, 3, 5, 9), datetime.datetime(2999, 3, 5, 12), observations="Clés au bureau")
        html = post_ajax(directeur_client, "ajax_planning_locations_get_form_detail_location", {"idlocation": location.pk}).json()["form_html"]
        assert "Clés au bureau" in html and "supprimer_location(%d)" % location.pk in html

    def _donnees(self, famille, produit, **extra):
        data = {"idlocation": "None", "famille": famille.pk, "produit": produit.pk, "quantite": 1, "observations": "RAS",
                "selection_periode": "UNIQUE", "date_debut": "05/03/2999 09:00", "date_fin": "05/03/2999 12:00",
                "prestation_set-TOTAL_FORMS": 0, "prestation_set-INITIAL_FORMS": 0, "prestation_set-MIN_NUM_FORMS": 0, "prestation_set-MAX_NUM_FORMS": 1000}
        data.update(extra)
        return data

    def test_creation_avec_prestation(self, directeur_client, famille, produit):
        data = self._donnees(famille, produit, **{
            "prestation_set-TOTAL_FORMS": 1, "prestation_set-0-label": "Location minibus", "prestation_set-0-montant": "50.00",
            "prestation_set-0-tva": "0", "prestation_set-0-date": "05/03/2999"})
        response = post_ajax(directeur_client, "ajax_planning_locations_valid_form_detail_location", data)
        assert response.json() == {"succes": True}, response.content
        location = Location.objects.get()
        assert (location.famille, location.produit, location.observations) == (famille, produit, "RAS")
        assert (location.date_debut, location.date_fin) == (datetime.datetime(2999, 3, 5, 9), datetime.datetime(2999, 3, 5, 12))
        prestation = Prestation.objects.get(location=location)
        assert (prestation.montant, prestation.categorie, prestation.famille, prestation.date) == (Decimal("50.00"), "location", famille, datetime.date(2999, 3, 5))

    def test_creation_recurrente(self, directeur_client, famille, produit):
        lundi = datetime.date(2999, 3, 1) + datetime.timedelta(days=(7 - datetime.date(2999, 3, 1).weekday()) % 7)
        data = self._donnees(famille, produit, selection_periode="RECURRENCE", recurrence_date_debut=lundi.strftime("%d/%m/%Y"),
                             recurrence_date_fin=(lundi + 14 * JOUR).strftime("%d/%m/%Y"), recurrence_heure_debut="08:00",
                             recurrence_heure_fin="10:00", recurrence_jours_scolaires=[0], recurrence_jours_vacances=[0],
                             recurrence_frequence_type="1")
        assert post_ajax(directeur_client, "ajax_planning_locations_valid_form_detail_location", data).json() == {"succes": True}
        locations = Location.objects.all()
        assert sorted(loc.date_debut.date() for loc in locations) == [lundi, lundi + 7 * JOUR, lundi + 14 * JOUR]
        assert len({loc.serie for loc in locations}) == 1 and locations[0].serie

    def test_modification(self, directeur_client, famille, produit):
        location = louer(famille, produit, datetime.datetime(2999, 3, 5, 9), datetime.datetime(2999, 3, 5, 12))
        data = self._donnees(famille, produit, idlocation=location.pk, observations="Modifié", date_fin="06/03/2999 12:00")
        assert post_ajax(directeur_client, "ajax_planning_locations_valid_form_detail_location", data).json() == {"succes": True}
        location.refresh_from_db()
        assert (location.observations, location.date_fin) == ("Modifié", datetime.datetime(2999, 3, 6, 12))

    @pytest.mark.xfail(strict=True, raises=TypeError,
                       reason="BUG: locations/views/planning_locations.py:Valid_form_detail_location fait ', '.join() sur des messages "
                              "d'erreur lazy : TypeError (HTTP 500) au lieu de la réponse JSON 401 quand le formulaire est invalide.")
    def test_creation_invalide(self, directeur_client, famille, produit):
        response = post_ajax(directeur_client, "ajax_planning_locations_valid_form_detail_location", {**self._donnees(famille, produit), "produit": ""})
        assert response.status_code == 401 and response.json()["erreur"]
        assert not Location.objects.exists()

    def test_deplacer_une_location(self, directeur_client, famille, produit):
        autre = Produit.objects.create(categorie=produit.categorie, nom="Remorque")
        location = louer(famille, produit, datetime.datetime(2999, 3, 5, 9), datetime.datetime(2999, 3, 5, 12))
        data_event = {"idlocation": location.pk, "produit": autre.pk, "date_debut": "2999-03-07 08:00", "date_fin": "2999-03-07 10:00"}
        assert post_ajax(directeur_client, "ajax_planning_locations_modifier_location", {"data_event": json.dumps(data_event)}).json() == {"succes": True}
        location.refresh_from_db()
        assert (location.produit, location.date_debut, location.date_fin) == (autre, datetime.datetime(2999, 3, 7, 8), datetime.datetime(2999, 3, 7, 10))

    def test_deplacer_avec_dates_invalides(self, directeur_client, famille, produit):
        location = louer(famille, produit, datetime.datetime(2999, 3, 5, 9), datetime.datetime(2999, 3, 5, 12))
        data_event = {"idlocation": location.pk, "date_debut": "n'importe quoi", "date_fin": ""}
        assert post_ajax(directeur_client, "ajax_planning_locations_modifier_location", {"data_event": json.dumps(data_event)}).status_code == 401
        location.refresh_from_db()
        assert location.date_debut == datetime.datetime(2999, 3, 5, 9)

    def test_supprimer_une_location(self, directeur_client, famille, produit):
        location = louer(famille, produit, datetime.datetime(2999, 3, 5, 9), datetime.datetime(2999, 3, 5, 12))
        assert post_ajax(directeur_client, "ajax_planning_locations_supprimer_location", {"idlocation": location.pk}).json() == {"succes": True}
        assert not Location.objects.exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: locations/views/planning_locations.py:Supprimer_location supprime sans les protections de la fiche "
                              "famille : une location facturée disparaît avec ses prestations facturées.")
    def test_supprimer_une_location_facturee_refuse(self, directeur_client, famille, produit):
        location = louer(famille, produit, datetime.datetime(2999, 3, 5, 9), datetime.datetime(2999, 3, 5, 12))
        facturer(location)
        post_ajax(directeur_client, "ajax_planning_locations_supprimer_location", {"idlocation": location.pk})
        assert Location.objects.filter(pk=location.pk).exists()


# ------------------------------------------------------------------------------ Impression et email

@pytest.fixture
def modele_location(db, organisateur):
    return ModeleDocument.objects.create(nom="Contrat de location", categorie="location", largeur=210, hauteur=297, defaut=True, objets="[]")


@pytest.fixture
def deux_locations(famille, produit):
    sans_mail = FamilleFactory(nom="ARNAUD", mail=None)
    return [louer(famille, produit, maintenant(days=-1), maintenant(days=1)),
            louer(sans_mail, produit, maintenant(days=-1), maintenant(days=2))]


def poster_modele(client, name, locations, modele):
    return post_ajax(client, name, {"locations_cochees": json.dumps([loc.pk for loc in locations]), "form_modele": json.dumps({"modele": modele.pk})})


@pytest.mark.django_db
class TestImpressionLocations:
    @pytest.mark.parametrize("name", ["locations_impression", "locations_email"])
    def test_pages(self, directeur_client, name):
        assert directeur_client.get(reverse(name)).status_code == 200

    def test_liste_d_impression(self, directeur_client, deux_locations):
        lignes = lignes_liste(directeur_client, reverse("locations_impression"), COLONNES)
        assert sorted(ligne["famille"] for ligne in lignes) == ["ARNAUD", "DUPONT"]

    def test_pdf_une_page_par_location(self, directeur_client, deux_locations, modele_location, media):
        response = poster_modele(directeur_client, "ajax_locations_impression_pdf", deux_locations, modele_location)
        assert response.status_code == 200, response.content
        assert len(PdfReader(str(media) + response.json()["nom_fichier"]).pages) == 2

    def test_pdf_sans_location_cochee(self, directeur_client, modele_location):
        response = poster_modele(directeur_client, "ajax_locations_impression_pdf", [], modele_location)
        assert response.status_code == 401 and "cocher" in response.json()["erreur"]

    def test_pdf_sans_modele(self, directeur_client, deux_locations):
        response = post_ajax(directeur_client, "ajax_locations_impression_pdf", {
            "locations_cochees": json.dumps([deux_locations[0].pk]), "form_modele": json.dumps({"modele": ""})})
        assert response.status_code == 401 and "modèle" in response.json()["erreur"]

    def test_champs_de_fusion(self, deux_locations, modele_location, produit):
        from locations.utils import utils_locations

        _donnees, champs = utils_locations.Locations().GetDonneesImpression([deux_locations[0].pk])
        valeurs = champs[deux_locations[0].pk]
        assert valeurs["{NOM_PRODUIT}"] == "Minibus" and valeurs["{NOM_CATEGORIE}"] == "Matériel"
        assert (valeurs["{FAMILLE_NOM}"], valeurs["{IDLOCATION}"], valeurs["{IDPRODUIT}"]) == ("DUPONT", str(deux_locations[0].pk), str(produit.pk))
        assert valeurs["{DATE_DEBUT}"] == deux_locations[0].date_debut.strftime("%d/%m/%Y")
        assert valeurs["{HEURE_DEBUT}"] == deux_locations[0].date_debut.strftime("%Hh%M")

    def test_champs_de_fusion_location_sans_fin(self, famille, produit):
        from locations.utils import utils_locations

        location = louer(famille, produit, maintenant(days=-1), None)
        _donnees, champs = utils_locations.Locations().GetDonneesImpression([location.pk])
        assert (champs[location.pk]["{DATE_FIN}"], champs[location.pk]["{HEURE_FIN}"]) == ("", "")

    def test_envoi_par_email(self, directeur_client, directeur, deux_locations, modele_location):
        ModeleEmail.objects.create(categorie="location", nom="Location", objet="Votre location", html="<p>Bonjour</p>", defaut=True)
        response = poster_modele(directeur_client, "ajax_locations_email_pdf", deux_locations, modele_location)
        assert response.status_code == 200, response.content
        mail = Mail.objects.get()
        assert response.json()["url"] == reverse("editeur_emails", kwargs={"pk": mail.pk})
        assert (mail.categorie, mail.objet, mail.utilisateur, mail.verrouillage_destinataires) == ("location", "Votre location", directeur, True)
        [destinataire] = mail.destinataires.all()
        assert (destinataire.adresse, destinataire.famille) == ("dupont@famille.test", deux_locations[0].famille)
        assert json.loads(destinataire.valeurs)["{NOM_PRODUIT}"] == "Minibus"
        [document] = destinataire.documents.all()
        assert DocumentJoint.objects.count() == 1 and document.nom == "Location"
        # la famille sans adresse est signalée sur la page suivante
        messages = [str(m) for m in directeur_client.get(reverse("locations_email")).context["messages"]]
        assert "Adresses mail manquantes : ARNAUD" in messages

    def test_envoi_par_email_sans_location_cochee(self, directeur_client, modele_location):
        response = poster_modele(directeur_client, "ajax_locations_email_pdf", [], modele_location)
        assert response.status_code == 401 and not Mail.objects.exists()


# --------------------------------------------------------------------------------------------- Produits

@pytest.mark.django_db
class TestProduits:
    def test_categorie_crud(self, directeur_client):
        response = directeur_client.post(reverse("categories_produits_ajouter"), {"nom": "Véhicules", "observations": ""})
        assert response.status_code == 302, response.context["form"].errors if response.context else ""
        categorie = CategorieProduit.objects.get()
        directeur_client.post(reverse("categories_produits_modifier", args=[categorie.pk]), {"nom": "Véhicules légers"})
        categorie.refresh_from_db()
        assert categorie.nom == "Véhicules légers"
        assert directeur_client.post(reverse("categories_produits_supprimer", args=[categorie.pk])).status_code == 302
        assert not CategorieProduit.objects.exists()

    def test_categorie_liste_compte_les_produits(self, directeur_client, produit):
        lignes = lignes_liste(directeur_client, reverse("categories_produits_liste"), ["idcategorie", "nom", "image", "nbre_produits"])
        assert [(ligne["nom"], ligne["nbre_produits"]) for ligne in lignes] == [("Matériel", "1")]

    def test_categorie_avec_produit_non_supprimable(self, directeur_client, produit):
        response = directeur_client.post(reverse("categories_produits_supprimer", args=[produit.categorie_id]))
        assert response.status_code == 303 and CategorieProduit.objects.filter(pk=produit.categorie_id).exists()

    def test_ajout_produit_gratuit(self, directeur_client, produit):
        response = directeur_client.post(reverse("produits_ajouter"), {
            "nom": "Barnum", "categorie": produit.categorie_id, "couleur": "#112233", "quantite": 3, "type_tarification": "GRATUIT", "montant": "12"})
        assert response.status_code == 302, response.context["form"].errors if response.context else ""
        barnum = Produit.objects.get(nom="Barnum")
        assert (barnum.quantite, barnum.couleur, barnum.montant) == (3, "#112233", None)

    def test_ajout_produit_tarif_simple(self, directeur_client, produit):
        directeur_client.post(reverse("produits_ajouter"), {
            "nom": "Barnum", "categorie": produit.categorie_id, "couleur": "#112233", "quantite": 1, "type_tarification": "SIMPLE", "montant": "12.50"})
        assert Produit.objects.get(nom="Barnum").montant == Decimal("12.50")

    def test_tarif_simple_sans_montant_refuse(self, directeur_client, produit):
        response = directeur_client.post(reverse("produits_ajouter"), {
            "nom": "Barnum", "categorie": produit.categorie_id, "couleur": "#112233", "quantite": 1, "type_tarification": "SIMPLE"})
        assert response.status_code == 200 and "montant" in response.context["form"].errors
        assert not Produit.objects.filter(nom="Barnum").exists()

    def test_produit_sans_nom_refuse(self, directeur_client, produit):
        response = directeur_client.post(reverse("produits_ajouter"), {"nom": "", "categorie": produit.categorie_id, "couleur": "#112233", "quantite": 1})
        assert response.status_code == 200 and "nom" in response.context["form"].errors

    def test_modification_produit_avec_tarif_simple(self, directeur_client, produit):
        response = directeur_client.post(reverse("produits_modifier", args=[produit.pk]), {
            "nom": "Minibus 9 places", "categorie": produit.categorie_id, "couleur": "#00ff00", "quantite": 2, "type_tarification": "SIMPLE", "montant": "60"})
        assert response.status_code == 302
        produit.refresh_from_db()
        assert (produit.nom, produit.quantite, produit.montant) == ("Minibus 9 places", 2, Decimal("60"))

    def test_page_modification_produit_gratuit(self, directeur_client, produit):
        Produit.objects.filter(pk=produit.pk).update(montant=None)
        assert directeur_client.get(reverse("produits_modifier", args=[produit.pk])).status_code == 200

    def test_liste_produits_et_tarification(self, directeur_client, produit):
        gratuit = Produit.objects.create(categorie=produit.categorie, nom="Barnum")
        avance = Produit.objects.create(categorie=produit.categorie, nom="Camion")
        TarifProduit.objects.create(produit=avance, date_debut=dans(0), methode="produit_montant_unique", montant=Decimal("5"))
        lignes = lignes_liste(directeur_client, reverse("produits_liste"), ["idproduit", "nom", "categorie", "image", "tarification"], ordre=1)
        tarification = {ligne["nom"]: ligne["tarification"] for ligne in lignes}
        assert tarification["Minibus"].startswith("50.00")
        assert tarification["Barnum"].startswith("Gratuit")
        assert tarification["Camion"].startswith("1 tarif avancé")
        assert gratuit.pk

    def test_suppression_produit_loue_refusee(self, directeur_client, famille, produit):
        louer(famille, produit, maintenant(days=-1), maintenant(days=1))
        response = directeur_client.post(reverse("produits_supprimer", args=[produit.pk]))
        assert response.status_code == 303 and Produit.objects.filter(pk=produit.pk).exists()

    def test_suppression_produit_libre(self, directeur_client, produit):
        assert directeur_client.post(reverse("produits_supprimer", args=[produit.pk])).status_code == 302
        assert not Produit.objects.exists()

    def test_tarifs_avances_crud(self, directeur_client, produit):
        form = directeur_client.get(reverse("produits_tarifs_ajouter", args=[produit.pk])).context["form"]
        assert form is not None
        data = {"produit": produit.pk, "date_debut": dans(0).strftime("%d/%m/%Y"), "methode": "produit_montant_unique", "montant": "8", "description": "Journée"}
        response = directeur_client.post(reverse("produits_tarifs_ajouter", args=[produit.pk]), data)
        assert response.status_code == 302, response.context["form"].errors if response.context else ""
        tarif = TarifProduit.objects.get(produit=produit)
        assert (tarif.montant, tarif.description) == (Decimal("8"), "Journée")
        lignes = lignes_liste(directeur_client, reverse("produits_tarifs_liste", args=[produit.pk]), ["idtarif", "description", "methode"])
        assert [(ligne["description"], ligne["methode"]) for ligne in lignes] == [("Journée", "Montant unique")]
        directeur_client.post(reverse("produits_tarifs_modifier", args=[produit.pk, tarif.pk]), {**data, "description": "Demi-journée"})
        tarif.refresh_from_db()
        assert tarif.description == "Demi-journée"
        assert directeur_client.post(reverse("produits_tarifs_supprimer", args=[produit.pk, tarif.pk])).status_code == 302
        assert not TarifProduit.objects.exists()
