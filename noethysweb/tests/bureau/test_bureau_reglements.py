"""Menu Règlements of the bureau: lists, dépôts, analyses and ventilation tools.

Business rules under test:
- a director only sees the règlements / dépôts / paiements of his own structures
  (règlements are scoped through the activities their ventilations point to, or through the
  families inscribed on his activities);
- a dépôt gathers undeposited règlements; its total follows the règlements added / removed;
- a règlement already in a dépôt cannot be deleted from the règlements list;
- the analyses (synthèse des modes, détail des ventilations, lot de factures...) compute the
  right amounts; the automatic ventilation settles the oldest prestations with the available credit.
"""

import datetime
import json
from decimal import Decimal

import pytest
from core.models import (
    CompteBancaire,
    Depot,
    Emetteur,
    Facture,
    LotFactures,
    ModeleImpression,
    ModeReglement,
    Paiement,
    Payeur,
    Prestation,
    Recu,
    Reglement,
    Ventilation,
)
from django.urls import reverse
from reglements.utils import utils_ventilation
from tests.bureau.conftest import AJAX, build_form_data
from tests.unit.factories import ActiviteFactory, InscriptionFactory, StructureFactory, create_famille_complete

# Droits absents des groupes de directeurs : ces pages ne s'ouvrent en production que pour un superutilisateur
pytestmark = pytest.mark.droits(
    "depots_reglements_liste", "detail_prestations_depot", "detail_ventilations_depots", "detail_ventilations_reglements",
    "liste_detaillee_reglements", "liste_recus", "liste_reglements_disponibles", "reglements_lot_factures",
    "solder_impayes", "synthese_impayes", "synthese_modes_reglements",
)

JOUR = datetime.date(2026, 3, 2)


def _liste(client, name, **kwargs):
    """Rows of a datatable list, as the AJAX call of the page returns them."""
    response = client.get(reverse(name, kwargs=kwargs), {"draw": 1, "start": 0, "length": 100}, **AJAX)
    assert response.status_code == 200
    return response.json()["data"]


def _ids(rows, col="DT_RowId"):
    return {int(row[col]) for row in rows}


@pytest.fixture
def compta(db):
    """The reference rows every règlement needs (mode, compte, modèle d'impression)."""
    return {
        "mode": ModeReglement.objects.create(label="Chèque"),
        "especes": ModeReglement.objects.create(label="Espèces"),
        "compte": CompteBancaire.objects.create(nom="Compte courant"),
        "modelimp": ModeleImpression.objects.create(categorie="reglement", nom="Reçu"),
    }


def _reglement(compta, famille, montant, mode="mode", **kwargs):
    kwargs.setdefault("date", JOUR)
    payeur = kwargs.pop("payeur", None) or Payeur.objects.get_or_create(famille=famille, nom=famille.nom)[0]
    return Reglement.objects.create(famille=famille, montant=montant, mode=compta[mode], payeur=payeur,
                                    compte=compta["compte"], modelimp=compta["modelimp"], **kwargs)


def _prestation(famille, activite, montant, label="Journée", date=datetime.date(2026, 3, 1), **kwargs):
    kwargs.setdefault("categorie", "consommation")
    return Prestation.objects.create(famille=famille, activite=activite, date=date, label=label,
                                     montant_initial=montant, montant=montant, **kwargs)


def _ventiler(reglement, prestation, montant):
    return Ventilation.objects.create(famille=reglement.famille, reglement=reglement, prestation=prestation, montant=montant)


@pytest.fixture
def reglement(compta, famille_bureau, activite):
    """A 40 € règlement of the director's family, ventilated on a 40 € prestation of his activity."""
    famille, _t, enfant = famille_bureau
    prestation = _prestation(famille, activite, Decimal("40"), individu=enfant)
    regl = _reglement(compta, famille, Decimal("40"))
    _ventiler(regl, prestation, Decimal("40"))
    return regl


@pytest.fixture
def autre_structure(db):
    """(famille, activité) of a structure the director does not belong to."""
    structure = StructureFactory(nom="Structure voisine")
    activite = ActiviteFactory(structure=structure, nom="Activité voisine")
    _user, famille, ratt = create_famille_complete(username="famille_voisine")
    InscriptionFactory(famille=famille, individu=ratt[1].individu, activite=activite)
    return famille, activite


@pytest.fixture
def reglement_voisin(compta, autre_structure):
    famille, activite = autre_structure
    prestation = _prestation(famille, activite, Decimal("55"))
    regl = _reglement(compta, famille, Decimal("55"))
    _ventiler(regl, prestation, Decimal("55"))
    return regl


def _depot(compta, activite, nom="Dépôt de mars", **kwargs):
    return Depot.objects.create(nom=nom, date=JOUR, compte=compta["compte"], activite=activite, **kwargs)


