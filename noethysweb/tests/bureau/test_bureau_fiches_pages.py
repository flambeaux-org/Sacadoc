"""Smoke + access-control tests for every GET page of the fiche famille and fiche individu.

Routes are discovered from fiche_famille.urls / fiche_individu.urls so a new onglet
is covered automatically. Only routes whose kwargs can be filled from the fixture
family (idfamille / idindividu) are exercised here; routes needing another object
(pk, idfacture...) are covered by the CRUD test modules.
"""

import datetime
import json

import pytest
from core.models import (
    Assurance,
    Assureur,
    CompteBancaire,
    ContactUrgence,
    Cotisation,
    Ecole,
    Facture,
    Individu,
    Medecin,
    ModeleDocument,
    ModeleImpression,
    ModeReglement,
    Note,
    Payeur,
    Prestation,
    Quotient,
    Rattachement,
    Reglement,
    Scolarite,
    TypeCotisation,
    TypeDeduction,
    TypeQuotient,
    TypeVaccin,
    UniteCotisation,
    Vaccin,
)
from django.urls import reverse
from fiche_famille import urls as famille_urls
from fiche_famille.utils.utils_famille import LISTE_ONGLETS as ONGLETS_FAMILLE
from fiche_individu import urls as individu_urls
from fiche_individu.utils.utils_individu import LISTE_ONGLETS as ONGLETS_INDIVIDU
from tests.bureau.conftest import AJAX, build_form_data
from tests.bureau.groupes import DIRECTEURS
from tests.unit.factories import (
    ActiviteFactory,
    IndividuFactory,
    InscriptionFactory,
    RattachementFactory,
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
        user = UtilisateurFactory(username="sans_droits", is_staff=False, is_superuser=False)
        client.force_login(user)
        assert client.get(reverse("famille_liste")).status_code == 403
        assert client.get(reverse("individu_liste")).status_code == 403


# Tabs hidden from the directors: (url, takes an idindividu)
ONGLETS_SANS_DROIT = [
    (onglet["url"], avec_individu)
    for prefixe, onglets, avec_individu in (("famille", ONGLETS_FAMILLE, False), ("individu", ONGLETS_INDIVIDU, True))
    for onglet in onglets if "%s_%s" % (prefixe, onglet["code"]) not in DIRECTEURS
]


@pytest.mark.django_db
class TestOnglets:
    @pytest.mark.parametrize("name", ["famille_resume", pytest.param("individu_resume", marks=pytest.mark.xfail(
        strict=True, raises=AssertionError, reason=(
            "À CONFIRMER: individu.Onglet lists every tab without checking its permission, unlike the fiche famille: "
            "Allergies and Traitements are shown to the directors."
        )))])
    def test_onglets_sans_droit_masques(self, directeur_client, famille_bureau, name):
        famille, _t, enfant = famille_bureau
        response = directeur_client.get(_url(name, famille, enfant if name == "individu_resume" else None))
        proposes = {onglet["url"] for onglet in response.context["liste_onglets"]}
        assert name in proposes and not proposes & {url for url, _i in ONGLETS_SANS_DROIT}

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: the tabs without permission are only hidden: every tab has menu_code='individus_toc', which "
        "CustomView does not check, so the page opens by its URL."
    ))
    @pytest.mark.parametrize("name, avec_individu", ONGLETS_SANS_DROIT)
    def test_onglet_sans_droit_inaccessible_par_url(self, directeur_client, famille_bureau, name, avec_individu):
        famille, _t, enfant = famille_bureau
        assert directeur_client.get(_url(name, famille, enfant if avec_individu else None)).status_code == 403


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

# (route, takes an idindividu): every page of the two fiches, so a new onglet is covered too
PAGES_PERIMETRE = [(name, False) for name in ROUTES_FAMILLE] + [(name, True) for name in ROUTES_INDIVIDU]


