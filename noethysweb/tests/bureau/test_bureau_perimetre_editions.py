"""Editions, exports and AJAX actions of the menus Individus and Facturation: a director only gets the data
of his structures, whatever ids are posted, and only with the permission of the page.

Each request is first sent for the director's own family (it must work), then with the ids of a family
enrolled only in another structure.
"""

import datetime
import io
import json
import os

import pytest
from core.models import (
    CategorieInformation,
    Deduction,
    Destinataire,
    Facture,
    Famille,
    Individu,
    Information,
    LotFactures,
    ModeleImpression,
    Prestation,
    Rattachement,
    TypeDeduction,
)
from django.urls import reverse
from pypdf import PdfReader
from tests.bureau.conftest import AJAX
from tests.unit.factories import ActiviteFactory, InscriptionFactory, StructureFactory, create_famille_complete


@pytest.fixture(autouse=True)
def media(settings, tmp_path, monkeypatch):
    settings.MEDIA_ROOT = str(tmp_path)
    settings.STATIC_ROOT = os.path.join(settings.BASE_DIR, "core", "static")  # images of the PDFs, no collectstatic
    monkeypatch.setattr("time.sleep", lambda secondes: None)


def _dossier(famille, enfant, activite, nom):
    """A family whose every document mentions `nom`."""
    Famille.objects.filter(pk=famille.pk).update(nom=nom, mail="%s@test.org" % nom.lower())
    Individu.objects.filter(pk=enfant.pk).update(nom=nom, prenom="Lou", date_naiss=datetime.date(2015, 5, 4),
                                                 tel_mobile="06.00.00.00.00.")
    information = Information.objects.create(
        individu=enfant, intitule="Allergie %s" % nom,
        categorie=CategorieInformation.objects.get_or_create(nom="Allergies")[0])
    prestation = Prestation.objects.create(
        famille=famille, individu=enfant, activite=activite, date=datetime.date(2026, 3, 1), label="Séjour %s" % nom,
        categorie="consommation", montant_initial=100, montant=100)
    Deduction.objects.create(famille=famille, prestation=prestation, date=datetime.date(2026, 3, 1), montant=10,
                             label=TypeDeduction.objects.create(nom="Aide %s" % nom))
    facture = Facture.objects.create(
        famille=famille, numero=famille.pk, date_edition=datetime.date(2026, 3, 1), total=100, solde=100,
        solde_actuel=100, date_debut=datetime.date(2026, 3, 1), date_fin=datetime.date(2026, 3, 31),
        activites=str(activite.pk))
    return {"famille": Famille.objects.get(pk=famille.pk), "individu": enfant, "activite": activite,
            "rattachement": Rattachement.objects.get(famille=famille, individu=enfant), "information": information,
            "prestation": prestation, "facture": facture}


@pytest.fixture
def mien(famille_bureau, activite):
    famille, _t, enfant = famille_bureau
    return _dossier(famille, enfant, activite, "MAFAMILLE")


@pytest.fixture
def voisin(db, organisateur):
    _u, famille, ratt = create_famille_complete(username="voisin")
    enfant = ratt[1].individu
    activite = ActiviteFactory(structure=StructureFactory(nom="Structure voisine"))
    InscriptionFactory(famille=famille, individu=enfant, activite=activite, date_debut=datetime.date(2020, 1, 1))
    return _dossier(famille, enfant, activite, "VOISINE")


def _poster(client, name, data):
    return client.post(reverse(name), data, **AJAX)


def _texte(response, settings):
    """Text of the PDF announced by the response, "" when the request is refused."""
    if response.status_code != 200:
        return ""
    chemin = settings.MEDIA_ROOT + "/" + response.json()["nom_fichier"].replace(settings.MEDIA_URL, "", 1).lstrip("/")
    with open(chemin, "rb") as fichier:
        return "\n".join(page.extract_text() for page in PdfReader(io.BytesIO(fichier.read())).pages)


