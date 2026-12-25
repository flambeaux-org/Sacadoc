"""Smoke + access-control tests for every GET page of the fiche famille and fiche individu.

Routes are discovered from fiche_famille.urls / fiche_individu.urls so a new onglet
is covered automatically. Only routes whose kwargs can be filled from the fixture
family (idfamille / idindividu) are exercised here; routes needing another object
(pk, idfacture...) are covered by the CRUD test modules.
"""

import pytest
from django.urls import reverse
from fiche_famille import urls as famille_urls
from fiche_individu import urls as individu_urls
from tests.bureau.conftest import AJAX, build_form_data
from tests.unit.factories import (
    ActiviteFactory,
    InscriptionFactory,
    StructureFactory,
    UtilisateurFactory,
    create_famille_complete,
    create_famille_user,
)


def _routes(urlpatterns, kwargs_names):
    routes = []
    for pattern in urlpatterns:
        callback_module = getattr(pattern.callback, "__module__", "")
        if callback_module == "core.decorators":
            continue  # secure_ajax views — tested separately
        if set(pattern.pattern.converters) == set(kwargs_names):
            routes.append(pattern.name)
    return sorted(set(routes))


ROUTES_FAMILLE = _routes(famille_urls.urlpatterns, {"idfamille"})
ROUTES_INDIVIDU = _routes(
    individu_urls.urlpatterns + famille_urls.urlpatterns, {"idfamille", "idindividu"}
)
ROUTES_SANS_ARGS = ["famille_liste", "famille_ajouter", "individu_liste"]

# Pages that stream a file or redirect instead of rendering a template.
NON_HTML = {
    "famille_export_xml",
    "individu_medical_telecharger_pdf",
}

# Known failures, pinned with a strict xfail so they show up as XPASS once fixed.
BUGS = {
    "famille_reglements_ajouter": (
        "BUG: fiche_famille/forms/famille_reglements.py hard-codes Payeur.objects.get(idpayeur=3) "
        "as the default payeur; the page crashes (DoesNotExist) on any database without that row, "
        "and elsewhere offers another family's payeur."
    ),
}


def _avec_bugs(names):
    return [
        pytest.param(n, marks=pytest.mark.xfail(strict=True, reason=BUGS[n])) if n in BUGS else n
        for n in names
    ]


def _url(name, famille, individu=None):
    kwargs = {"idfamille": famille.pk}
    if individu is not None:
        kwargs["idindividu"] = individu.pk
    return reverse(name, kwargs=kwargs)


@pytest.mark.django_db
class TestPagesDirecteur:
    @pytest.mark.parametrize("name", ROUTES_SANS_ARGS)
    def test_pages_sans_argument(self, directeur_client, famille_bureau, name):
        assert directeur_client.get(reverse(name)).status_code == 200

    @pytest.mark.parametrize("name", _avec_bugs(ROUTES_FAMILLE))
    def test_pages_fiche_famille(self, directeur_client, famille_bureau, name):
        famille, _titulaire, _enfant = famille_bureau
        response = directeur_client.get(_url(name, famille))
        assert response.status_code == 200, name
        if name not in NON_HTML and response.context is not None and "famille" in response.context:
            assert response.context["famille"] == famille

    @pytest.mark.parametrize("name", ROUTES_INDIVIDU)
    def test_pages_fiche_individu(self, directeur_client, famille_bureau, name):
        famille, _titulaire, enfant = famille_bureau
        response = directeur_client.get(_url(name, famille, enfant))
        assert response.status_code == 200, name
        if name not in NON_HTML and response.context is not None and "individu" in response.context:
            assert response.context["individu"] == enfant

    def test_resume_famille_affiche_les_membres(self, directeur_client, famille_bureau):
        famille, titulaire, enfant = famille_bureau
        response = directeur_client.get(reverse("famille_resume", args=[famille.pk]))
        rattachements = {r.individu_id for r in response.context["rattachements"]}
        assert rattachements == {titulaire.pk, enfant.pk}
        assert enfant.pk in response.context["inscriptions_actuelles"]

    def test_liste_familles_limitee_aux_structures(self, directeur_client, famille_bureau):
        """famille_liste only returns families inscribed on the director's activities."""
        from fiche_famille.views.famille import Liste
        from django.test import RequestFactory

        famille, _t, _e = famille_bureau
        _user, autre_famille = create_famille_user(username="hors_structure")

        request = RequestFactory().get(reverse("famille_liste"))
        request.user = directeur_client.get(reverse("famille_liste")).wsgi_request.user
        view = Liste()
        view.setup(request)
        ids = set(view.get_queryset().values_list("pk", flat=True))
        assert famille.pk in ids
        assert autre_famille.pk not in ids


