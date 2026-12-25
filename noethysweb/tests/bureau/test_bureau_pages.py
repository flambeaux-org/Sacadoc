"""Smoke + access-control tests for every bureau (director) page outside the fiches.

Routes are discovered from the root URLconf, so a new page of parametrage, individus, outils,
consommations, collaborateurs, comptabilite, cotisations, facturation, reglements, locations,
aide, core is covered automatically. fiche_famille / fiche_individu (test_bureau_fiches_pages)
and portail are excluded.

Three families of checks:
- routes without kwargs: superuser 200, directors 200 on the pages of their groups, anonymous -> login,
  portail account and staff without permission refused;
- routes with a ``pk``: one object is built by introspecting the model, then GET modifier/supprimer;
- secure_ajax endpoints: 400 without XHR, 403 for anonymous and portail accounts.
"""

import pytest
from datatableview.exceptions import ColumnError
from django.urls import NoReverseMatch, URLResolver, get_resolver, reverse
from tests.bureau.conftest import AJAX
from tests.bureau.groupes import COMPTA, DIRECTEURS
from tests.unit.factories import UtilisateurFactory

EXCLUDED_APPS = {"portail", "fiche_famille", "fiche_individu"}


def _walk(patterns, prefix=""):
    for p in patterns:
        if isinstance(p, URLResolver):
            yield from _walk(p.url_patterns, prefix + str(p.pattern))
        else:
            yield prefix + str(p.pattern), p


def _app(callback):
    """Top-level package of the view; unwraps secure_ajax (its closure holds the real view)."""
    if getattr(callback, "__qualname__", "").startswith("secure_ajax."):
        callback = callback.__closure__[0].cell_contents
    return getattr(callback, "__module__", "").split(".")[0], callback


def _discover():
    """(name, kwargs names, view class or None, is_ajax, menu_code override) for every bureau route."""
    routes = []
    for route, p in _walk(get_resolver().url_patterns):
        if not route.startswith("utilisateur/") or not p.name:
            continue
        app, real = _app(p.callback)
        if app in EXCLUDED_APPS or app == "django":
            continue
        routes.append(
            (
                p.name,
                frozenset(p.pattern.converters),
                getattr(real, "view_class", None),
                real is not p.callback,
                getattr(real, "view_initkwargs", {}).get("menu_code"),
            )
        )
    return routes


ROUTES = _discover()
SANS_ARGS = sorted({n for n, kw, _vc, ajax, _m in ROUTES if not kw and not ajax})
AJAX_ROUTES = sorted({n for n, _kw, _vc, ajax, _m in ROUTES if ajax})
VIEW_CLASS = {n: vc for n, _kw, vc, _a, _m in ROUTES}
MENU_CODE = {n: m or getattr(vc, "menu_code", None) for n, _kw, vc, _a, m in ROUTES}

# Pages that legitimately do not answer 200 to a bare GET.
REDIRECTIONS = {
    "cotisations_toc", "locations_toc", "consommations_toc", "collaborateurs_toc",  # empty menus -> accueil
    "liste_attente_traitement_automatique",  # runs the job then goes back to the waiting list
    "mobile_presence",  # sans registre de présence pour la structure -> accueil mobile
}
# Need a query-string / session / filesystem the test does not have; covered elsewhere or not testable.
IGNORES = {
    "login_as",  # needs a session_id and switches the current user
    "rechercher",  # needs ?q=
    "inscriptions_ajouter",  # needs ?idindividu=
    "pieces_telecharger_plusieurs",  # POST only
    "sauvegarde_creer",  # shells out to dbbackup, needs a real DB file
}
REFUS_403 = {"liste_attente_traitement_automatique"}  # raises PermissionDenied instead of redirecting
PUBLIC = {"connexion", "deconnexion"}  # reachable while anonymous
# Not wrapped in secure_ajax / login: answers anyone (see test_get_calendrier_exige_une_connexion).
SANS_AUTH = {"ajax_get_calendrier"}

