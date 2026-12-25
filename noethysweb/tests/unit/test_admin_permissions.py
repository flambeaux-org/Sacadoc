import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from core.models import Utilisateur


@pytest.fixture
def permission(db):
    return Permission.objects.create(
        codename="test_permission",
        name="Test | Une permission",
        content_type=ContentType.objects.get_for_model(Utilisateur),
    )


def test_liste_permissions_admin(client, admin_user, permission):
    django_perm = Permission.objects.create(
        codename="test_can", name="Can test", content_type=permission.content_type
    )
    client.force_login(admin_user)
    response = client.get(reverse("admin:auth_permission_changelist"), {"q": "test"})

    assert response.status_code == 200
    permissions = list(response.context["cl"].result_list)
    assert permission in permissions
    assert django_perm not in permissions
    html = response.content.decode()
    assert f'<td class="field-id">{permission.pk}</td>' in html
    assert permission.name in html
    assert permission.codename in html


def test_permissions_admin_lecture_seule(client, admin_user, permission):
    client.force_login(admin_user)
    args = [permission.pk]

    assert client.get(reverse("admin:auth_permission_add")).status_code == 403
    assert client.post(reverse("admin:auth_permission_delete", args=args)).status_code == 403
    assert client.post(reverse("admin:auth_permission_change", args=args), {"name": "x"}).status_code == 403