def _ouvrir_fiche(client, name, avec_individu, famille, individu):
    if name == "famille_reglements_ajouter":
        Payeur.objects.create(pk=3, famille=famille, nom="Payeur")  # hard-coded id, see BUGS
    return client.get(_url(name, famille, individu if avec_individu else None))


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


DEBUT, FIN = datetime.date(2026, 1, 1), datetime.date(2026, 12, 31)

# Delete route -> creates the record of another structure's family
FICHES_SUPPRIMABLES = {
    "famille_notes_supprimer": lambda famille, individu: Note.objects.create(
        famille=famille, texte="Note", date_parution=DEBUT),
    "famille_quotients_supprimer": lambda famille, individu: Quotient.objects.create(
        famille=famille, date_debut=DEBUT, date_fin=FIN, quotient=500,
        type_quotient=TypeQuotient.objects.create(nom="CAF")),
    "famille_prestations_supprimer": lambda famille, individu: Prestation.objects.create(
        famille=famille, individu=individu, activite=individu.inscription_set.get().activite, date=DEBUT,
        label="Séjour", categorie="consommation", montant_initial=100, montant=100),
    "individu_notes_supprimer": lambda famille, individu: Note.objects.create(
        individu=individu, texte="Note", date_parution=DEBUT),
    "individu_contacts_supprimer": lambda famille, individu: ContactUrgence.objects.create(
        famille=famille, individu=individu, nom="Contact", prenom="Paul"),
    "individu_vaccinations_supprimer": lambda famille, individu: Vaccin.objects.create(
        individu=individu, date=DEBUT, type_vaccin=TypeVaccin.objects.create(nom="DTP")),
    "individu_assurances_supprimer": lambda famille, individu: Assurance.objects.create(
        famille=famille, individu=individu, date_debut=DEBUT, assureur=Assureur.objects.create(nom="Assureur")),
    "individu_scolarite_supprimer": lambda famille, individu: Scolarite.objects.create(
        individu=individu, date_debut=DEBUT, date_fin=FIN, ecole=Ecole.objects.create(nom="Ecole")),
}