# ---------------------------------------------------------------------------
# Listes des règlements
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestListes:
    def test_liste_reglements_de_mes_activites(self, directeur_client, reglement, reglement_voisin):
        rows = _liste(directeur_client, "liste_reglements")
        assert _ids(rows) == {reglement.pk}
        assert rows[0]["8"] == "40.00"

    def test_liste_reglements_sans_ventilation_absent(self, directeur_client, compta, famille_bureau):
        """The list is built from the ventilations: a règlement not ventilated yet is not listed
        (it stays reachable from the fiche famille)."""
        famille, _t, _e = famille_bureau
        _reglement(compta, famille, Decimal("10"))
        assert _liste(directeur_client, "liste_reglements") == []

    def test_liste_reglements_ventile_sur_plusieurs_prestations_une_seule_ligne(self, directeur_client, compta, reglement, activite):
        autre = _prestation(reglement.famille, activite, Decimal("5"), label="Goûter")
        regl = _reglement(compta, reglement.famille, Decimal("5"))
        _ventiler(regl, autre, Decimal("2"))
        _ventiler(regl, _prestation(reglement.famille, activite, Decimal("3"), label="Sortie"), Decimal("3"))
        rows = _liste(directeur_client, "liste_reglements")
        assert sorted(_ids(rows)) == sorted({reglement.pk, regl.pk})
        assert len(rows) == 2

    def test_reglements_non_deposes_de_ma_structure(self, directeur_client, compta, reglement, reglement_voisin, activite):
        deja_depose = _reglement(compta, reglement.famille, Decimal("12"), depot=_depot(compta, activite))
        ids = _ids(_liste(directeur_client, "liste_reglements_disponibles"))
        assert reglement.pk in ids
        assert deja_depose.pk not in ids
        assert reglement_voisin.pk not in ids

    def test_paiements_en_ligne_de_mes_familles(self, directeur_client, famille_bureau, autre_structure):
        mienne, _t, _e = famille_bureau
        voisine, _a = autre_structure
        mon_paiement = Paiement.objects.create(famille=mienne, montant=Decimal("30"), horodatage=datetime.datetime(2026, 3, 2, 10, 0),
                                               systeme_paiement="payzen", idtransaction="TX-MINE", resultat="ok")
        Paiement.objects.create(famille=voisine, montant=Decimal("99"), horodatage=datetime.datetime(2026, 3, 2, 10, 0),
                                systeme_paiement="payzen", idtransaction="TX-OTHER", resultat="ok")
        rows = _liste(directeur_client, "liste_paiements")
        assert _ids(rows) == {mon_paiement.pk}
        assert "TX-MINE" in json.dumps(rows)

    def test_ajouter_un_reglement_propose_les_familles_de_ma_structure(self, directeur_client, famille_bureau, activite, autre_structure):
        famille, _t, enfant = famille_bureau
        _prestation(famille, activite, Decimal("10"), individu=enfant)
        voisine, activite_voisine = autre_structure
        _prestation(voisine, activite_voisine, Decimal("10"))
        rows = _liste(directeur_client, "ajouter_reglement_familles")
        assert _ids(rows) == {famille.pk}
        assert reverse("famille_reglements_ajouter", args=[famille.pk]) in json.dumps(rows)

    def test_liste_recus(self, directeur_client, famille_bureau):
        famille, _t, _e = famille_bureau
        recu = Recu.objects.create(numero=7, famille=famille, date_edition=JOUR)
        rows = _liste(directeur_client, "liste_recus")
        assert _ids(rows) == {recu.pk}
        assert rows[0]["2"] == "02/03/2026"

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: reglements/views/liste_recus.py:get_queryset ne filtre pas par structure, "
                              "les reçus des familles d'une autre structure sont visibles")
    def test_liste_recus_autre_structure_masques(self, directeur_client, autre_structure):
        voisine, _a = autre_structure
        recu = Recu.objects.create(numero=8, famille=voisine, date_edition=JOUR)
        assert recu.pk not in _ids(_liste(directeur_client, "liste_recus"))


@pytest.mark.django_db
class TestSuppressionReglements:
    def test_supprimer_plusieurs_reglements(self, directeur_client, compta, reglement):
        libre = _reglement(compta, reglement.famille, Decimal("3"))
        url = reverse("reglements_supprimer_plusieurs", args=["%d;%d" % (reglement.pk, libre.pk)])
        assert directeur_client.get(url).status_code == 200
        response = directeur_client.post(url)
        assert response.status_code == 302
        assert not Reglement.objects.filter(pk__in=[reglement.pk, libre.pk]).exists()
        assert not Ventilation.objects.filter(reglement_id=reglement.pk).exists()

    def test_reglement_dans_un_depot_non_supprimable(self, directeur_client, compta, reglement, activite):
        reglement.depot = _depot(compta, activite)
        reglement.save()
        response = directeur_client.post(reverse("reglements_supprimer_plusieurs", args=[reglement.pk]))
        assert response.status_code == 303
        assert Reglement.objects.filter(pk=reglement.pk).exists()
        assert any("déjà inclus dans un dépôt" in str(m) for m in response.wsgi_request._messages)


