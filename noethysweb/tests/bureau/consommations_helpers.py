"""Helpers et fixtures partagés par les tests des consommations (grille, listes, états)."""

import datetime
import json
import uuid
from decimal import Decimal

import pytest
from core.models import (
    CategorieTarif, CombiTarif, Consommation, NomTarif, Ouverture, Prestation, Tarif, TarifLigne, Unite, Ventilation,
)
from django.urls import reverse
from tests.bureau.conftest import AJAX
from tests.unit.factories import ActiviteFactory, GroupeFactory, InscriptionFactory

JOUR = datetime.date(2990, 3, 4)  # date lointaine (Recherche_tarif_valide borne les tarifs sans fin au 2999-01-01)


def make_activite_grille(structure, nom="Accueil", montant="10", date=JOUR):
    """Activité avec un groupe, une unité ouverte à `date`, une catégorie et un tarif montant_unique."""
    activite = ActiviteFactory(structure=structure, nom=nom)
    groupe = GroupeFactory(activite=activite, nom="G1")
    unite = Unite.objects.create(activite=activite, ordre=1, nom="Journée", abrege="J")
    Ouverture.objects.create(activite=activite, unite=unite, groupe=groupe, date=date)
    categorie = CategorieTarif.objects.create(activite=activite, nom="Normal")
    nom_tarif = NomTarif.objects.create(activite=activite, nom="Tarif journée")
    tarif = Tarif.objects.create(activite=activite, nom_tarif=nom_tarif, date_debut=datetime.date(2020, 1, 1),
                                 methode="montant_unique", description="Tarif journée",
                                 etats=["reservation", "present"])
    tarif.categories_tarifs.add(categorie)
    ligne = TarifLigne.objects.create(activite=activite, tarif=tarif, num_ligne=1, montant_unique=Decimal(montant))
    combi = CombiTarif.objects.create(tarif=tarif, type="JOURN")
    combi.unites.add(unite)
    return activite, groupe, unite, categorie, tarif, ligne


@pytest.fixture
def grille(db, structure, famille_bureau):
    famille, titulaire, enfant = famille_bureau
    activite, groupe, unite, categorie, tarif, ligne = make_activite_grille(structure)
    inscription = InscriptionFactory(famille=famille, individu=enfant, activite=activite, groupe=groupe,
                                     categorie_tarif=categorie, date_debut=datetime.date(2020, 1, 1))
    return dict(famille=famille, enfant=enfant, activite=activite, groupe=groupe, unite=unite, categorie=categorie,
                tarif=tarif, ligne=ligne, inscription=inscription)


def conso_dict(g, etat="reservation", pk=None, date=JOUR, **kw):
    pk = pk or str(uuid.uuid4())
    d = {
        "pk": pk, "individu": g["enfant"].pk, "inscription": g["inscription"].pk, "activite": g["activite"].pk,
        "date": str(date), "unite": g["unite"].pk, "groupe": g["groupe"].pk, "heure_debut": None, "heure_fin": None,
        "etat": etat, "categorie_tarif": g["categorie"].pk, "prestation": None, "quantite": 1, "evenement": None,
        "badgeage_debut": None, "badgeage_fin": None, "famille": g["famille"].pk, "dirty": True, "forfait": None,
        "key_case": "%s_%s_%s" % (date, g["inscription"].pk, g["unite"].pk),
    }
    d.update(kw)
    return d


def case_dict(g, date=JOUR):
    return {"date": str(date), "inscription": g["inscription"].pk, "activite": g["activite"].pk,
            "categorie_tarif": g["categorie"].pk, "famille": g["famille"].pk, "individu": g["enfant"].pk,
            "groupe": g["groupe"].pk, "unite": g["unite"].pk, "evenement": None}


def payload(g, consos, prestations=None, suppressions=None, date=JOUR):
    key = "%s_%s" % (date, g["inscription"].pk)
    return {
        "mode": "date", "cases_touchees": {c["key_case"]: case_dict(g, date) for c in consos},
        "consommations": {key: consos}, "prestations": prestations or {}, "dict_aides": [], "liste_vacances": [],
        "dict_suppressions": suppressions or {"consommations": [], "prestations": [], "memos": []},
    }


def facturer(client, data):
    r = client.post(reverse("ajax_facturer"), {"donnees": json.dumps(data)}, **AJAX)
    assert r.status_code == 200, r.content
    return r.json()


def enregistrer(client, donnees):
    """POST de sauvegarde du gestionnaire (JSON `donnees` comme le fait grille.js)."""
    r = client.post(reverse("gestionnaire_conso"), {"donnees": json.dumps(donnees)})
    assert r.status_code == 302, r.status_code
    return r


