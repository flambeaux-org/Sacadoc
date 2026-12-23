"""GET the detail pages (modifier / supprimer / consulter...) of every bureau route taking a single ``pk``.

The routes are discovered like in test_bureau_pages; the object is built by introspecting the model
(required fields filled with a dummy value, required foreign keys created recursively). Models that
cannot be built that way are listed in NON_CONSTRUITS (skipped); any other failure to build fails the test.
"""

import datetime
import decimal

import pytest
from django.apps import apps
from django.db import models
from django.urls import reverse
from tests.bureau.test_bureau_pages import ROUTES, VIEW_CLASS, _avec_bugs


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


def test_decouverte_pk_non_vide():
    """Guard against the parametrization below silently covering nothing."""
    assert len(PK_ROUTES) > 100
    assert set(NON_CONSTRUITS) <= set(PK_ROUTES)


@pytest.mark.django_db
@pytest.mark.parametrize("name", _avec_bugs(PK_ROUTES))
def test_page_avec_pk(directeur_client, famille_bureau, name):
    if name in NON_CONSTRUITS:
        pytest.skip(NON_CONSTRUITS[name])
    model = apps.get_model("core", MODELE_DU_PK[name]) if name in MODELE_DU_PK else VIEW_CLASS[name].model
    obj = construire(model)  # a model that cannot be built must be added to NON_CONSTRUITS, not skipped silently
    response = directeur_client.get(reverse(name, kwargs={"pk": obj.pk}))
    assert response.status_code == 200, name