BUGS = {
    "modeles_prestations_ajouter": (
        NoReverseMatch,
        "BUG: parametrage/forms/modeles_prestations.py:117 renders {% url 'ajax_get_categories_tarifs' %}, "
        "a url name that exists nowhere: the page crashes on GET.",
    ),
    "modeles_prestations_modifier": (
        NoReverseMatch,
        "BUG: parametrage/forms/modeles_prestations.py:117 renders {% url 'ajax_get_categories_tarifs' %}, "
        "a url name that exists nowhere: the page crashes on GET.",
    ),
    "factures_modifier": (
        ColumnError,
        "BUG: facturation/views/factures_modifier.py:89 lists the column 'modelimp\"' (stray quote): "
        "the datatable cannot be rendered.",
    ),
    "demande_approbation_liste": (
        AttributeError,
        "BUG: individus/views/demande_approbation.py:61 reads activite.date_fin.year but "
        "Activite.date_fin is nullable (null=True): crash as soon as an activity has no end date.",
    ),
    "suivi_administratif_liste": (
        AttributeError,
        "BUG: individus/views/suivi_administratif.py:170 reads act.date_fin.year but "
        "Activite.date_fin is nullable (null=True): crash as soon as an activity has no end date.",
    ),
}


def _avec_bugs(names):
    return [
        pytest.param(n, marks=pytest.mark.xfail(strict=True, raises=BUGS[n][0], reason=BUGS[n][1]))
        if n in BUGS
        else n
        for n in names
    ]


@pytest.fixture(autouse=True)
def pas_de_reseau(monkeypatch):
    """accueil / outils.update ask GitHub for the latest version: never hit the network."""
    import requests
    from outils.utils import utils_update

    def _offline(*args, **kwargs):
        raise requests.exceptions.ConnectionError("offline")

    monkeypatch.setattr(utils_update.requests, "get", _offline)


@pytest.fixture
def staff_sans_droits(db, organisateur, structure):
    user = UtilisateurFactory(username="sans_droits", is_staff=False, is_superuser=False)
    user.structures.add(structure)
    return user


@pytest.mark.django_db
class TestPagesSuperuser:
    @pytest.mark.parametrize("name", _avec_bugs([n for n in SANS_ARGS if n not in IGNORES]))
    def test_get(self, superutilisateur_client, famille_bureau, name):
        response = superutilisateur_client.get(reverse(name))
        if name in REDIRECTIONS:
            assert response.status_code == 302, name
            assert response["Location"].startswith("/utilisateur/"), name
        else:
            assert response.status_code == 200, name

    def test_accueil_survit_a_une_reponse_github_invalide(self, superutilisateur_client, monkeypatch):
        """A 404 from raw.githubusercontent.com must not take the home page down."""
        from outils.utils import utils_update

        class Reponse:
            status_code = 404
            text = "404: Not Found"

        monkeypatch.setattr(utils_update.requests, "get", lambda *a, **k: Reponse())
        assert superutilisateur_client.get(reverse("accueil")).status_code == 200

    def test_decouverte_non_vide(self):
        """Guard against the discovery silently finding nothing."""
        assert len(SANS_ARGS) > 300
        assert len(AJAX_ROUTES) > 150


def _pages_du_groupe(codes):
    """Pages without argument given by the permissions of a group (menu_code, or url_liste for the CRUD pages)."""
    return [n for n in SANS_ARGS if n not in IGNORES
            and (MENU_CODE[n] or getattr(VIEW_CLASS[n], "url_liste", None)) in codes]


@pytest.mark.django_db
class TestPagesDirecteur:
    @pytest.mark.parametrize("name", _avec_bugs(_pages_du_groupe(DIRECTEURS)))
    def test_pages_du_groupe_directeurs(self, directeur_client, famille_bureau, name):
        assert directeur_client.get(reverse(name)).status_code == 200

    @pytest.mark.parametrize("name", _avec_bugs(_pages_du_groupe(COMPTA)))
    def test_pages_du_groupe_compta(self, directeur_client, compta, famille_bureau, name):
        assert directeur_client.get(reverse(name)).status_code == 200