@pytest.mark.django_db
class TestPerimetre:
    @pytest.mark.parametrize("name, avec_individu", PAGES_PERIMETRE + [("individu_medical_telecharger_pdf", True)])
    def test_fiche_de_ma_structure_accessible(self, directeur_client, famille_bureau, name, avec_individu):
        famille, _t, enfant = famille_bureau
        response = _ouvrir_fiche(directeur_client, name, avec_individu, famille, enfant)
        assert response.status_code == 200

    def test_liste_familles(self, directeur, famille_bureau, famille_voisine):
        from fiche_famille.views.famille import Liste

        assert list(_queryset_liste(Liste, directeur)) == [famille_bureau[0]]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): individu_liste is not filtered, it shows the "
        "individuals (with addresses and phone numbers) of every structure."
    ))
    def test_liste_individus(self, directeur, famille_bureau, famille_voisine):
        from fiche_individu.views.individu import Liste

        familles = {rattachement.famille for rattachement in _queryset_liste(Liste, directeur)}
        assert familles == {famille_bureau[0]}

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the family and individual pages load the record "
        "from the URL id alone, so another structure's family opens by its URL."
    ))
    @pytest.mark.parametrize("name, avec_individu", PAGES_PERIMETRE)
    def test_fiche_d_une_autre_structure_interdite(self, directeur_client, famille_voisine, name, avec_individu):
        response = _ouvrir_fiche(directeur_client, name, avec_individu, *famille_voisine)
        assert response.status_code in (403, 404)

    def test_pdf_medical_d_une_autre_structure_interdit(self, directeur_client, famille_voisine):
        url = _url("individu_medical_telecharger_pdf", *famille_voisine)
        assert directeur_client.get(url).status_code == 403

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): another structure's family can be edited by its URL."
    ))
    def test_modifier_une_famille_d_une_autre_structure_interdit(self, directeur_client, famille_voisine):
        famille, _e = famille_voisine
        _tenter_modification(directeur_client, _url("famille_divers_modifier", famille), memo="Détourné")
        famille.refresh_from_db()
        assert famille.memo != "Détourné"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): another structure's individual can be edited by its URL."
    ))
    def test_modifier_un_individu_d_une_autre_structure_interdit(self, directeur_client, famille_voisine):
        famille, enfant = famille_voisine
        _tenter_modification(directeur_client, _url("individu_identite_modifier", famille, enfant),
                             prenom="Détourné")
        enfant.refresh_from_db()
        assert enfant.prenom != "Détourné"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the medical information of another structure's child "
        "can be edited by its id, even through the URL of one of the director's own families."
    ))
    @pytest.mark.parametrize("via_ma_famille", [False, True])
    def test_modifier_une_information_medicale_interdit(self, directeur_client, famille_bureau,
                                                        famille_voisine, information_voisine, via_ma_famille):
        famille, enfant = (famille_bureau[0], famille_bureau[2]) if via_ma_famille else famille_voisine
        url = reverse("individu_informations_modifier", args=[famille.pk, enfant.pk, information_voisine.pk])
        _tenter_modification(directeur_client, url, intitule="Détourné")
        information_voisine.refresh_from_db()
        assert information_voisine.intitule == "Allergie"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the medical information of another structure's child "
        "can be deleted by its id, even through the URL of one of the director's own families."
    ))
    @pytest.mark.parametrize("via_ma_famille", [False, True])
    def test_supprimer_une_information_medicale_interdit(self, directeur_client, famille_bureau,
                                                         famille_voisine, information_voisine, via_ma_famille):
        famille, enfant = (famille_bureau[0], famille_bureau[2]) if via_ma_famille else famille_voisine
        directeur_client.post(
            reverse("individu_informations_supprimer", args=[famille.pk, enfant.pk, information_voisine.pk]))
        assert type(information_voisine).objects.filter(pk=information_voisine.pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): any record of another structure's family can be deleted "
        "by its id, even through the URL of one of the director's own families."
    ))
    @pytest.mark.parametrize("via_ma_famille", [False, True])
    @pytest.mark.parametrize("name", FICHES_SUPPRIMABLES)
    def test_supprimer_une_donnee_d_une_autre_structure_interdit(self, directeur_client, famille_bureau,
                                                                 famille_voisine, name, via_ma_famille):
        objet = FICHES_SUPPRIMABLES[name](*famille_voisine)
        famille, enfant = (famille_bureau[0], famille_bureau[2]) if via_ma_famille else famille_voisine
        ids = [famille.pk, enfant.pk] if name.startswith("individu_") else [famille.pk]
        directeur_client.post(reverse(name, args=ids + [objet.pk]))
        assert type(objet).objects.filter(pk=objet.pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): a member of another structure's family can be deleted "
        "or detached by URL."
    ))
    @pytest.mark.parametrize("name", ["individu_supprimer", "individu_detacher"])
    def test_retirer_un_membre_d_une_autre_structure_interdit(self, directeur_client, famille_voisine, name):
        famille, _e = famille_voisine
        # Not enrolled anywhere: an enrolment alone would already block the deletion
        frere = RattachementFactory(individu=IndividuFactory(nom="Enfant", prenom="Second"), famille=famille,
                                    categorie=2)
        directeur_client.post(reverse(name, args=[famille.pk, frere.individu_id]))
        assert Rattachement.objects.filter(pk=frere.pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the portal login of another structure's family can be "
        "changed by URL, which gives access to its portal account."
    ))
    def test_modifier_le_compte_portail_d_une_autre_structure_interdit(self, directeur_client,
                                                                       famille_voisine):
        famille, _e = famille_voisine
        _tenter_modification(directeur_client, _url("famille_portail_modifier", famille),
                             internet_identifiant="detourne", internet_mdp="Detourne-2026")
        famille.refresh_from_db()
        assert famille.internet_identifiant != "detourne"


