"""CRUD (POST) des écrans de paramétrage simples : création, modification, suppression."""

import datetime

import pytest
from core.models import (
    Assureur,
    Caisse,
    CategorieTarif,
    CategorieTravail,
    Ecole,
    Ferie,
    Groupe,
    Regime,
    TypeGroupeActivite,
    ModeleEmail,
    ModeReglement,
    NomTarif,
    Secteur,
    Structure,
    TypeCotisation,
    TypePiece,
    TypeQuotient,
    Vacance,
)
from django.urls import reverse
from tests.bureau.conftest import build_form_data
from tests.unit.factories import AdresseMailFactory


def assert_redirect(response):
    if response.status_code == 200 and response.context and "form" in response.context:
        pytest.fail("Form invalide : %s" % response.context["form"].errors.as_json())
    assert response.status_code in (302, 303), response.status_code


def post_ajouter(client, nom_url, args=(), **overrides):
    url = reverse(nom_url, args=args)
    form = client.get(url).context["form"]
    return client.post(url, build_form_data(form, **overrides))


# (préfixe d'url, modèle, champ identifiant, valeur création, valeur modification, autres champs)
SIMPLES = [
    ("secteurs", Secteur, "nom", "Secteur Nord", "Secteur Sud", {}),
    ("categories_travail", CategorieTravail, "nom", "Cadre", "Ouvrier", {}),
    ("ecoles", Ecole, "nom", "Ecole Jules Ferry", "Ecole Pasteur", {}),
    ("types_quotients", TypeQuotient, "nom", "QF CAF", "QF MSA", {}),
    ("regimes", Regime, "nom", "Régime général", "MSA", {}),
    ("assureurs", Assureur, "nom", "MAIF", "MACIF", {}),
    ("feries_fixes", Ferie, "nom", "Fête du travail", "Fête nationale", {"jour": 1, "mois": 5, "type": "fixe", "annee": 0}),
]


@pytest.mark.django_db
@pytest.mark.parametrize("prefixe,modele,champ,v1,v2,extra", SIMPLES, ids=[s[0] for s in SIMPLES])
class TestCrudSimple:
    def test_cycle_creer_modifier_supprimer(self, directeur_client, prefixe, modele, champ, v1, v2, extra):
        assert_redirect(post_ajouter(directeur_client, f"{prefixe}_ajouter", **{champ: v1}, **extra))
        obj = modele.objects.get(**{champ: v1})

        url = reverse(f"{prefixe}_modifier", args=[obj.pk])
        form = directeur_client.get(url).context["form"]
        data = build_form_data(form, **{champ: v2})
        data.update(extra)
        assert_redirect(directeur_client.post(url, data))
        obj.refresh_from_db()
        assert getattr(obj, champ) == v2
        assert modele.objects.count() == 1

        response = directeur_client.post(reverse(f"{prefixe}_supprimer", args=[obj.pk]))
        assert_redirect(response)
        assert not modele.objects.filter(pk=obj.pk).exists()

    def test_anonyme_ne_peut_pas_creer(self, client, prefixe, modele, champ, v1, v2, extra):
        response = client.post(reverse(f"{prefixe}_ajouter"), {champ: v1, **extra})
        assert response.status_code in (301, 302)
        assert modele.objects.count() == 0

    def test_nom_obligatoire(self, directeur_client, prefixe, modele, champ, v1, v2, extra):
        response = post_ajouter(directeur_client, f"{prefixe}_ajouter", **{champ: ""}, **extra)
        assert response.status_code == 200
        assert champ in response.context["form"].errors
        assert modele.objects.count() == 0


@pytest.mark.django_db
class TestVacances:
    def test_creation_et_dates_incoherentes(self, directeur_client):
        d = datetime.date(2999, 7, 1)
        r = post_ajouter(directeur_client, "vacances_ajouter", nom="Eté", annee=2999, date_debut=d.isoformat(), date_fin=datetime.date(2999, 8, 31).isoformat())
        assert_redirect(r)
        assert Vacance.objects.get(nom="Eté").date_fin == datetime.date(2999, 8, 31)

        r = post_ajouter(directeur_client, "vacances_ajouter", nom="Inversées", annee=2999, date_debut="2999-09-01", date_fin="2999-08-01")
        assert r.status_code == 200 and "date_fin" in r.context["form"].errors
        assert not Vacance.objects.filter(nom="Inversées").exists()


