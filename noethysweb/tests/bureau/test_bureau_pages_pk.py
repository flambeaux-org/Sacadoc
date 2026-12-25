"""GET the detail pages (modifier / supprimer / consulter...) of every bureau route taking a single ``pk``.

The routes are discovered like in test_bureau_pages; the object is built by introspecting the model
(required fields filled with a dummy value, required foreign keys created recursively). Models that
cannot be built that way are listed in NON_CONSTRUITS (skipped); any other failure to build fails the test.
"""

import datetime
import decimal

import pytest
from core.models import Activite, Famille, Individu, Structure
from django.apps import apps
from django.db import models
from django.urls import reverse
from tests.bureau.conftest import get_permissions
from tests.bureau.test_bureau_pages import BUGS, MENU_CODE, ROUTES, VIEW_CLASS, _avec_bugs
from tests.unit.factories import ActiviteFactory, InscriptionFactory, StructureFactory, create_famille_complete


def _valeur(field):
    if field.choices:
        return field.choices[0][0]
    if isinstance(field, (models.CharField, models.TextField)):
        return "x"[: field.max_length or 1]
    if isinstance(field, models.BooleanField):
        return False
    if isinstance(field, models.DateTimeField):
        return datetime.datetime(2999, 1, 1)
    if isinstance(field, models.DateField):
        return datetime.date(2999, 1, 1)
    if isinstance(field, models.TimeField):
        return datetime.time(8, 0)
    if isinstance(field, models.DecimalField):
        return decimal.Decimal("1")
    if isinstance(field, (models.IntegerField, models.FloatField)):
        return 1
    raise NotImplementedError(field)


def construire(model, profondeur=0):
    """Create (or reuse) one instance of `model`, filling every required field."""
    if profondeur > 4:
        raise RecursionError(model)
    existant = model.objects.first()
    if existant:
        return existant
    kwargs = {}
    for field in model._meta.concrete_fields:
        if field.primary_key or field.null or field.has_default() or field.auto_created:
            continue
        if isinstance(field, models.ForeignKey):
            kwargs[field.name] = construire(field.related_model, profondeur + 1)
        elif isinstance(field, models.FileField):
            continue
        else:
            kwargs[field.name] = _valeur(field)
    return model.objects.create(**kwargs)


PK_ROUTES = sorted(
    {
        n
        for n, kw, vc, ajax, _m in ROUTES
        if kw == {"pk"} and not ajax and vc is not None and getattr(vc, "model", None) is not None
    }
)

# Pages whose model cannot be built generically (listed in the PR; need dedicated fixtures).
NON_CONSTRUITS = {
    "liste_consommations_modifier": "needs a consommation attached to a prestation (view reads prestation.famille)",
    "taches_recurrentes_modifier": "needs a valid RRULE string in `recurrence` (form parses it)",
}
# The consulter views are declared on the lines' model but their pk is the parent's.
MODELE_DU_PK = {
    "depots_cotisations_consulter": "DepotCotisations",
    "depots_reglements_consulter": "Depot",
    "rapprochements_consulter": "ComptaReleve",
}


def _modele(name):
    return apps.get_model("core", MODELE_DU_PK[name]) if name in MODELE_DU_PK else VIEW_CLASS[name].model


def test_decouverte_pk_non_vide():
    """Guard against the parametrization below silently covering nothing."""
    assert len(PK_ROUTES) > 100
    assert set(NON_CONSTRUITS) <= set(PK_ROUTES)


@pytest.mark.django_db
@pytest.mark.parametrize("name", _avec_bugs(PK_ROUTES))
def test_page_avec_pk(superutilisateur_client, famille_bureau, name):
    if name in NON_CONSTRUITS:
        pytest.skip(NON_CONSTRUITS[name])
    obj = construire(_modele(name))  # a model that cannot be built must be added to NON_CONSTRUITS, not skipped silently
    response = superutilisateur_client.get(reverse(name, kwargs={"pk": obj.pk}))
    assert response.status_code == 200, name


# ---------------------------------------------------------------------------
# Perimeter: the same pages, with an object of another structure
# ---------------------------------------------------------------------------

def _proprietaires(model, profondeur=0):
    """Foreign keys of `model` tying it to a structure: directly, or through an activity, a family, a parent..."""
    champs = []
    for field in model._meta.concrete_fields:
        if not isinstance(field, models.ForeignKey):
            continue
        if field.related_model in (Structure, Activite, Famille, Individu):
            champs.append(field)
        elif not field.null and profondeur < 3 and _proprietaires(field.related_model, profondeur + 1):
            champs.append(field)
    return champs