@pytest.mark.django_db
class TestPerimetreAjax:
    """AJAX actions receive the record id in the POST data: they must check it too."""

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the posted idrattachement is trusted, so the members "
        "of another structure's family can be changed."
    ))
    @pytest.mark.parametrize("name, donnees", [
        ("ajax_definir_titulaire", {}),
        ("ajax_changer_categorie", {"categorie": 3}),
    ])
    def test_rattachement(self, directeur_client, famille_voisine, name, donnees):
        famille, enfant = famille_voisine
        rattachement = Rattachement.objects.get(famille=famille, individu=enfant)
        avant = (rattachement.titulaire, rattachement.categorie)
        directeur_client.post(reverse(name), {"idrattachement": rattachement.pk, **donnees}, **AJAX)
        rattachement.refresh_from_db()
        assert (rattachement.titulaire, rattachement.categorie) == avant

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the posted ids are trusted, so the payers of another "
        "structure's family can be added, renamed or deleted."
    ))
    @pytest.mark.parametrize("action", ["ajouter", "modifier", "supprimer"])
    def test_payeur(self, directeur_client, famille_voisine, action):
        famille, _e = famille_voisine
        payeur = Payeur.objects.create(famille=famille, nom="Payeur")
        directeur_client.post(reverse("ajax_modifier_payeur"), {
            "action": action, "id": payeur.pk, "valeur": "Détourné",
            "donnees_extra": json.dumps({"idfamille": famille.pk})}, **AJAX)
        assert list(Payeur.objects.filter(famille=famille).values_list("nom", flat=True)) == ["Payeur"]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the posted idindividu is trusted, so the doctor of "
        "another structure's child can be changed or removed."
    ))
    @pytest.mark.parametrize("name", ["ajax_select_medecin", "ajax_deselect_medecin"])
    def test_medecin(self, directeur_client, famille_voisine, name):
        _f, enfant = famille_voisine
        medecin, autre = Medecin.objects.create(nom="Actuel"), Medecin.objects.create(nom="Autre")
        Individu.objects.filter(pk=enfant.pk).update(medecin=medecin)
        directeur_client.post(reverse(name), {"idindividu": enfant.pk, "medecin": autre.pk}, **AJAX)
        enfant.refresh_from_db()
        assert enfant.medecin == medecin

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the posted idfamille is trusted, so the prestations "
        "without activity of another structure's family are shown."
    ))
    def test_ventilation(self, directeur_client, famille_voisine):
        famille, _e = famille_voisine
        Prestation.objects.create(famille=famille, date=DEBUT, label="Don confidentiel", categorie="autre",
                                  montant_initial=100, montant=100)
        response = directeur_client.post(reverse("ajax_get_ventilation"),
                                                {"idfamille": famille.pk, "idreglement": 0}, **AJAX)
        assert "Don confidentiel" not in response.content.decode()


@pytest.fixture
def documents_generes(monkeypatch):
    """Ids sent to the PDF generators of the family file."""
    from cotisations.utils.utils_cotisations import Cotisations
    from facturation.utils.utils_facturation import Facturation
    from fiche_famille.views import reglement_recu

    ids = []

    def facture(self, liste_factures=(), **kwargs):
        ids.extend(liste_factures)
        return False

    def cotisation(self, liste_cotisations=(), **kwargs):
        ids.extend(liste_cotisations)
        return {"champs": {pk: {} for pk in liste_cotisations}, "nom_fichier": "adhesion.pdf"}

    def recu(donnees):
        ids.append(donnees["idreglement"])
        return {"nom_fichier": "recu.pdf"}

    monkeypatch.setattr(Facturation, "Impression", facture)
    monkeypatch.setattr(Cotisations, "Impression", cotisation)
    monkeypatch.setattr(reglement_recu, "Generer_recu", recu)
    return ids


def _facture(famille, individu):
    ModeleImpression.objects.create(categorie="facture", nom="Standard", options="{}")
    return Facture.objects.create(famille=famille, numero=1, date_edition=DEBUT, date_debut=DEBUT, date_fin=FIN,
                                  total=100, solde=100, modelimp="Standard")