# ---------------------------------------------------------------------------
# Dépôts de règlements
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestDepots:
    def _post_depot(self, client, compta, act, url=None, **overrides):
        url = url or reverse("depots_reglements_ajouter")
        data = {"nom": "Dépôt d'avril", "date": "2026-04-01", "compte": compta["compte"].pk, "activite": act.pk,
                "code_compta": "512", "observations": "RAS"}
        data.update(overrides)
        return client.post(url, data)

    def test_formulaire_propose_mes_activites(self, directeur_client, activite, autre_structure):
        form = directeur_client.get(reverse("depots_reglements_ajouter")).context["form"]
        assert list(form.fields["activite"].queryset) == [activite]
        assert form.fields["date"].initial == datetime.date.today()

    def test_creer_un_depot(self, directeur_client, compta, activite):
        response = self._post_depot(directeur_client, compta, activite)
        depot = Depot.objects.get(nom="Dépôt d'avril")
        assert response.status_code == 302
        assert response.url == reverse("depots_reglements_consulter", args=[depot.pk])
        assert (depot.date, depot.activite, depot.compte, depot.code_compta) == (datetime.date(2026, 4, 1), activite, compta["compte"], "512")
        assert not depot.verrouillage

    def test_activite_d_une_autre_structure_refusee(self, directeur_client, compta, autre_structure):
        _f, activite_voisine = autre_structure
        response = self._post_depot(directeur_client, compta, activite_voisine)
        assert response.status_code == 200
        assert "activite" in response.context["form"].errors
        assert not Depot.objects.exists()

    @pytest.mark.parametrize("champ", ["nom", "date", "activite", "compte"])
    def test_champs_obligatoires(self, directeur_client, compta, activite, champ):
        response = self._post_depot(directeur_client, compta, activite, **{champ: ""})
        assert response.status_code == 200
        assert champ in response.context["form"].errors
        assert not Depot.objects.exists()

    def test_modifier_un_depot(self, directeur_client, compta, activite):
        depot = _depot(compta, activite)
        response = self._post_depot(directeur_client, compta, activite, url=reverse("depots_reglements_modifier", args=[depot.pk]),
                                    nom="Renommé", verrouillage="on")
        assert response.status_code == 302
        depot.refresh_from_db()
        assert depot.nom == "Renommé"
        assert depot.verrouillage

    def test_liste_des_depots_de_ma_structure(self, directeur_client, compta, activite, autre_structure):
        _f, activite_voisine = autre_structure
        mien = _depot(compta, activite)
        _depot(compta, activite_voisine, nom="Dépôt voisin")
        rows = _liste(directeur_client, "depots_reglements_liste", )
        assert _ids(rows) == {mien.pk}
        assert "Non verrouillé" in rows[0]["1"]

    def test_liste_des_depots_totaux(self, directeur_client, compta, reglement, activite):
        depot = _depot(compta, activite, verrouillage=True)
        Reglement.objects.filter(pk=reglement.pk).update(depot=depot)
        _reglement(compta, reglement.famille, Decimal("10.50"), depot=depot)
        row = _liste(directeur_client, "depots_reglements_liste")[0]
        assert "Verrouillé" in row["1"] and "Non verrouillé" not in row["1"]
        assert row["4"] == "2"
        assert "50.50" in row["5"]

    def test_supprimer_un_depot_vide(self, directeur_client, compta, activite):
        depot = _depot(compta, activite)
        response = directeur_client.post(reverse("depots_reglements_supprimer", args=[depot.pk]))
        assert response.status_code == 302
        assert not Depot.objects.filter(pk=depot.pk).exists()

    def test_depot_avec_reglements_non_supprimable(self, directeur_client, compta, reglement, activite):
        depot = _depot(compta, activite)
        Reglement.objects.filter(pk=reglement.pk).update(depot=depot)
        page = directeur_client.get(reverse("depots_reglements_supprimer", args=[depot.pk]))
        assert page.context["erreurs_protection"]
        response = directeur_client.post(reverse("depots_reglements_supprimer", args=[depot.pk]))
        assert response.status_code == 303
        assert Depot.objects.filter(pk=depot.pk).exists()
        reglement.refresh_from_db()
        assert reglement.depot_id == depot.pk

    def test_consulter_un_depot(self, directeur_client, compta, reglement, activite):
        depot = _depot(compta, activite)
        Reglement.objects.filter(pk=reglement.pk).update(depot=depot)
        _reglement(compta, reglement.famille, Decimal("10"), mode="especes", depot=depot)
        response = directeur_client.get(reverse("depots_reglements_consulter", args=[depot.pk]))
        assert response.status_code == 200
        assert response.context["depot"] == depot
        stats = response.context["stats"]
        assert "2 règlements" in stats and "50,00" in stats.replace(".", ",")
        assert "1 Chèque" in stats and "1 Espèces" in stats
        rows = _liste(directeur_client, "depots_reglements_consulter", pk=depot.pk)
        assert len(rows) == 2

    def test_consulter_un_depot_vide(self, directeur_client, compta, activite):
        depot = _depot(compta, activite)
        stats = directeur_client.get(reverse("depots_reglements_consulter", args=[depot.pk])).context["stats"]
        assert "Aucun règlement inclus" in stats

    def test_ajouter_des_reglements_au_depot(self, directeur_client, compta, reglement, activite):
        depot = _depot(compta, activite)
        autre = _reglement(compta, reglement.famille, Decimal("10.50"))
        url = reverse("depots_reglements_ajouter_reglement", args=[depot.pk])
        assert _ids(_liste(directeur_client, "depots_reglements_ajouter_reglement", iddepot=depot.pk)) == {reglement.pk, autre.pk}
        response = directeur_client.post(url, {"selections": json.dumps([reglement.pk, autre.pk])})
        assert response.status_code == 302
        assert response.url == reverse("depots_reglements_consulter", args=[depot.pk])
        depot.refresh_from_db()
        assert depot.montant == Decimal("50.50")
        assert set(Reglement.objects.filter(depot=depot)) == {reglement, autre}
        # Already deposited: no longer offered
        assert _liste(directeur_client, "depots_reglements_ajouter_reglement", iddepot=depot.pk) == []

    def test_retirer_un_reglement_du_depot(self, directeur_client, compta, reglement, activite):
        depot = _depot(compta, activite)
        autre = _reglement(compta, reglement.famille, Decimal("10"))
        directeur_client.post(reverse("depots_reglements_ajouter_reglement", args=[depot.pk]),
                              {"selections": json.dumps([reglement.pk, autre.pk])})
        response = directeur_client.post(reverse("depots_reglements_supprimer_reglement", args=[depot.pk, autre.pk]))
        assert response.status_code == 302
        autre.refresh_from_db()
        depot.refresh_from_db()
        assert autre.depot is None
        assert depot.montant == Decimal("40")
        assert Reglement.objects.filter(pk=autre.pk).exists()  # only unlinked, not deleted

    def test_retirer_plusieurs_reglements_du_depot(self, directeur_client, compta, reglement, activite):
        depot = _depot(compta, activite)
        autre = _reglement(compta, reglement.famille, Decimal("10"))
        directeur_client.post(reverse("depots_reglements_ajouter_reglement", args=[depot.pk]),
                              {"selections": json.dumps([reglement.pk, autre.pk])})
        url = reverse("depots_reglements_supprimer_plusieurs_reglements", args=[depot.pk, "%d;%d" % (reglement.pk, autre.pk)])
        assert directeur_client.get(url).status_code == 200
        assert directeur_client.post(url).status_code == 302
        depot.refresh_from_db()
        assert not Reglement.objects.filter(depot=depot).exists()
        assert not depot.montant  # emptied

    def test_impression_pdf_du_depot(self, directeur_client, compta, reglement, activite, settings, tmp_path):
        settings.MEDIA_ROOT = str(tmp_path)
        depot = _depot(compta, activite, nom="Dépôt imprimé")
        Reglement.objects.filter(pk=reglement.pk).update(depot=depot)
        response = directeur_client.post(reverse("ajax_depots_reglements_impression_pdf"),
                                         {"iddepot": depot.pk, "tri_colonne": "famille", "tri_sens": "desc"}, **AJAX)
        assert response.status_code == 200
        fichier = tmp_path / response.json()["nom_fichier"].lstrip("/")
        assert fichier.read_bytes().startswith(b"%PDF")

    def test_impression_pdf_reservee_aux_requetes_ajax(self, directeur_client, compta, activite):
        depot = _depot(compta, activite)
        response = directeur_client.post(reverse("ajax_depots_reglements_impression_pdf"),
                                         {"iddepot": depot.pk, "tri_colonne": "date", "tri_sens": "asc"})
        assert response.status_code == 400