def saisir(client, g, consos, prestations=None, suppressions=None, date=JOUR):
    """Parcours complet d'un clic dans la grille : calcul AJAX des prestations puis enregistrement."""
    prestations = dict(prestations or {})
    suppressions = suppressions or {"consommations": [], "prestations": [], "memos": []}
    data = payload(g, consos, prestations, suppressions, date)
    retour = facturer(client, data)
    for conso in consos:
        conso["prestation"] = retour["modifications_idprestation"].get(conso["key_case"], conso["prestation"])
    prestations.update(retour["nouvelles_prestations"])
    suppressions["prestations"] = list(suppressions["prestations"]) + [int(i) for i in retour["anciennes_prestations"] if "-" not in str(i)]
    enregistrer(client, {
        "consommations": {"%s_%s" % (date, g["inscription"].pk): consos}, "prestations": prestations,
        "suppressions": suppressions, "memos": {},
    })
    return retour


def etat_depuis_db(g):
    return [(c.etat, c.prestation.montant if c.prestation else None) for c in Consommation.objects.filter(inscription=g["inscription"])]


def dict_presta(g, presta, facture=None, dirty=False):
    """La prestation telle que la grille la garde en mémoire (cf. Get_generic_data)."""
    return {
        "date": str(presta.date), "categorie": "consommation", "label": presta.label, "montant_initial": float(presta.montant_initial),
        "montant": float(presta.montant), "activite": g["activite"].pk, "tarif": g["tarif"].pk, "facture": facture, "famille": g["famille"].pk,
        "individu": g["enfant"].pk, "categorie_tarif": g["categorie"].pk, "temps_facture": None, "quantite": 1, "tarif_ligne": g["ligne"].pk,
        "tva": None, "code_compta": None, "forfait_date_debut": None, "forfait_date_fin": None, "forfait": None, "aides": [], "dirty": dirty,
    }




@pytest.fixture
def reglement_ventile(db):
    from core.models import CompteBancaire, ModeleImpression, ModeReglement, Payeur, Reglement

    def _ventiler(prestation, montant=None):
        famille = prestation.famille
        reglement = Reglement.objects.create(
            famille=famille, date=JOUR, montant=montant or prestation.montant,
            mode=ModeReglement.objects.create(label="Chèque"), payeur=Payeur.objects.create(famille=famille, nom=famille.nom),
            compte=CompteBancaire.objects.create(nom="Compte courant"), modelimp=ModeleImpression.objects.create(categorie="reglement", nom="Reçu"),
        )
        return Ventilation.objects.create(famille=famille, reglement=reglement, prestation=prestation, montant=montant or prestation.montant)
    return _ventiler


@pytest.fixture
def autre_grille(db, organisateur):
    """Une activité d'une AUTRE structure (celle du directeur n'y a pas accès) avec une réservation et sa prestation."""
    from tests.unit.factories import StructureFactory, create_famille_complete

    structure = StructureFactory(nom="Structure voisine")
    _user, famille, ratt = create_famille_complete(username="famille_voisine")
    enfant = ratt[1].individu
    activite, groupe, unite, categorie, tarif, ligne = make_activite_grille(structure, nom="Accueil voisin")
    inscription = InscriptionFactory(famille=famille, individu=enfant, activite=activite, groupe=groupe, categorie_tarif=categorie, date_debut=datetime.date(2020, 1, 1))
    g = dict(structure=structure, famille=famille, enfant=enfant, activite=activite, groupe=groupe, unite=unite, categorie=categorie, tarif=tarif, ligne=ligne, inscription=inscription)
    presta = Prestation.objects.create(date=JOUR, categorie="consommation", label="Tarif journée", montant_initial=10, montant=10, activite=activite,
                                       tarif=tarif, famille=famille, individu=enfant, categorie_tarif=categorie, tarif_ligne=ligne)
    g["prestation"] = presta
    g["conso"] = Consommation.objects.create(individu=enfant, inscription=inscription, activite=activite, date=JOUR, unite=unite, groupe=groupe,
                                             etat="reservation", categorie_tarif=categorie, prestation=presta, quantite=1)
    return g


def datatable(client, url, colonnes):
    """Exécute la requête AJAX DataTables d'une liste MyDatatable et renvoie ses lignes ({colonne: valeur} + pk)."""
    params = {"draw": "1", "start": "0", "length": "100", "search[value]": "", "search[regex]": "false"}
    for index, name in enumerate(colonnes):
        params.update({
            f"columns[{index}][data]": str(index), f"columns[{index}][name]": name,
            f"columns[{index}][searchable]": "true", f"columns[{index}][orderable]": "true",
            f"columns[{index}][search][value]": "", f"columns[{index}][search][regex]": "false",
        })
    response = client.get(url, params, **AJAX)
    assert response.status_code == 200
    return [{name: ligne[str(index)] for index, name in enumerate(colonnes)} | {"pk": ligne["DT_RowId"]}
            for ligne in response.json()["data"]]


COLONNES_LISTE_CONSO = ["check", "idconso", "date_saisie", "individu", "famille", "date", "unite", "groupe", "activite", "etat",
                        "heure_debut", "heure_fin", "quantite", "categorie_tarif", "prestation", "label_prestation",
                        "montant_prestation", "ville_resid", "actions"]