def _reglement(famille, individu):
    return Reglement.objects.create(
        famille=famille, date=DEBUT, montant=100, payeur=Payeur.objects.create(famille=famille, nom="Payeur"),
        mode=ModeReglement.objects.create(label="Espèces"), compte=CompteBancaire.objects.create(nom="Compte"),
        modelimp=ModeleImpression.objects.create(categorie="reglement", nom="Reçu", options="{}"))


def _cotisation(famille, individu):
    type_cotisation = TypeCotisation.objects.create(nom="Adhésion", type="famille")
    return Cotisation.objects.create(
        famille=famille, type_cotisation=type_cotisation, date_debut=DEBUT, date_fin=FIN,
        unite_cotisation=UniteCotisation.objects.create(type_cotisation=type_cotisation, nom="Année",
                                                        date_debut=DEBUT, date_fin=FIN))


# Route -> (creates the record, POST data)
IMPRESSIONS = {
    "ajax_facture_impression_pdf": (_facture, lambda pk: {
        "idfacture": pk, "form_modele_document": "{}", "form_parametres": "{}"}),
    "ajax_recu_impression_pdf": (_reglement, lambda pk: {
        "idreglement": pk, "idmodele_impression": 0, "date_edition": "2026-01-01", "numero": 1, "modele": 1}),
    "ajax_cotisation_impression_pdf": (_cotisation, lambda pk: {
        "idcotisation": pk, "form_modele": json.dumps({"modele": ModeleDocument.objects.create(
            nom="Carte", categorie="cotisation", largeur=210, hauteur=297, objets="[]").pk})}),
}


@pytest.mark.django_db
class TestPerimetreDocuments:
    """Documents of the family file, printed from the id posted by the page."""

    def _imprimer(self, client, name, famille, individu):
        creer, donnees = IMPRESSIONS[name]
        objet = creer(famille, individu)
        client.post(reverse(name), {"idfamille": famille.pk, **donnees(objet.pk)}, **AJAX)
        return objet.pk

    @pytest.mark.parametrize("name", IMPRESSIONS)
    def test_imprimer_pour_ma_structure(self, directeur_client, famille_bureau, documents_generes, name):
        pk = self._imprimer(directeur_client, name, famille_bureau[0], famille_bureau[2])
        assert documents_generes == [pk]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the posted id is trusted, so the documents of another "
        "structure's family can be printed."
    ))
    @pytest.mark.parametrize("name", IMPRESSIONS)
    def test_imprimer_pour_une_autre_structure_interdit(self, directeur_client, famille_voisine, documents_generes,
                                                        name):
        self._imprimer(directeur_client, name, *famille_voisine)
        assert documents_generes == []


@pytest.mark.django_db
class TestPerimetrePrestations:
    def _prestation_rapide(self, client, famille):
        return client.post(reverse("ajax_prestation_rapide"), {"idfamille": famille.pk, "action": "form"},
                           **AJAX).status_code

    def test_prestation_rapide(self, directeur_client, famille_bureau):
        assert self._prestation_rapide(directeur_client, famille_bureau[0]) == 200

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the code announces that the user must have access to "
        "the family, but only checks that it exists."
    ))
    def test_prestation_rapide_d_une_autre_structure_interdite(self, directeur_client, famille_voisine):
        assert self._prestation_rapide(directeur_client, famille_voisine[0]) in (401, 403, 404)

    def _creer_type_deduction(self, client, structure):
        client.post(reverse("ajouter_type_deduction"), {"nom_type_deduction": "Bourse", "structure": structure.pk},
                    **AJAX)
        return TypeDeduction.objects.filter(structure=structure).exists()

    def test_type_de_deduction_de_ma_structure(self, directeur_client, structure):
        assert self._creer_type_deduction(directeur_client, structure)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the posted structure is trusted, so a deduction type "
        "can be added to another structure."
    ))
    def test_type_de_deduction_d_une_autre_structure_interdit(self, directeur_client):
        assert not self._creer_type_deduction(directeur_client, StructureFactory())