@pytest.mark.django_db
class TestDepotsAutreStructure:
    """The dépôts of another structure must be neither readable nor alterable."""

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: reglements/views/depots_reglements.py:Consulter ne vérifie pas la structure du dépôt, "
                              "n'importe quel dépôt est consultable par son id")
    def test_consulter_depot_voisin(self, directeur_client, compta, autre_structure):
        _f, activite_voisine = autre_structure
        depot = _depot(compta, activite_voisine, nom="Dépôt voisin")
        response = directeur_client.get(reverse("depots_reglements_consulter", args=[depot.pk]))
        assert response.status_code in (302, 403, 404)

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: reglements/views/depots_reglements_selection.py:get_queryset propose les règlements "
                              "non déposés de toutes les structures")
    def test_selection_ne_propose_pas_les_reglements_voisins(self, directeur_client, compta, activite, reglement_voisin):
        depot = _depot(compta, activite)
        assert reglement_voisin.pk not in _ids(_liste(directeur_client, "depots_reglements_ajouter_reglement", iddepot=depot.pk))

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: reglements/views/depots_reglements_selection.py:Enregistrement_reglements "
                              "accepte n'importe quel id de règlement, y compris d'une autre structure")
    def test_ajouter_un_reglement_voisin_au_depot(self, directeur_client, compta, activite, reglement_voisin):
        depot = _depot(compta, activite)
        directeur_client.post(reverse("depots_reglements_ajouter_reglement", args=[depot.pk]),
                              {"selections": json.dumps([reglement_voisin.pk])})
        reglement_voisin.refresh_from_db()
        assert reglement_voisin.depot is None


# ---------------------------------------------------------------------------
# Analyses
# ---------------------------------------------------------------------------

def _periode(debut="01/01/2026", fin="31/12/2026"):
    """As typed in the date range picker."""
    return "%s - %s" % (debut, fin)


def _lignes(response):
    return json.loads(response.context["liste_lignes"])


