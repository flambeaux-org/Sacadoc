"""Widget Select_avec_commandes_advanced : la vue AJAX importait n'importe quel module du POST
et supprimait n'importe quel objet par pk (ex. une famille et toutes ses données en cascade).
"""

import pytest

from core.models import ComptaCompteComptable, CompteBancaire, Famille, ModeReglement
from tests.unit.factories import FamilleFactory, StructureFactory, UtilisateurFactory

URL = "/utilisateur/core/select_avec_commandes_advanced"


def directeur(structure, staff=False):
    user = UtilisateurFactory(is_staff=staff, is_superuser=False)
    user.structures.add(structure)
    return user


def poster(client, user, **donnees):
    client.force_login(user)
    return client.post(URL, donnees, HTTP_X_REQUESTED_WITH="XMLHttpRequest")


@pytest.fixture
def structure(db):
    return StructureFactory()


@pytest.mark.django_db
def test_module_hors_liste_refuse_sans_supprimer(client, structure):
    famille = FamilleFactory()
    response = poster(client, directeur(structure), module_form="fiche_famille.forms.famille_divers", action="supprimer", pk=famille.pk)
    assert response.status_code == 403
    assert Famille.objects.filter(pk=famille.pk).exists()


@pytest.mark.django_db
def test_suppression_dans_une_autre_structure_refusee(client, structure):
    compte = CompteBancaire.objects.create(nom="Compte autre", structure=StructureFactory())
    response = poster(client, directeur(structure), module_form="parametrage.forms.comptes_bancaires", action="supprimer", pk=compte.pk)
    assert response.status_code == 403
    assert CompteBancaire.objects.filter(pk=compte.pk).exists()


@pytest.mark.django_db
def test_lecture_dans_une_autre_structure_refusee(client, structure):
    compte = CompteBancaire.objects.create(nom="Compte autre", structure=StructureFactory())
    response = poster(client, directeur(structure), module_form="parametrage.forms.comptes_bancaires", action="modifier", pk=compte.pk)
    assert response.status_code == 403


@pytest.mark.django_db
def test_suppression_dans_sa_structure(client, structure):
    compte = CompteBancaire.objects.create(nom="Compte", structure=structure)
    response = poster(client, directeur(structure), module_form="parametrage.forms.comptes_bancaires", action="supprimer", pk=compte.pk)
    assert response.status_code == 200
    assert not CompteBancaire.objects.filter(pk=compte.pk).exists()


@pytest.mark.django_db
@pytest.mark.parametrize("staff,attendu", [(False, 403), (True, 200)])
def test_objet_commun_reserve_au_staff(client, structure, staff, attendu):
    commun = ModeReglement.objects.create(label="Espèces")
    response = poster(client, directeur(structure, staff=staff), module_form="parametrage.forms.modes_reglements", action="supprimer", pk=commun.pk, champ_nom="label")
    assert response.status_code == attendu
    assert ModeReglement.objects.filter(pk=commun.pk).exists() is (attendu == 403)


@pytest.mark.django_db
def test_creation_dans_une_autre_structure_refusee(client, structure):
    autre = StructureFactory()
    # FormulaireBase limite déjà le champ structure ; la vue revérifie avant save (filet de sécurité)
    response = poster(client, directeur(structure), module_form="parametrage.forms.comptes_bancaires", action="valider",
                      nom="Compte autre", structure=autre.pk)
    assert response.status_code in (401, 403)
    assert not CompteBancaire.objects.filter(nom="Compte autre").exists()


@pytest.mark.django_db
def test_creation_dans_sa_structure(client, structure):
    response = poster(client, directeur(structure), module_form="parametrage.forms.modes_reglements", action="valider",
                      label="Chèque", structure=structure.pk, champ_nom="label")
    assert response.status_code == 200, response.content
    assert ModeReglement.objects.filter(label="Chèque", structure=structure).exists()


@pytest.mark.django_db
def test_compte_comptable_reste_modifiable_par_un_directeur(client, structure):
    # Modèle sans champ structure : configuration globale, modifiable comme avant le correctif
    compte = ComptaCompteComptable.objects.create(nom="Compte 6064")
    response = poster(client, directeur(structure), module_form="parametrage.forms.comptes_comptables", action="modifier", pk=compte.pk)
    assert response.status_code == 200


@pytest.mark.django_db
def test_champ_nom_hors_modele_refuse(client, structure):
    compte = CompteBancaire.objects.create(nom="Compte", structure=structure)
    response = poster(client, directeur(structure), module_form="parametrage.forms.comptes_bancaires", action="supprimer",
                      pk=compte.pk, champ_nom="delete")
    assert response.status_code == 403
    assert CompteBancaire.objects.filter(pk=compte.pk).exists()
