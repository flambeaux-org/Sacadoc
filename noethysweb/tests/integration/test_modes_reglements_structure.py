"""Modes de règlement rattachés à une structure.

Un mode sans structure est un standard commun à toutes, réservé au staff. Un mode rattaché
à une structure n'est proposé qu'à ses utilisateurs. Les modes créés avant ce champ ont
structure = NULL, donc restent des standards communs et personne ne perd d'accès.
"""

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.test import RequestFactory
from django.urls import reverse

from core.models import ModeReglement, Utilisateur
from parametrage.forms.modes_reglements import Formulaire
from tests.unit.factories import StructureFactory, UtilisateurFactory


@pytest.fixture
def structure(db):
    return StructureFactory()


@pytest.fixture
def autre_structure(db):
    return StructureFactory()


def utilisateur(structure, staff=False):
    user = UtilisateurFactory(is_staff=staff, is_superuser=False)
    user.structures.add(structure)
    content_type = ContentType.objects.get_for_model(Utilisateur)
    # --nomigrations : aucune Permission n'existe en base, on crée celle de la page
    permission, _ = Permission.objects.get_or_create(
        codename="modes_reglements_liste", content_type=content_type,
        defaults={"name": "modes_reglements_liste"})
    user.user_permissions.add(permission)
    return user


def mode(label, structure=None):
    return ModeReglement.objects.create(label=label, structure=structure)


def requete(user):
    request = RequestFactory().get("/")
    request.user = user
    return request


# --- Visibilité des modes --------------------------------------------------------------

@pytest.mark.django_db
def test_get_accessibles_retourne_les_communs_et_les_siens(structure, autre_structure):
    commun = mode("Espèces")
    sien = mode("Chèques vacances CAMP1", structure=structure)
    etranger = mode("Virement autre asso", structure=autre_structure)

    accessibles = list(ModeReglement.Get_accessibles(utilisateur(structure)))

    assert commun in accessibles and sien in accessibles
    assert etranger not in accessibles


@pytest.mark.django_db
def test_un_mode_existant_sans_structure_reste_visible(structure):
    # Les modes antérieurs à la migration ont structure = NULL
    ancien = mode("Chèque")
    assert ancien.structure is None
    assert ancien in ModeReglement.Get_accessibles(utilisateur(structure))


# --- Paramétrage -----------------------------------------------------------------------

@pytest.mark.django_db
def test_la_liste_montre_les_communs_et_ceux_de_la_structure(client, structure, autre_structure):
    mode("Espèces")
    mode("Chèques vacances", structure=structure)
    mode("Invisible", structure=autre_structure)
    client.force_login(utilisateur(structure))

    corps = client.get(reverse("modes_reglements_liste")).content.decode()

    assert "Invisible" not in corps


@pytest.mark.django_db
def test_le_staff_peut_modifier_un_mode_commun(client, structure):
    commun = mode("Espèces")
    client.force_login(utilisateur(structure, staff=True))

    assert client.get(reverse("modes_reglements_modifier", kwargs={"pk": commun.pk})).status_code == 200


@pytest.mark.django_db
def test_un_non_staff_ne_peut_pas_modifier_un_mode_commun(client, structure):
    # Modifier un standard impacterait toutes les structures
    commun = mode("Espèces")
    client.force_login(utilisateur(structure))

    assert client.get(reverse("modes_reglements_modifier", kwargs={"pk": commun.pk})).status_code == 404


@pytest.mark.django_db
def test_un_non_staff_peut_modifier_le_mode_de_sa_structure(client, structure):
    sien = mode("Chèques vacances", structure=structure)
    client.force_login(utilisateur(structure))

    assert client.get(reverse("modes_reglements_modifier", kwargs={"pk": sien.pk})).status_code == 200


@pytest.mark.django_db
def test_un_non_staff_ne_peut_pas_modifier_le_mode_d_une_autre_structure(client, structure, autre_structure):
    etranger = mode("Virement autre asso", structure=autre_structure)
    client.force_login(utilisateur(structure))

    assert client.get(reverse("modes_reglements_modifier", kwargs={"pk": etranger.pk})).status_code == 404