@pytest.mark.django_db
class TestSyntheseModes:
    def _post(self, client, activites, **extra):
        data = {"type_reglements": "saisis", "periode": _periode(), "choix_activites": "activites", "liste_activites": [a.pk for a in activites],
                "types_prestations": ["cotisation", "consommation", "location", "autre", "avoir"], "ventilation": ""}
        data.update(extra)
        return client.post(reverse("synthese_modes_reglements"), data)

    def test_page(self, directeur_client):
        response = directeur_client.get(reverse("synthese_modes_reglements"))
        assert response.status_code == 200

    def test_montants_par_activite_prestation_et_mode(self, directeur_client, compta, reglement, activite):
        especes = _reglement(compta, reglement.famille, Decimal("15"), mode="especes")
        _ventiler(especes, _prestation(reglement.famille, activite, Decimal("15"), label="Sortie"), Decimal("15"))
        response = self._post(directeur_client, [activite])
        assert response.context["liste_colonnes"] == ["Activités/Prestations", "Chèque", "Espèces", "Total"]
        lignes = _lignes(response)
        activite_ligne = next(l for l in lignes if l["regroupement"])
        assert activite_ligne["col0"] == "Centre de loisirs"
        assert (activite_ligne["col1"], activite_ligne["col2"], activite_ligne["col3"]) == (40.0, 15.0, 55.0)
        detail = {l["col0"]: l for l in lignes if not l["regroupement"]}
        assert detail["Journée"]["col3"] == 40.0 and detail["Sortie"]["col3"] == 15.0

    def test_periode_exclut_les_reglements_hors_periode(self, directeur_client, reglement, activite):
        response = self._post(directeur_client, [activite], periode=_periode("01/01/2027", "31/12/2027"))
        assert _lignes(response) == []

    def test_reglements_non_deposes(self, directeur_client, compta, reglement, activite):
        depose = _reglement(compta, reglement.famille, Decimal("10"), depot=_depot(compta, activite))
        _ventiler(depose, _prestation(reglement.famille, activite, Decimal("10"), label="Déposée"), Decimal("10"))
        response = self._post(directeur_client, [activite], type_reglements="non_deposes")
        libelles = {l["col0"] for l in _lignes(response)}
        assert "Journée" in libelles and "Déposée" not in libelles

    def test_avoirs_reglement_non_ventile(self, directeur_client, compta, reglement, activite):
        _reglement(compta, reglement.famille, Decimal("25"))
        response = self._post(directeur_client, [activite])
        avoirs = next(l for l in _lignes(response) if l["col0"] == "Avoirs" and l["regroupement"])
        assert avoirs["col1"] == 25.0

    def test_sans_avoirs_si_type_decoche(self, directeur_client, compta, reglement, activite):
        _reglement(compta, reglement.famille, Decimal("25"))
        response = self._post(directeur_client, [activite], types_prestations=["consommation"])
        assert "Avoirs" not in {l["col0"] for l in _lignes(response)}

    def test_cotisations_regroupees(self, directeur_client, compta, famille_bureau, activite):
        famille, _t, _e = famille_bureau
        cotis = _prestation(famille, activite, Decimal("20"), label="Adhésion", categorie="cotisation")
        regl = _reglement(compta, famille, Decimal("20"))
        _ventiler(regl, cotis, Decimal("20"))
        lignes = _lignes(self._post(directeur_client, [activite]))
        assert "Cotisations" in {l["col0"] for l in lignes if l["regroupement"]}

    def test_formulaire_invalide(self, directeur_client, activite):
        response = directeur_client.post(reverse("synthese_modes_reglements"), {"type_reglements": "saisis"})
        assert response.status_code == 200
        assert {"periode", "activites", "types_prestations"} <= set(response.context["form_parametres"].errors)

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: reglements/views/synthese_modes_reglements.py:Get_resultats fait confiance aux ids d'activités "
                              "postés, un directeur obtient les montants d'une activité d'une autre structure")
    def test_activite_d_une_autre_structure(self, directeur_client, reglement_voisin, autre_structure):
        _f, activite_voisine = autre_structure
        response = self._post(directeur_client, [activite_voisine])
        assert _lignes(response) == []

    def test_redirige_vers_la_correction_si_anomalie_de_ventilation(self, directeur_client, compta, famille_bureau, activite):
        famille, _t, _e = famille_bureau
        _prestation(famille, activite, Decimal("30"))
        _reglement(compta, famille, Decimal("30"))  # paid but not ventilated
        response = directeur_client.get(reverse("synthese_modes_reglements"))
        assert response.status_code == 302
        assert response.url.startswith(reverse("corriger_ventilation"))
        # the correction page itself can ask to bypass the check
        assert directeur_client.get(reverse("synthese_modes_reglements"), {"correction_ventilation": 1}).status_code == 200


@pytest.mark.django_db
class TestDetailsVentilations:
    def test_detail_ventilations_d_un_depot(self, directeur_client, compta, reglement, activite):
        depot = _depot(compta, activite, montant=Decimal("50"))
        Reglement.objects.filter(pk=reglement.pk).update(depot=depot)
        response = directeur_client.post(reverse("detail_ventilations_depots"), {
            "type_selection": "DATE_DEPOT", "periode": _periode(), "regroupement_colonne": "mois",
            "afficher_detail": "on", "afficher_date_depot": "on", "afficher_montant_depot": "on"})
        assert response.status_code == 200, response.context["form_parametres"].errors
        lignes = _lignes(response)
        assert response.context["liste_colonnes"] == ["Dépôt", "03/2026", "Non ventilé", "Total"]
        ligne = lignes[0]
        assert ligne["col0"] == "Dépôt de mars (02/03/2026 - 50.00)"
        assert (ligne["col1"], ligne["col2"], ligne["col3"]) == (40.0, 10.0, 50.0)  # 10 € of the dépôt not ventilated

    def test_detail_prestations_d_un_depot(self, directeur_client, compta, reglement, activite):
        depot = _depot(compta, activite, montant=Decimal("40"))
        Reglement.objects.filter(pk=reglement.pk).update(depot=depot)
        response = directeur_client.post(reverse("detail_prestations_depot"), {"depot": depot.pk, "afficher_tarif_unitaire": "on"})
        assert response.status_code == 200, response.context["form_parametres"].errors
        assert response.context["titre"] == "Dépôt de mars"
        lignes = _lignes(response)
        assert [(l["label"], l["quantite"], l["total"]) for l in lignes] == [("Centre de loisirs", 1, 40.0), ("Journée", 1.0, 40.0)]
        assert lignes[1]["tarif_unitaire"] == 40.0

    def test_detail_prestations_d_un_depot_avec_avoir(self, directeur_client, compta, reglement, activite):
        depot = _depot(compta, activite, montant=Decimal("65"))
        Reglement.objects.filter(pk=reglement.pk).update(depot=depot)
        response = directeur_client.post(reverse("detail_prestations_depot"), {"depot": depot.pk})
        lignes = _lignes(response)
        non_ventile = next(l for l in lignes if l["label"] == "Non ventilé" and l["regroupement"])
        assert non_ventile["total"] == 25.0

    def test_detail_ventilations_d_un_reglement_par_famille(self, directeur_client, reglement):
        response = directeur_client.post(reverse("detail_ventilations_reglements"), {
            "type_selection": "FAMILLE", "famille": reglement.famille_id, "periode": _periode(), "regroupement_colonne": "annee",
            "afficher_detail": "on", "afficher_id": "on", "afficher_montant": "on"})
        assert response.status_code == 200, response.context["form_parametres"].errors
        assert response.context["liste_colonnes"] == ["Règlement", "2026", "Non ventilé", "Total"]
        lignes = _lignes(response)
        assert lignes[0]["col0"] == "ID%d - 40.00" % reglement.pk
        assert (lignes[0]["col1"], lignes[0]["col2"], lignes[0]["col3"]) == (40.0, 0.0, 40.0)
        assert lignes[1]["col0"] == "Centre de loisirs : Journée"

    def test_detail_ventilations_reglement_non_ventile(self, directeur_client, compta, famille_bureau):
        famille, _t, _e = famille_bureau
        regl = _reglement(compta, famille, Decimal("18"))
        response = directeur_client.post(reverse("detail_ventilations_reglements"), {
            "type_selection": "DATE_SAISIE", "periode": _periode(), "regroupement_colonne": "mois", "afficher_detail": "on"})
        lignes = _lignes(response)
        assert response.context["liste_colonnes"] == ["Règlement", "Non ventilé", "Total"]
        assert lignes[0]["col1"] == 18.0 and lignes[0]["col2"] == 18.0
        assert lignes[1]["col0"] == "Non ventilé"