@pytest.mark.django_db
class TestTypesPieces:
    @pytest.mark.parametrize(
        "extra,attendu",
        [
            ({"validite_type": "ILLIMITEE"}, None),
            ({"validite_type": "DUREE", "validite_jours": 2, "validite_mois": 1, "validite_annees": 3}, "j2-m1-a3"),
            ({"validite_type": "DATE", "validite_date": "2999-01-31"}, "d2999-01-31"),
        ],
    )
    def test_duree_validite_encodee(self, directeur_client, structure, extra, attendu):
        r = post_ajouter(directeur_client, "types_pieces_ajouter", nom="Assurance", public="individu", structure=structure.pk, **extra)
        assert_redirect(r)
        assert TypePiece.objects.get(nom="Assurance").duree_validite == attendu

    @pytest.mark.parametrize(
        "extra,champ",
        [
            ({"validite_type": "DUREE", "validite_jours": 0}, "validite_type"),
            ({"validite_type": "DATE"}, "validite_date"),
        ],
    )
    def test_validite_incomplete_refusee(self, directeur_client, extra, champ):
        r = post_ajouter(directeur_client, "types_pieces_ajouter", nom="Assurance", public="individu", **extra)
        assert r.status_code == 200
        assert champ in r.context["form"].errors
        assert not TypePiece.objects.exists()

    def test_un_directeur_ne_cree_pas_de_piece_pour_tout_l_organisateur(self, directeur_client):
        r = post_ajouter(directeur_client, "types_pieces_ajouter", nom="Carte identité", public="individu", validite_type="ILLIMITEE", structure="")
        assert r.status_code == 200 and "structure" in r.context["form"].errors
        assert not TypePiece.objects.exists()

    def test_piece_organisateur_sans_structure(self, superutilisateur_client):
        assert_redirect(post_ajouter(superutilisateur_client, "types_pieces_ajouter", nom="Carte identité", public="individu", validite_type="ILLIMITEE", structure=""))
        assert TypePiece.objects.get(nom="Carte identité").structure is None


@pytest.mark.django_db
class TestTypesCotisations:
    def test_premier_type_devient_defaut(self, directeur_client, structure):
        r = post_ajouter(directeur_client, "types_cotisations_ajouter", nom="Adhésion", type="individu", structure=structure.pk)
        assert_redirect(r)
        assert TypeCotisation.objects.get(nom="Adhésion").defaut is True
        assert TypeCotisation.objects.get(nom="Adhésion").structure == structure


@pytest.mark.django_db
class TestGroupesActivite:
    def test_cycle_groupe_avec_limite(self, directeur_client, activite):
        a = activite.pk
        r = post_ajouter(directeur_client, "activites_groupes_ajouter", args=[a], activite=a, nom="Les petits", type_nbre_inscrits="OUI", nbre_inscrits_max=12)
        assert_redirect(r)
        assert r["Location"] == reverse("activites_groupes_liste", args=[a])
        groupe = Groupe.objects.get(nom="Les petits")
        assert (groupe.activite, groupe.nbre_inscrits_max, groupe.ordre) == (activite, 12, 1)

        url = reverse("activites_groupes_modifier", args=[a, groupe.pk])
        data = build_form_data(directeur_client.get(url).context["form"], nom="Les grands", type_nbre_inscrits="NON", nbre_inscrits_max=5, activite=a)
        assert_redirect(directeur_client.post(url, data))
        groupe.refresh_from_db()
        assert groupe.nom == "Les grands" and groupe.nbre_inscrits_max is None  # "NON" efface la limite

        assert_redirect(directeur_client.post(reverse("activites_groupes_supprimer", args=[a, groupe.pk])))
        assert not Groupe.objects.exists()

    def test_limite_sans_valeur_refusee(self, directeur_client, activite):
        r = post_ajouter(directeur_client, "activites_groupes_ajouter", args=[activite.pk], activite=activite.pk, nom="G", type_nbre_inscrits="OUI", nbre_inscrits_max="")
        assert r.status_code == 200 and "nbre_inscrits_max" in r.context["form"].errors
        assert not Groupe.objects.exists()

    def test_ordre_incremente(self, directeur_client, activite):
        for nom in ("A", "B"):
            assert_redirect(post_ajouter(directeur_client, "activites_groupes_ajouter", args=[activite.pk], activite=activite.pk, nom=nom, type_nbre_inscrits="NON"))
        assert list(Groupe.objects.order_by("ordre").values_list("nom", "ordre")) == [("A", 1), ("B", 2)]

    def test_suppression_bloquee_si_inscription(self, directeur_client, famille_bureau, activite):
        from core.models import Inscription

        groupe = Groupe.objects.create(activite=activite, nom="Occupé", ordre=1)
        _f, _t, enfant = famille_bureau
        Inscription.objects.filter(individu=enfant).update(groupe=groupe)
        directeur_client.post(reverse("activites_groupes_supprimer", args=[activite.pk, groupe.pk]))
        assert Groupe.objects.filter(pk=groupe.pk).exists()


