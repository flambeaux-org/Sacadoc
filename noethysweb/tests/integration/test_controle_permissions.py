"""Contrôle central des permissions (CustomView.test_func).

Les pages CRUD (ajouter, modifier, supprimer...) n'ont pas de menu_code : il n'était déduit de
url_liste qu'après le contrôle, donc aucun droit n'était vérifié et tout compte du bureau pouvait
créer, modifier ou supprimer. La permission de la liste est désormais exigée quand elle existe.
"""

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from core.models import Utilisateur
from core.views.base import Get_permissions_possibles
from tests.unit.factories import StructureFactory, UtilisateurFactory


def utilisateur(*permissions, superuser=False):
    user = UtilisateurFactory(is_staff=True, is_superuser=superuser)
    user.structures.add(StructureFactory())
    content_type = ContentType.objects.get_for_model(Utilisateur)
    for codename in permissions:
        # --nomigrations : aucune Permission n'existe en base, on crée celle de la page
        permission, _ = Permission.objects.get_or_create(codename=codename, content_type=content_type, defaults={"name": codename})
        user.user_permissions.add(permission)
    return user


def test_permissions_possibles_contient_les_listes_du_menu():
    assert {"modes_reglements_liste", "activites_liste", "famille_resume"} <= Get_permissions_possibles()
    # Liste retirée du menu dans ce fork : pas de permission définie
    assert "secteurs_liste" not in Get_permissions_possibles()


@pytest.mark.django_db
def test_page_crud_refusee_sans_la_permission_de_sa_liste(client):
    client.force_login(utilisateur())
    assert client.get(reverse("modes_reglements_ajouter")).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("permissions,superuser", [(["modes_reglements_liste"], False), ([], True)])
def test_page_crud_autorisee_avec_la_permission(client, permissions, superuser):
    client.force_login(utilisateur(*permissions, superuser=superuser))
    assert client.get(reverse("modes_reglements_ajouter")).status_code == 200


@pytest.mark.django_db
def test_suppression_refusee_sans_permission_et_sans_effet(client):
    from core.models import ModeReglement
    mode = ModeReglement.objects.create(label="Chèque")
    client.force_login(utilisateur())
    assert client.post(reverse("modes_reglements_supprimer", args=[mode.pk])).status_code == 403
    assert ModeReglement.objects.filter(pk=mode.pk).exists()


@pytest.mark.django_db
def test_page_d_une_liste_retiree_du_menu_inchangee(client):
    # Pas de permission définie pour secteurs_liste : l'accès reste celui d'avant (compte du bureau)
    client.force_login(utilisateur())
    assert client.get(reverse("secteurs_ajouter")).status_code == 200