@pytest.mark.django_db
class TestAccesRefuse:
    @pytest.mark.parametrize("name", [n for n in SANS_ARGS if n not in IGNORES | PUBLIC | SANS_AUTH])
    def test_anonyme_redirige_vers_connexion(self, client, name):
        response = client.get(reverse(name))
        if name in REFUS_403:
            assert response.status_code == 403, name
        else:
            assert response.status_code == 302, name
            assert "connexion" in response["Location"] or "login" in response["Location"], name

    @pytest.mark.parametrize("name", [n for n in SANS_ARGS if n not in IGNORES | PUBLIC | SANS_AUTH])
    def test_compte_famille_refuse(self, client, famille_bureau, name):
        famille, _t, _e = famille_bureau
        client.force_login(famille.utilisateur)
        response = client.get(reverse(name))
        assert response.status_code in (302, 403), name
        if response.status_code == 302:  # login redirect, never the page
            assert "connexion" in response["Location"] or "login" in response["Location"], name

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="BUG: parametrage/urls.py:683 ajax_get_calendrier is not wrapped in secure_ajax; the "
        "vacances / jours feries JSON is served to anonymous visitors.",
    )
    def test_get_calendrier_exige_une_connexion(self, client):
        assert client.get(reverse("ajax_get_calendrier")).status_code in (302, 403)

    def test_pages_avec_menu_code_exigent_la_permission(self, client, staff_sans_droits):
        """Views declaring a menu_code answer 403 to a staff account without core.<menu_code>."""
        client.force_login(staff_sans_droits)
        verifies = 0
        for name in SANS_ARGS:
            code = MENU_CODE[name]
            if name in IGNORES or not code or code == "accueil" or code.endswith("_toc"):
                continue
            response = client.get(reverse(name))
            assert response.status_code == 403, "%s (menu_code=%s) -> %s" % (name, code, response.status_code)
            verifies += 1
        assert verifies > 20

    @pytest.mark.xfail(
        strict=True,
        raises=AssertionError,
        reason="BUG: core/views/base.py CustomView.test_func only checks has_perm() when menu_code is set; "
        "CRUD pages leave it empty and the url_liste fallback sits in an unreachable branch, so any "
        "staff account opens parametrage lists/forms without the permission.",
    )
    def test_staff_sans_permission_refuse_sur_pages_crud(self, client, staff_sans_droits):
        client.force_login(staff_sans_droits)
        ouvertes = [
            n
            for n in SANS_ARGS
            if n not in IGNORES
            and n not in BUGS
            and not MENU_CODE[n]
            and VIEW_CLASS[n] is not None
            and n.endswith(("_liste", "_ajouter"))
            and client.get(reverse(n)).status_code == 200
        ]
        assert not ouvertes, "%d pages open without permission, e.g. %s" % (len(ouvertes), ouvertes[:5])


@pytest.mark.django_db
class TestSecureAjax:
    """All the secure_ajax endpoints of the bureau apps refuse non-XHR, anonymous and portail callers."""

    @staticmethod
    def _url(name):
        kwargs = {k: 1 for k in next(kw for n, kw, _vc, _a, _m in ROUTES if n == name)}
        return reverse(name, kwargs=kwargs)

    @pytest.mark.parametrize("name", AJAX_ROUTES)
    def test_requete_non_ajax_rejetee(self, directeur_client, name):
        assert directeur_client.get(self._url(name)).status_code == 400

    @pytest.mark.parametrize("name", AJAX_ROUTES)
    def test_anonyme_rejete(self, client, name):
        assert client.get(self._url(name), **AJAX).status_code == 403

    @pytest.mark.parametrize("name", AJAX_ROUTES)
    def test_compte_famille_rejete(self, client, famille_bureau, name):
        client.force_login(famille_bureau[0].utilisateur)
        assert client.get(self._url(name), **AJAX).status_code == 403