def _initial(formulaire, **valeurs):
    data = {nom: champ.initial for nom, champ in formulaire.fields.items() if champ.initial is not None}
    data.update(valeurs)
    return data


# ---------------------------------------------------------------------------
# PDF editions
# ---------------------------------------------------------------------------

PERIODE = "01/01/2026 - 31/12/2026"  # as typed in the date range picker


def _activites(dossier, **extra):
    return {"choix_activites": "activites", "liste_activites": [dossier["activite"].pk], **extra}


def _renseignements(client, dossier):
    formulaire = client.get(reverse("edition_renseignements")).context["form"]
    return {"form_options": json.dumps(_initial(formulaire), default=str),
            "rattachements": json.dumps([dossier["rattachement"].pk])}


EDITIONS = {
    "ajax_edition_prestations_generer_pdf": lambda client, dossier: _activites(dossier, periode=PERIODE),
    "ajax_edition_deductions_generer_pdf": lambda client, dossier: _activites(dossier, periode=PERIODE),
    "ajax_edition_contacts_generer_pdf": lambda client, dossier: _activites(dossier, orientation="portrait"),
    "ajax_liste_anniversaires_generer_pdf": lambda client, dossier: _activites(dossier, afficher_photos="0", theme="feuille"),
    "ajax_edition_renseignements_generer_pdf": _renseignements,
    "ajax_edition_renseignements_generer_pdf_pieces": _renseignements,
    "ajax_informations_generer_pdf_medical": lambda client, dossier: {
        "informations": json.dumps([dossier["information"].pk])},
}


@pytest.mark.django_db
class TestEditions:
    @pytest.mark.parametrize("name", EDITIONS)
    def test_ma_famille(self, directeur_client, settings, mien, name):
        assert "MAFAMILLE" in _texte(_poster(directeur_client, name, EDITIONS[name](directeur_client, mien)), settings)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the posted ids are trusted, so the PDF lists the "
        "families (contacts, medical information, amounts) of another structure."
    ))
    @pytest.mark.parametrize("name", EDITIONS)
    def test_famille_d_une_autre_structure_interdite(self, directeur_client, settings, voisin, name):
        response = _poster(directeur_client, name, EDITIONS[name](directeur_client, voisin))
        assert "VOISINE" not in _texte(response, settings)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: secure_ajax only checks the type of account: the document is generated without the permission "
        "of the page it belongs to."
    ))
    @pytest.mark.parametrize("name", EDITIONS)
    def test_permission_exigee(self, directeur, directeur_client, mien, name):
        data = EDITIONS[name](directeur_client, mien)
        directeur.groups.clear()
        assert _poster(directeur_client, name, data).status_code in (401, 403)


# ---------------------------------------------------------------------------
# Invoices
# ---------------------------------------------------------------------------

@pytest.fixture
def factures_imprimees(monkeypatch, tmp_path):
    """Ids of the invoices sent to the PDF generator."""
    from facturation.utils.utils_facturation import Facturation

    ids = []

    def impression(self, liste_factures=(), **kwargs):
        ids.extend(int(pk) for pk in liste_factures)
        return None

    monkeypatch.setattr(Facturation, "Impression", impression)
    return ids


def _imprimer_factures(client, name, dossier):
    modele = ModeleImpression.objects.create(categorie="facture", nom="Standard", options="{}")
    return _poster(client, name, {"factures_cochees": json.dumps([dossier["facture"].pk]),
                                  "form_modele_impression": json.dumps({"modele_impression": modele.pk})})


