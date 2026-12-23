"""Catégories proposées au paramétrage d'un budget.

Les catégories cochées « Compte lié à l'organisateur » étaient écartées de l'écran de
paramétrage, alors que le Suivi du budget affiche bien leur réalisé. On voyait donc
l'argent passer sur une catégorie sans pouvoir lui donner un montant budgété — ce qui a
conduit à recréer les mêmes catégories en double, sans la case.
"""

import pytest
from django.test import RequestFactory

from core.models import ComptaCategorie
from parametrage.forms.budgets import CategorieForm
from tests.unit.factories import StructureFactory, UtilisateurFactory


@pytest.fixture
def structure(db):
    return StructureFactory()


@pytest.fixture
def utilisateur(structure):
    user = UtilisateurFactory()
    user.structures.add(structure)
    return user


def formulaire(utilisateur):
    requete = RequestFactory().get("/")
    requete.user = utilisateur
    return CategorieForm(request=requete)


def categorie(nom, orga=False, structure=None, type_operation="debit"):
    return ComptaCategorie.objects.create(nom=nom, type=type_operation, orga=orga, structure=structure)


@pytest.mark.django_db
def test_une_categorie_liee_a_l_organisateur_est_proposee(utilisateur):
    liee = categorie("Frais admin Mouvement - forfait", orga=True)

    assert liee in formulaire(utilisateur).fields["categorie"].queryset


@pytest.mark.django_db
def test_une_categorie_sans_structure_est_proposee(utilisateur):
    commune = categorie("Alimentation", structure=None)

    assert commune in formulaire(utilisateur).fields["categorie"].queryset


@pytest.mark.django_db
def test_une_categorie_d_une_autre_structure_reste_ecartee(utilisateur):
    etrangere = categorie("Évènements régionaux", structure=StructureFactory())

    assert etrangere not in formulaire(utilisateur).fields["categorie"].queryset


@pytest.mark.django_db
def test_le_perimetre_est_le_meme_que_celui_du_suivi_du_budget(utilisateur, structure):
    """Le suivi retient les catégories visibles avec bilan=True, sans regarder orga."""
    from django.db.models import Q

    categorie("Frais admin Mouvement - forfait", orga=True)
    categorie("Alimentation")
    categorie("Hors bilan", orga=True).__class__.objects.filter(nom="Hors bilan").update(bilan=False)

    condition = Q(structure__in=utilisateur.structures.all()) | Q(structure__isnull=True)
    suivi = set(ComptaCategorie.objects.filter(condition, bilan=True).values_list("pk", flat=True))
    parametrage = set(formulaire(utilisateur).fields["categorie"].queryset
                      .filter(bilan=True).values_list("pk", flat=True))

    assert suivi == parametrage