@pytest.mark.django_db
class TestListeDetaillee:
    def _lignes(self, client, **data):
        response = client.post(reverse("liste_detaillee_reglements"), data)
        assert response.status_code == 200
        return _lignes(response)

    def test_filtre_par_activite_et_mode(self, directeur_client, compta, reglement, activite):
        especes = _reglement(compta, reglement.famille, Decimal("9"), mode="especes")
        _ventiler(especes, _prestation(reglement.famille, activite, Decimal("9"), label="Sortie"), Decimal("9"))
        lignes = self._lignes(directeur_client, activite=activite.pk, mode_regl=compta["especes"].pk)
        assert [l["idreglement"] for l in lignes] == [especes.pk]
        assert lignes[0]["mode"] == "Espèces" and lignes[0]["montant"] == 9.0

    def test_activite_d_une_autre_structure_refusee(self, directeur_client, autre_structure):
        _f, activite_voisine = autre_structure
        # The form is invalid: the view renders the empty page, not the results
        response = directeur_client.post(reverse("liste_detaillee_reglements"), {"activite": activite_voisine.pk})
        assert response.status_code == 200
        assert "liste_lignes" not in response.context

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: reglements/views/liste_detaillee_reglements.py:Get_resultats sans filtre d'activité "
                              "renvoie les règlements de toutes les structures")
    def test_sans_filtre_seulement_mes_reglements(self, directeur_client, reglement, reglement_voisin):
        ids = {l["idreglement"] for l in self._lignes(directeur_client)}
        assert reglement_voisin.pk not in ids

    def test_export_compta_modes_retenus(self, directeur_client, compta, reglement):
        # Modes with ids 1, 2, 5, 6 are the ones exported (hard-coded in the view): 'Chèque' is id 1.
        assert compta["mode"].pk == 1
        lignes = self._lignes(directeur_client, export="on")
        assert lignes[0]["objet"].startswith("Pension - ") and lignes[0]["montant"] == 40.0
        assert lignes[0]["date"] == "02/03/2026"


@pytest.mark.django_db
class TestLotFactures:
    def test_reglements_du_lot(self, directeur_client, compta, famille_bureau, activite):
        famille, _t, _e = famille_bureau
        lot = LotFactures.objects.create(nom="Lot de mars")
        facture = Facture.objects.create(numero=1, famille=famille, date_edition=JOUR, date_debut=JOUR, date_fin=JOUR,
                                         total=Decimal("40"), solde_actuel=Decimal("40"), lot=lot)
        prestation = _prestation(famille, activite, Decimal("40"), facture=facture)
        regl = _reglement(compta, famille, Decimal("100"))
        _ventiler(regl, prestation, Decimal("40"))
        hors_lot = _reglement(compta, famille, Decimal("7"))
        _ventiler(hors_lot, _prestation(famille, activite, Decimal("7"), label="Hors lot"), Decimal("7"))
        response = directeur_client.post(reverse("reglements_lot_factures"), {"lot_factures": lot.pk})
        assert response.status_code == 200
        assert response.context["titre"] == "Lot de mars"
        lignes = _lignes(response)
        assert [(l["idreglement"], l["montant"], l["part_lot"]) for l in lignes] == [(regl.pk, 100.0, 40.0)]

    def test_lot_obligatoire(self, directeur_client):
        response = directeur_client.post(reverse("reglements_lot_factures"), {})
        assert "lot_factures" in response.context["form_parametres"].errors