@pytest.mark.django_db
class TestTarifsActivite:
    def test_nom_tarif_et_categorie(self, directeur_client, activite):
        a = activite.pk
        assert_redirect(post_ajouter(directeur_client, "activites_noms_tarifs_ajouter", args=[a], activite=a, nom="Plein tarif", visible="on"))
        assert NomTarif.objects.get(nom="Plein tarif").activite == activite
        assert_redirect(post_ajouter(directeur_client, "activites_categories_tarifs_ajouter", args=[a], activite=a, nom="Extérieurs"))
        cat = CategorieTarif.objects.get(nom="Extérieurs")
        assert cat.activite == activite
        assert_redirect(directeur_client.post(reverse("activites_categories_tarifs_supprimer", args=[a, cat.pk])))
        assert not CategorieTarif.objects.filter(pk=cat.pk).exists()


@pytest.mark.django_db
class TestActivites:
    def test_dupliquer_copie_groupes_et_tarifs(self, directeur_client, activite):
        Groupe.objects.create(activite=activite, nom="G1", ordre=1)
        NomTarif.objects.create(activite=activite, nom="NT")
        CategorieTarif.objects.create(activite=activite, nom="CT")
        r = directeur_client.post(reverse("activites_dupliquer", args=[activite.pk]))
        assert_redirect(r)
        copie = type(activite).objects.get(nom="Copie de %s" % activite.nom)
        assert copie.pk != activite.pk and copie.structure == activite.structure
        assert Groupe.objects.filter(activite=copie, nom="G1").exists()
        assert NomTarif.objects.filter(activite=copie, nom="NT").exists()
        assert CategorieTarif.objects.filter(activite=copie, nom="CT").exists()
        assert Groupe.objects.filter(activite=activite).count() == 1  # l'originale est intacte

    def test_supprimer_activite(self, directeur_client, activite):
        assert_redirect(directeur_client.post(reverse("activites_supprimer", args=[activite.pk])))
        assert not type(activite).objects_all.filter(pk=activite.pk).exists()

    def test_liste_limitee_aux_structures_de_l_utilisateur(self, directeur_client, activite):
        from tests.unit.factories import ActiviteFactory

        autre = ActiviteFactory(nom="Activité autre structure")
        r = directeur_client.get(reverse("activites_liste"))
        ids = [a.pk for a in r.context["object_list"]]
        assert activite.pk in ids and autre.pk not in ids

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: parametrage/views/activites_groupes.py:Onglet ne vérifie pas que l'activité appartient aux structures de l'utilisateur")
    def test_directeur_autre_structure_ne_peut_pas_creer_de_groupe(self, directeur_client, organisateur):
        from tests.unit.factories import ActiviteFactory

        activite = ActiviteFactory(nom="Activité autre structure")
        post_ajouter(directeur_client, "activites_groupes_ajouter", args=[activite.pk], activite=activite.pk, nom="Intrus", type_nbre_inscrits="NON")
        assert not Groupe.objects.filter(nom="Intrus").exists()