@pytest.mark.django_db
class TestFactures:
    @pytest.mark.parametrize("name", ["ajax_factures_impression_pdf", "ajax_factures_email_pdf"])
    def test_imprimer_ma_facture(self, directeur_client, factures_imprimees, mien, name):
        _imprimer_factures(directeur_client, name, mien)
        assert factures_imprimees == [mien["facture"].pk]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the posted invoice ids are trusted, so the invoices of "
        "another structure can be printed or prepared for emailing."
    ))
    @pytest.mark.parametrize("name", ["ajax_factures_impression_pdf", "ajax_factures_email_pdf"])
    def test_imprimer_la_facture_d_une_autre_structure_interdit(self, directeur_client, factures_imprimees, voisin,
                                                                name):
        _imprimer_factures(directeur_client, name, voisin)
        assert factures_imprimees == []

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: 'Modifier des factures par lot' (absent from the directors' groups) checks neither the permission "
        "nor the structure in its AJAX action."
    ))
    def test_modifier_par_lot_sans_permission_interdit(self, directeur_client, voisin):
        _poster(directeur_client, "ajax_factures_modifier", {
            "factures_cochees": json.dumps([voisin["facture"].pk]),
            "form_options": json.dumps({"modifier_date_edition": True, "date_edition": "2030-01-01"})})
        voisin["facture"].refresh_from_db()
        assert voisin["facture"].date_edition == datetime.date(2026, 3, 1)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: the invoice batches are managed by an AJAX action that checks no permission, although the "
        "directors' groups do not give access to 'Lots de factures'."
    ))
    @pytest.mark.parametrize("action", ["modifier", "supprimer"])
    def test_lot_de_factures_sans_permission_interdit(self, directeur_client, action):
        lot = LotFactures.objects.create(nom="Mars")
        _poster(directeur_client, "ajax_modifier_lot_factures", {
            "action": action, "id": lot.pk, "valeur": "Détourné", "donnees_extra": "{}"})
        assert list(LotFactures.objects.values_list("nom", flat=True)) == ["Mars"]

    def _relancer(self, client, dossier):
        _poster(client, "ajax_liste_soldes_emails", {
            "activites": json.dumps(str(dossier["activite"].pk)),
            "familles": json.dumps([{"nom": dossier["famille"].nom, "solde": -100}])})
        return Destinataire.objects.filter(famille=dossier["famille"]).exists()

    def test_relancer_ma_famille(self, directeur_client, mien):
        assert self._relancer(directeur_client, mien)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): 'Liste des soldes' prepares a reminder for any posted "
        "family name, and shows its email address."
    ))
    def test_relancer_la_famille_d_une_autre_structure_interdit(self, directeur_client, voisin):
        assert not self._relancer(directeur_client, voisin)


# ---------------------------------------------------------------------------
# Medical information and people lookup
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestIndividus:
    def _basculer_diffusion(self, client, dossier):
        avant = dossier["information"].diffusion_listing_enfants
        _poster(client, "ajax_modifier_diffusion_information", {
            "idinformation": dossier["information"].pk, "type_diffusion": "L"})
        dossier["information"].refresh_from_db()
        return dossier["information"].diffusion_listing_enfants != avant

    def test_diffusion_d_une_information_de_ma_structure(self, directeur_client, mien):
        assert self._basculer_diffusion(directeur_client, mien)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the posted idinformation is trusted, so the medical "
        "information of another structure's child can be shown on or hidden from the printed lists."
    ))
    def test_diffusion_d_une_information_d_une_autre_structure_interdite(self, directeur_client, voisin):
        assert not self._basculer_diffusion(directeur_client, voisin)

    RECHERCHES = ["ajax_get_individus", "ajax_get_familles", "ajax_importation_photos_get_individus"]

    @pytest.mark.parametrize("name", RECHERCHES)
    def test_rechercher_dans_ma_structure(self, directeur_client, mien, name):
        assert "MAFAMILLE" in directeur_client.get(reverse(name), {"term": "MAF"}, **AJAX).content.decode()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the search lists the children or families of every "
        "structure."
    ))
    @pytest.mark.parametrize("name", RECHERCHES)
    def test_rechercher_dans_une_autre_structure_interdit(self, directeur_client, voisin, name):
        assert "VOISINE" not in directeur_client.get(reverse(name), {"term": "VOI"}, **AJAX).content.decode()