# ---------------------------------------------------------------------------
# Ventilation
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCorrigerVentilation:
    @pytest.fixture
    def anomalie(self, compta, famille_bureau, activite):
        """30 € of prestations, 20 € paid, nothing ventilated."""
        famille, _t, enfant = famille_bureau
        p1 = _prestation(famille, activite, Decimal("15"), label="Jour 1", date=datetime.date(2026, 3, 1), individu=enfant)
        p2 = _prestation(famille, activite, Decimal("15"), label="Jour 2", date=datetime.date(2026, 3, 2), individu=enfant)
        regl = _reglement(compta, famille, Decimal("20"))
        return famille, p1, p2, regl

    def test_page_signale_les_anomalies(self, directeur_client, anomalie):
        famille = anomalie[0]
        response = directeur_client.get(reverse("corriger_ventilation"))
        assert response.status_code == 200
        assert "1 anomalie de ventilation" in response.context["box_introduction"]
        item = response.context["items"][0]
        assert item["famille"] == famille
        assert item["valeurs"]["reste_a_ventiler"] == Decimal("20.00")

    def test_page_sans_anomalie(self, directeur_client, reglement):
        response = directeur_client.get(reverse("corriger_ventilation"))
        assert "Aucune anomalie" in response.context["box_introduction"]
        assert response.context["items"] == []

    def test_anomalie_d_une_autre_structure_masquee(self, directeur_client, compta, autre_structure):
        voisine, activite_voisine = autre_structure
        _prestation(voisine, activite_voisine, Decimal("30"))
        _reglement(compta, voisine, Decimal("30"))
        assert directeur_client.get(reverse("corriger_ventilation")).context["items"] == []

    def test_ventilation_automatique(self, directeur_client, anomalie):
        famille, p1, p2, regl = anomalie
        response = directeur_client.post(reverse("corriger_ventilation"), {"selections": json.dumps([famille.pk])})
        assert response.status_code == 200
        # The oldest prestation is settled first, the rest goes on the next one
        montants = {v.prestation_id: v.montant for v in Ventilation.objects.filter(reglement=regl)}
        assert montants == {p1.pk: Decimal("15.00"), p2.pk: Decimal("5.00")}
        assert response.context["items"] == []

    def test_aucune_ligne_cochee(self, directeur_client, anomalie):
        response = directeur_client.post(reverse("corriger_ventilation"), {"selections": "[]"})
        assert [str(m) for m in response.context["messages"]] == ["Vous n'avez coché aucune ligne !"]
        assert not Ventilation.objects.exists()

    def test_actualiser_ne_change_rien(self, directeur_client, anomalie):
        response = directeur_client.post(reverse("corriger_ventilation"), {"action": "actualiser"})
        assert response.status_code == 200
        assert not Ventilation.objects.exists()


@pytest.mark.django_db
class TestVentilationAuto:
    def test_ventilation_partielle_completee(self, compta, famille_bureau, activite):
        famille, _t, _e = famille_bureau
        prestation = _prestation(famille, activite, Decimal("30"))
        regl = _reglement(compta, famille, Decimal("30"))
        _ventiler(regl, prestation, Decimal("10"))
        assert utils_ventilation.Ventilation_auto(IDfamille=famille.pk) is True
        ventilation = Ventilation.objects.get(reglement=regl, prestation=prestation)
        assert ventilation.montant == Decimal("30")

    def test_credit_reparti_sur_plusieurs_reglements(self, compta, famille_bureau, activite):
        famille, _t, _e = famille_bureau
        prestation = _prestation(famille, activite, Decimal("30"))
        r1 = _reglement(compta, famille, Decimal("10"))
        r2 = _reglement(compta, famille, Decimal("50"))
        utils_ventilation.Ventilation_auto(IDfamille=famille.pk)
        assert sum(v.montant for v in Ventilation.objects.filter(prestation=prestation)) == Decimal("30")
        assert Ventilation.objects.get(reglement=r1).montant == Decimal("10")
        assert Ventilation.objects.get(reglement=r2).montant == Decimal("20")

    def test_prestation_negative_refusee(self, compta, famille_bureau, activite):
        famille, _t, _e = famille_bureau
        _prestation(famille, activite, Decimal("-5"), label="Avoir")
        _reglement(compta, famille, Decimal("10"))
        assert utils_ventilation.Ventilation_auto(IDfamille=famille.pk) is False
        assert not Ventilation.objects.exists()

    def test_met_a_jour_le_solde_des_factures(self, compta, famille_bureau, activite):
        famille, _t, _e = famille_bureau
        facture = Facture.objects.create(numero=1, famille=famille, date_edition=JOUR, date_debut=JOUR, date_fin=JOUR,
                                         total=Decimal("30"), solde_actuel=Decimal("30"))
        _prestation(famille, activite, Decimal("30"), facture=facture)
        _reglement(compta, famille, Decimal("30"))
        utils_ventilation.Ventilation_auto(IDfamille=famille.pk)
        facture.refresh_from_db()
        assert facture.solde_actuel == Decimal("0")

    def test_anomalies_ignorent_l_excedent(self, compta, famille_bureau, activite):
        """Paid more than due: only what can be ventilated (the prestations) is reported."""
        famille, _t, _e = famille_bureau
        _prestation(famille, activite, Decimal("30"))
        _reglement(compta, famille, Decimal("100"))
        anomalies = utils_ventilation.GetAnomaliesVentilation([activite])
        assert anomalies[famille.pk]["reste_a_ventiler"] == Decimal("30")
        assert anomalies[famille.pk]["solde"] == Decimal("70")

    def test_aucune_anomalie_si_tout_est_ventile(self, reglement, activite):
        assert utils_ventilation.GetAnomaliesVentilation([activite]) == {}