@pytest.mark.django_db
def test_un_non_staff_ne_peut_pas_supprimer_un_mode_commun(client, structure):
    commun = mode("Espèces")
    client.force_login(utilisateur(structure))

    assert client.get(reverse("modes_reglements_supprimer", kwargs={"pk": commun.pk})).status_code == 404


# --- Formulaire de saisie --------------------------------------------------------------

@pytest.mark.django_db
def test_le_staff_peut_laisser_la_structure_vide(structure):
    form = Formulaire(request=requete(utilisateur(structure, staff=True)))

    assert form.fields["structure"].required is False
    assert form.fields["structure"].empty_label == "Toutes les structures"


@pytest.mark.django_db
def test_un_non_staff_doit_choisir_une_structure(structure):
    form = Formulaire(request=requete(utilisateur(structure)))

    assert form.fields["structure"].required is True
    assert form.fields["structure"].empty_label is None
    assert form.fields["structure"].initial == structure


@pytest.mark.django_db
def test_creation_d_un_mode_commun_par_le_staff(client, structure):
    client.force_login(utilisateur(structure, staff=True))

    reponse = client.post(reverse("modes_reglements_ajouter"),
                          {"label": "Espèces", "type_comptable": "caisse", "frais_arrondi": "centimesup"})

    assert reponse.status_code == 302
    assert ModeReglement.objects.get(label="Espèces").structure is None


@pytest.mark.django_db
def test_creation_sans_structure_refusee_hors_staff(client, structure):
    client.force_login(utilisateur(structure))

    reponse = client.post(reverse("modes_reglements_ajouter"),
                          {"label": "Espèces", "type_comptable": "caisse", "frais_arrondi": "centimesup"})

    assert reponse.status_code == 200
    assert "structure" in reponse.context["form"].errors
    assert not ModeReglement.objects.exists()


# --- Listes déroulantes de saisie d'un règlement ---------------------------------------

@pytest.mark.django_db
def test_le_formulaire_de_remboursement_filtre_les_modes(structure, autre_structure):
    from fiche_famille.forms.famille_remboursement import Formulaire as FormulaireRemboursement
    from tests.unit.factories import FamilleFactory

    commun = mode("Espèces")
    etranger = mode("Virement autre asso", structure=autre_structure)
    famille = FamilleFactory()

    form = FormulaireRemboursement(request=requete(utilisateur(structure)), idfamille=famille.pk)

    modes = list(form.fields["mode"].queryset)
    assert commun in modes and etranger not in modes


@pytest.mark.django_db
def test_le_formulaire_de_reglement_filtre_les_modes(structure, autre_structure):
    from core.models import Payeur
    from fiche_famille.forms.famille_reglements import Formulaire as FormulaireReglement
    from tests.unit.factories import FamilleFactory

    commun = mode("Espèces")
    sien = mode("Chèques vacances", structure=structure)
    etranger = mode("Virement autre asso", structure=autre_structure)
    famille = FamilleFactory()
    # Le formulaire charge le payeur « parent », une ligne de référence d'identifiant 3
    Payeur.objects.get_or_create(idpayeur=3, defaults={"nom": "Parent", "famille": famille})

    form = FormulaireReglement(request=requete(utilisateur(structure)), idfamille=famille.pk)

    modes = list(form.fields["mode"].queryset)
    assert commun in modes and sien in modes and etranger not in modes


@pytest.mark.django_db
def test_le_formulaire_de_regularisation_d_avances_filtre_les_modes(structure, autre_structure):
    from comptabilite.forms.avances_regul import Formulaire as FormulaireRegul

    commun = mode("Espèces")
    etranger = mode("Virement autre asso", structure=autre_structure)

    form = FormulaireRegul(request=requete(utilisateur(structure)))

    modes = list(form.fields["mode_id"].queryset)
    assert commun in modes and etranger not in modes


@pytest.mark.django_db
def test_le_formulaire_de_solde_des_impayes_filtre_les_modes(structure, autre_structure):
    from facturation.forms.solder_impayes import Formulaire as FormulaireSolder

    commun = mode("Espèces")
    etranger = mode("Virement autre asso", structure=autre_structure)

    form = FormulaireSolder(request=requete(utilisateur(structure)))

    modes = list(form.fields["mode"].queryset)
    assert commun in modes and etranger not in modes