@pytest.mark.django_db
class TestAccesRefuse:
    """The bureau must be closed to anonymous visitors and to portail (famille) accounts."""

    PAGES = ["famille_resume", "famille_divers", "famille_notes_ajouter"]
    PAGES_INDIVIDU = ["individu_resume", "individu_identite", "individu_medical_liste"]

    @pytest.mark.parametrize("name", PAGES)
    def test_anonyme_redirige(self, client, famille_bureau, name):
        famille, _t, _e = famille_bureau
        response = client.get(_url(name, famille))
        assert response.status_code == 302
        assert "connexion" in response["Location"]

    @pytest.mark.parametrize("name", PAGES_INDIVIDU)
    def test_anonyme_redirige_individu(self, client, famille_bureau, name):
        famille, _t, enfant = famille_bureau
        response = client.get(_url(name, famille, enfant))
        assert response.status_code == 302
        assert "connexion" in response["Location"]

    @pytest.mark.parametrize("name", PAGES)
    def test_compte_famille_refuse(self, client, famille_bureau, name):
        famille, _t, _e = famille_bureau
        client.force_login(famille.utilisateur)
        assert client.get(_url(name, famille)).status_code == 403

    @pytest.mark.parametrize("name", PAGES_INDIVIDU)
    def test_compte_famille_refuse_individu(self, client, famille_bureau, name):
        famille, _t, enfant = famille_bureau
        client.force_login(famille.utilisateur)
        assert client.get(_url(name, famille, enfant)).status_code == 403

    def test_compte_famille_refuse_sur_suppression(self, client, famille_bureau):
        from core.models import Famille

        famille, _t, _e = famille_bureau
        client.force_login(famille.utilisateur)
        response = client.post(reverse("famille_supprimer", args=[famille.pk]))
        assert response.status_code == 403
        assert Famille.objects.filter(pk=famille.pk).exists()

    @pytest.mark.xfail(strict=True, reason=(
        "BUG: CustomView.test_func only checks has_perm() when menu_code is set; CRUD pages "
        "(famille.Liste, individu.Liste...) leave it empty and the url_liste fallback sits in "
        "an unreachable branch, so any staff account can open them without the permission."
    ))
    def test_staff_sans_permission_refuse_sur_liste(self, client, organisateur):
        from tests.unit.factories import UtilisateurFactory

        user = UtilisateurFactory(username="sans_droits", is_superuser=False)
        client.force_login(user)
        assert client.get(reverse("famille_liste")).status_code == 403
        assert client.get(reverse("individu_liste")).status_code == 403


@pytest.mark.django_db
class TestSecureAjax:
    def test_requete_non_ajax_rejetee(self, directeur_client, famille_bureau):
        _f, titulaire, _e = famille_bureau
        response = directeur_client.post(
            reverse("ajax_definir_titulaire"), {"idrattachement": titulaire.pk}
        )
        assert response.status_code == 400

    def test_anonyme_rejete(self, client, famille_bureau):
        response = client.post(reverse("ajax_definir_titulaire"), {}, **AJAX)
        assert response.status_code == 403

    def test_compte_famille_rejete(self, client, famille_bureau):
        famille, _t, _e = famille_bureau
        client.force_login(famille.utilisateur)
        response = client.post(reverse("ajax_definir_titulaire"), {}, **AJAX)
        assert response.status_code == 403


# ---------------------------------------------------------------------------
# Director's perimeter: families enrolled only in another structure
# ---------------------------------------------------------------------------

PAGES_PERIMETRE = [
    "famille_resume", "famille_divers", "individu_resume", "individu_identite", "individu_coords",
    "individu_medical_liste", "individu_contacts_liste",
]


def _url_fiche(name, famille, individu):
    return _url(name, famille, individu if name.startswith("individu_") else None)


def _queryset_liste(view_class, user):
    from django.test import RequestFactory

    request = RequestFactory().get("/")
    request.user = user
    view = view_class()
    view.setup(request)
    return view.get_queryset()


def _tenter_modification(client, url, **valeurs):
    """Submit the edit form as a browser would; does nothing if the page is refused."""
    response = client.get(url)
    if response.status_code == 200:
        assert client.post(url, build_form_data(response.context["form"], **valeurs)).status_code == 302


@pytest.fixture
def directeur_simple(db, organisateur, structure):
    """A director holding every menu permission but not superuser, attached to `structure` only."""
    from core.models import Utilisateur
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType

    user = UtilisateurFactory(username="directeur_simple", is_superuser=False)
    user.structures.add(structure)
    # The test DB is built with --nomigrations: the permission rows may not exist yet
    content_type = ContentType.objects.get_for_model(Utilisateur)
    Permission.objects.bulk_create(
        [Permission(codename=code, name=nom[:255], content_type=content_type)
         for code, nom in Utilisateur._meta.permissions], ignore_conflicts=True)
    user.user_permissions.set(Permission.objects.filter(content_type=content_type))
    return user