@pytest.mark.droits("structures_liste")
@pytest.mark.django_db
class TestStructures:
    def test_creation_associe_le_createur(self, directeur_client, directeur):
        adresse = AdresseMailFactory()
        r = post_ajouter(directeur_client, "structures_ajouter", nom="Nouvelle structure", adresse_exp=adresse.pk)
        assert_redirect(r)
        s = Structure.objects.get(nom="Nouvelle structure")
        assert s in directeur.structures.all() and s in directeur.structures_admin.all()

    def test_modifier(self, directeur_client, structure):
        url = reverse("structures_modifier", args=[structure.pk])
        data = build_form_data(directeur_client.get(url).context["form"], nom="Renommée", adresse_exp=AdresseMailFactory().pk)
        assert_redirect(directeur_client.post(url, data))
        structure.refresh_from_db()
        assert structure.nom == "Renommée"

    def test_suppression_protegee_si_activite(self, directeur_client, structure, activite):
        directeur_client.post(reverse("structures_supprimer", args=[structure.pk]))
        assert Structure.objects.filter(pk=structure.pk).exists()


@pytest.mark.django_db
class TestPermissions:
    @pytest.fixture
    def employe(self, client, organisateur):
        from tests.unit.factories import UtilisateurFactory

        user = UtilisateurFactory(username="employe", is_staff=False, is_superuser=False)
        client.force_login(user)
        return user

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason="BUG: core/views/base.py:test_func lit menu_code avant qu'il soit déduit de url_liste (get_context_data) : les pages CRUD sans menu_code explicite ne vérifient aucune permission")
    def test_sans_permission_acces_refuse_page_crud(self, client, employe):
        assert client.post(reverse("secteurs_ajouter"), {"nom": "X"}).status_code == 403
        assert Secteur.objects.count() == 0

    def test_onglets_activite_exigent_la_permission(self, client, employe, activite):
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType

        url = reverse("activites_groupes_liste", args=[activite.pk])
        assert client.get(url).status_code == 403
        employe.user_permissions.add(Permission.objects.get_or_create(codename="activites_liste", content_type=ContentType.objects.get_for_model(type(employe)), defaults={"name": "Liste des activités"})[0])
        employe = type(employe).objects.get(pk=employe.pk)  # purge le cache de permissions
        client.force_login(employe)
        assert client.get(url).status_code == 200

    def test_utilisateur_famille_refuse(self, client, organisateur):
        from tests.unit.factories import FamilleUtilisateurFactory

        client.force_login(FamilleUtilisateurFactory())
        assert client.get(reverse("secteurs_liste")).status_code in (302, 403)


@pytest.mark.droits("modes_reglements_liste")
@pytest.mark.django_db
class TestModesReglements:
    def test_cycle(self, directeur_client):
        r = post_ajouter(directeur_client, "modes_reglements_ajouter", label="Chèque", numero_piece="NUM", nbre_chiffres=7)
        assert_redirect(r)
        mode = ModeReglement.objects.get(label="Chèque")
        assert mode.numero_piece == "NUM"
        url = reverse("modes_reglements_modifier", args=[mode.pk])
        data = build_form_data(directeur_client.get(url).context["form"], label="Chèque vacances")
        assert_redirect(directeur_client.post(url, data))
        mode.refresh_from_db()
        assert mode.label == "Chèque vacances"
        assert_redirect(directeur_client.post(reverse("modes_reglements_supprimer", args=[mode.pk])))
        assert not ModeReglement.objects.exists()

    def test_label_obligatoire(self, directeur_client):
        r = post_ajouter(directeur_client, "modes_reglements_ajouter", label="")
        assert r.status_code == 200 and "label" in r.context["form"].errors