@pytest.mark.django_db
class TestPagesAnonymes:
    @pytest.mark.parametrize("name", ["liste_reglements", "depots_reglements_liste", "liste_recus", "corriger_ventilation",
                                       "synthese_modes_reglements", "liste_detaillee_reglements", "reglements_toc"])
    def test_connexion_requise(self, client, name):
        response = client.get(reverse(name))
        assert response.status_code == 302 and "connexion" in response.url

    def test_les_familles_n_accedent_pas_au_menu(self, client, famille_bureau):
        famille, _t, _e = famille_bureau
        client.force_login(famille.utilisateur)
        response = client.get(reverse("liste_reglements"))
        assert response.status_code in (302, 403)

    @pytest.mark.parametrize("name", ["reglements_toc", "liste_reglements", "liste_reglements_disponibles", "liste_recus", "liste_paiements",
                                       "liste_detaillee_reglements", "reglements_lot_factures", "synthese_modes_reglements",
                                       "detail_prestations_depot", "detail_ventilations_depots", "detail_ventilations_reglements",
                                       "depots_reglements_liste", "depots_reglements_ajouter", "ajouter_reglement_familles",
                                       "corriger_ventilation"])
    def test_pages_du_menu(self, directeur_client, organisateur, name):
        assert directeur_client.get(reverse(name)).status_code == 200


@pytest.mark.django_db
class TestMajMontantDepots:
    def test_recalcule_le_total_de_chaque_depot(self, compta, reglement, activite):
        from reglements.utils import utils_depots

        depot = _depot(compta, activite, montant=Decimal("999"))
        vide = _depot(compta, activite, nom="Vide", montant=Decimal("5"))
        Reglement.objects.filter(pk=reglement.pk).update(depot=depot)
        _reglement(compta, reglement.famille, Decimal("2.50"), depot=depot)
        utils_depots.Maj_montant_depots()
        depot.refresh_from_db()
        vide.refresh_from_db()
        assert depot.montant == Decimal("42.50")
        assert not vide.montant


# ---------------------------------------------------------------------------
# Facturation > Impayés
# ---------------------------------------------------------------------------

@pytest.fixture
def prestation_en_deux_fois(compta, famille_bureau, activite):
    """A 100 € prestation half paid with two règlements: 20 € entered in March and deposited in
    April, 30 € entered in April and not deposited. 50 € are still due."""
    famille, _t, _e = famille_bureau
    prestation = _prestation(famille, activite, Decimal("100"))
    depot = Depot.objects.create(nom="Dépôt d'avril", date=datetime.date(2026, 4, 15), compte=compta["compte"], activite=activite)
    _ventiler(_reglement(compta, famille, Decimal("20"), depot=depot), prestation, Decimal("20"))
    _ventiler(_reglement(compta, famille, Decimal("30"), date=datetime.date(2026, 4, 2)), prestation, Decimal("30"))
    return prestation


MARS = _periode("01/03/2026", "31/03/2026")
AVRIL = _periode("01/04/2026", "30/04/2026")


@pytest.mark.django_db
class TestImpayes:
    @pytest.mark.parametrize("filtres, impaye", [
        ({}, 50),
        ({"filtre_reglements_saisis": MARS}, 80),
        ({"filtre_reglements_saisis": AVRIL}, 70),
        ({"filtre_reglements_deposes": MARS}, 100),
        ({"filtre_reglements_deposes": AVRIL}, 80),
    ])
    def test_synthese_filtres_saisis_et_deposes(self, directeur_client, prestation_en_deux_fois, activite, filtres, impaye):
        response = directeur_client.post(reverse("synthese_impayes"), {
            "periode": MARS, "choix_activites": "activites", "liste_activites": [activite.pk],
            "regroupement_lignes": "familles", "regroupement_colonnes": "mois", "donnees": ["consommation"], **filtres})
        (ligne,) = _lignes(response)
        assert ligne["col2"] == impaye  # col1 = mars, col2 = total

    def test_solder_une_prestation_reglee_en_plusieurs_fois(self, directeur_client, compta, prestation_en_deux_fois, activite):
        famille = prestation_en_deux_fois.famille
        _prestation(famille, activite, Decimal("10"))
        parametres = {"compte": compta["compte"].pk, "mode": compta["mode"].pk, "emetteur": "", "periode": MARS}
        response = directeur_client.post(reverse("solder_impayes"), parametres)
        lignes = json.loads(response.context["data"]["liste_lignes"])
        assert lignes == [{"0": famille.nom, "1": 2, "2": 60.0, "3": famille.pk}]
        donnees = {**parametres, "selections": json.dumps(lignes), "date_debut": "2026-03-01", "date_fin": "2026-03-31"}
        # Sans modèle d'impression par défaut, un message d'erreur et aucun règlement créé
        response = directeur_client.post(reverse("ajax_solder_impayes"), donnees, **AJAX)
        assert response.status_code == 401 and "modèle d'impression" in response.json()["erreur"]
        assert Reglement.objects.count() == 2

        # Le montant affiché devient celui du règlement créé : il doit correspondre à ce qui est ventilé
        ModeleImpression.objects.filter(pk=compta["modelimp"].pk).update(defaut=True)
        response = directeur_client.post(reverse("ajax_solder_impayes"), donnees, **AJAX)
        assert response.json() == {"resultat": True}
        reglement = Reglement.objects.latest("pk")
        assert reglement.montant == Decimal("60")
        assert sum(v.montant for v in Ventilation.objects.filter(reglement=reglement)) == Decimal("60")