@pytest.fixture
def directeur_simple_client(client, directeur_simple):
    client.force_login(directeur_simple)
    return client


@pytest.fixture
def famille_voisine(db, organisateur):
    """(famille, enfant) enrolled only in another structure."""
    _user, famille, ratt = create_famille_complete(username="famille_voisine")
    enfant = ratt[1].individu
    InscriptionFactory(famille=famille, individu=enfant,
                       activite=ActiviteFactory(structure=StructureFactory(nom="Structure voisine")))
    return famille, enfant


@pytest.fixture
def information_voisine(famille_voisine):
    from core.models import CategorieInformation, Information

    return Information.objects.create(individu=famille_voisine[1], intitule="Allergie",
                                      categorie=CategorieInformation.objects.create(nom="Allergies"))


@pytest.mark.django_db
class TestPerimetre:
    @pytest.mark.parametrize("name", PAGES_PERIMETRE + ["individu_medical_telecharger_pdf"])
    def test_fiche_de_ma_structure_accessible(self, directeur_simple_client, famille_bureau, name):
        famille, _t, enfant = famille_bureau
        assert directeur_simple_client.get(_url_fiche(name, famille, enfant)).status_code == 200

    def test_liste_familles(self, directeur_simple, famille_bureau, famille_voisine):
        from fiche_famille.views.famille import Liste

        assert list(_queryset_liste(Liste, directeur_simple)) == [famille_bureau[0]]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): individu_liste is not filtered, it shows the "
        "individuals (with addresses and phone numbers) of every structure."
    ))
    def test_liste_individus(self, directeur_simple, famille_bureau, famille_voisine):
        from fiche_individu.views.individu import Liste

        familles = {rattachement.famille for rattachement in _queryset_liste(Liste, directeur_simple)}
        assert familles == {famille_bureau[0]}

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the family and individual pages load the record "
        "from the URL id alone, so another structure's family opens by its URL."
    ))
    @pytest.mark.parametrize("name", PAGES_PERIMETRE)
    def test_fiche_d_une_autre_structure_interdite(self, directeur_simple_client, famille_voisine, name):
        assert directeur_simple_client.get(_url_fiche(name, *famille_voisine)).status_code in (403, 404)

    def test_pdf_medical_d_une_autre_structure_interdit(self, directeur_simple_client, famille_voisine):
        url = _url("individu_medical_telecharger_pdf", *famille_voisine)
        assert directeur_simple_client.get(url).status_code == 403

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): another structure's family can be edited by its URL."
    ))
    def test_modifier_une_famille_d_une_autre_structure_interdit(self, directeur_simple_client, famille_voisine):
        famille, _e = famille_voisine
        _tenter_modification(directeur_simple_client, _url("famille_divers_modifier", famille), memo="Détourné")
        famille.refresh_from_db()
        assert famille.memo != "Détourné"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): another structure's individual can be edited by its URL."
    ))
    def test_modifier_un_individu_d_une_autre_structure_interdit(self, directeur_simple_client, famille_voisine):
        famille, enfant = famille_voisine
        _tenter_modification(directeur_simple_client, _url("individu_identite_modifier", famille, enfant),
                             prenom="Détourné")
        enfant.refresh_from_db()
        assert enfant.prenom != "Détourné"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the medical information of another structure's child "
        "can be edited by its id, even through the URL of one of the director's own families."
    ))
    @pytest.mark.parametrize("via_ma_famille", [False, True])
    def test_modifier_une_information_medicale_interdit(self, directeur_simple_client, famille_bureau,
                                                        famille_voisine, information_voisine, via_ma_famille):
        famille, enfant = (famille_bureau[0], famille_bureau[2]) if via_ma_famille else famille_voisine
        url = reverse("individu_informations_modifier", args=[famille.pk, enfant.pk, information_voisine.pk])
        _tenter_modification(directeur_simple_client, url, intitule="Détourné")
        information_voisine.refresh_from_db()
        assert information_voisine.intitule == "Allergie"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the medical information of another structure's child "
        "can be deleted by its id, even through the URL of one of the director's own families."
    ))
    @pytest.mark.parametrize("via_ma_famille", [False, True])
    def test_supprimer_une_information_medicale_interdit(self, directeur_simple_client, famille_bureau,
                                                         famille_voisine, information_voisine, via_ma_famille):
        famille, enfant = (famille_bureau[0], famille_bureau[2]) if via_ma_famille else famille_voisine
        directeur_simple_client.post(
            reverse("individu_informations_supprimer", args=[famille.pk, enfant.pk, information_voisine.pk]))
        assert type(information_voisine).objects.filter(pk=information_voisine.pk).exists()