@pytest.mark.droits("modeles_emails_liste")
@pytest.mark.django_db
class TestModelesEmails:
    def post_modele(self, client, categorie="saisie_libre", **kw):
        url = reverse("modeles_emails_ajouter", args=[categorie])
        form = client.get(url).context["form"]
        data = build_form_data(form, **{"categorie": categorie, "objet": "Bonjour", "html": "<p>Texte</p>", **kw})
        return client.post(url, data)

    def test_creation_premier_modele_defaut_et_succes_url(self, directeur_client, structure):
        r = self.post_modele(directeur_client, nom="Relance", structure=structure.pk)
        assert_redirect(r)
        assert r["Location"] == reverse("modeles_emails_liste", args=["saisie_libre"])
        m = ModeleEmail.objects.get(nom="Relance")
        assert m.defaut and m.structure == structure and m.categorie == "saisie_libre"

    def test_nouveau_defaut_retire_l_ancien(self, directeur_client, structure):
        self.post_modele(directeur_client, nom="Premier", structure=structure.pk)
        assert_redirect(self.post_modele(directeur_client, nom="Second", structure=structure.pk, defaut="on"))
        assert ModeleEmail.objects.get(nom="Second").defaut
        assert not ModeleEmail.objects.get(nom="Premier").defaut

    def test_objet_obligatoire(self, directeur_client):
        r = self.post_modele(directeur_client, nom="Sans objet", objet="")
        assert r.status_code == 200 and "objet" in r.context["form"].errors
        assert not ModeleEmail.objects.exists()

    def test_dupliquer_et_supprimer(self, directeur_client, structure):
        m = ModeleEmail.objects.create(nom="Orig", categorie="saisie_libre", objet="o", html="<p>h</p>", structure=structure)
        assert_redirect(directeur_client.post(reverse("modeles_emails_dupliquer", args=["saisie_libre", m.pk])))
        copie = ModeleEmail.objects.get(nom="Copie de Orig")
        assert copie.html == "<p>h</p>" and copie.pk != m.pk
        assert_redirect(directeur_client.post(reverse("modeles_emails_supprimer", args=["saisie_libre", copie.pk])))
        assert ModeleEmail.objects.filter(pk=m.pk).exists() and not ModeleEmail.objects.filter(pk=copie.pk).exists()

    def test_liste_scopee_par_structure(self, directeur_client, structure):
        from tests.unit.factories import StructureFactory

        ModeleEmail.objects.create(nom="Mien", categorie="saisie_libre", objet="o", html="h", structure=structure)
        ModeleEmail.objects.create(nom="Global", categorie="saisie_libre", objet="o", html="h", structure=None)
        ModeleEmail.objects.create(nom="Autre", categorie="saisie_libre", objet="o", html="h", structure=StructureFactory())
        noms = {m.nom for m in directeur_client.get(reverse("modeles_emails_liste", args=["saisie_libre"])).context["object_list"]}
        assert noms == {"Mien", "Global"}


@pytest.mark.django_db
class TestCaissesEtGroupesActivites:
    def test_caisse_liee_a_un_regime_protege_le_regime(self, directeur_client):
        regime = Regime.objects.create(nom="Général")
        assert_redirect(post_ajouter(directeur_client, "caisses_ajouter", nom="CAF 75", regime=regime.pk))
        caisse = Caisse.objects.get(nom="CAF 75")
        assert caisse.regime == regime
        directeur_client.post(reverse("regimes_supprimer", args=[regime.pk]))
        assert Regime.objects.filter(pk=regime.pk).exists()  # PROTECT
        assert_redirect(directeur_client.post(reverse("caisses_supprimer", args=[caisse.pk])))
        assert_redirect(directeur_client.post(reverse("regimes_supprimer", args=[regime.pk])))
        assert not Regime.objects.exists()

    def test_caisse_sans_regime_refusee(self, directeur_client):
        r = post_ajouter(directeur_client, "caisses_ajouter", nom="CAF", regime="")
        assert r.status_code == 200 and "regime" in r.context["form"].errors
        assert not Caisse.objects.exists()

    def test_type_groupe_activites_rattache_a_une_structure(self, directeur_client, structure):
        assert_redirect(post_ajouter(directeur_client, "types_groupes_activites_ajouter", nom="Sport", structure=structure.pk))
        assert TypeGroupeActivite.objects.get(nom="Sport").structure == structure