def construire_dans(structure, model):
    """Like construire(), with every foreign key of _proprietaires() pointing to `structure`."""
    if model is Structure:
        return structure
    if model is Activite:
        return ActiviteFactory(structure=structure)
    if model in (Famille, Individu):
        _user, famille, ratt = create_famille_complete(username="famille_%d" % Famille.objects.count())
        InscriptionFactory(famille=famille, individu=ratt[1].individu, activite=ActiviteFactory(structure=structure))
        return famille if model is Famille else ratt[1].individu
    kwargs = {field.name: construire_dans(structure, field.related_model) for field in _proprietaires(model)}
    for field in model._meta.concrete_fields:
        if field.name in kwargs or field.primary_key or field.null or field.has_default() or field.auto_created \
                or isinstance(field, models.FileField):
            continue
        kwargs[field.name] = construire(field.related_model) if isinstance(field, models.ForeignKey) \
            else _valeur(field)
    return model.objects.create(**kwargs)


ROUTES_D_UNE_STRUCTURE = [n for n in PK_ROUTES if n not in NON_CONSTRUITS and n not in BUGS and _proprietaires(_modele(n))]

# Pages opening an object of another structure by its URL. A page fixed must be removed from this list, and a new
# page must check the structure of its object instead of being added here.
SANS_CLOISONNEMENT = set("""
    activites_dupliquer albums_consulter albums_modifier albums_supprimer articles_dupliquer articles_modifier
    articles_supprimer attestations_fiscales_supprimer budgets_modifier budgets_supprimer
    categories_comptables_modifier categories_comptables_supprimer comptes_bancaires_modifier
    comptes_bancaires_supprimer contacts_urgence_modifier contacts_urgence_supprimer depots_reglements_consulter
    depots_reglements_modifier depots_reglements_supprimer emetteurs_modifier emetteurs_supprimer
    images_articles_modifier images_articles_supprimer informations_modifier informations_supprimer
    inscriptions_supprimer liste_consommations_supprimer lots_pes_consulter lots_pes_modifier lots_pes_supprimer
    lots_prelevements_consulter lots_prelevements_modifier lots_prelevements_supprimer mandats_modifier
    mandats_supprimer messages_portail_supprimer modeles_aides_modifier modeles_aides_supprimer
    modeles_pes_modifier modeles_pes_supprimer modeles_prelevements_modifier modeles_prelevements_supprimer
    modeles_prestations_supprimer notes_modifier notes_supprimer portail_documents_modifier
    portail_documents_supprimer postes_analytiques_modifier postes_analytiques_supprimer progtransports_modifier
    progtransports_supprimer rappels_supprimer rapprochements_consulter rapprochements_modifier
    rapprochements_supprimer releves_bancaires_modifier releves_bancaires_supprimer scolarites_modifier
    scolarites_supprimer signatures_emails_dupliquer signatures_emails_modifier signatures_emails_supprimer
    sondages_consulter sondages_modifier sondages_supprimer taches_modifier taches_recurrentes_supprimer
    taches_supprimer tiers_modifier tiers_supprimer traitement_modifier traitement_supprimer transports_modifier
    transports_supprimer types_consentements_modifier types_consentements_supprimer types_cotisations_modifier
    types_cotisations_supprimer types_deductions_modifier types_deduction_supprimer
    types_groupes_activites_modifier types_groupes_activites_supprimer types_pieces_collaborateurs_modifier
    types_pieces_collaborateurs_supprimer types_pieces_modifier types_pieces_supprimer virements_modifier
    virements_supprimer
""".split())


@pytest.mark.django_db
@pytest.mark.parametrize("name", [
    pytest.param(n, marks=pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the page loads the object from the id of the URL "
        "without checking its structure."
    ))) if n in SANS_CLOISONNEMENT else n for n in ROUTES_D_UNE_STRUCTURE
])
def test_objet_d_une_autre_structure_interdit(directeur, directeur_client, name):
    # With the permission of the page, otherwise the 403 would prove nothing
    directeur.user_permissions.add(*get_permissions({MENU_CODE[name] or VIEW_CLASS[name].url_liste} - {None}))
    objet = construire_dans(StructureFactory(nom="Structure voisine"), _modele(name))
    assert directeur_client.get(reverse(name, kwargs={"pk": objet.pk})).status_code in (403, 404)
