# -*- coding: utf-8 -*-
#  Création et affectation de la permission du paramétrage des vérifications de fiches.
#
#  La migration 0281 ne fait qu'AlterModelOptions : elle déclare la permission dans le
#  modèle, mais ne crée pas la ligne en base (cf. 0259, 0261, 0263, 0275 et 0278).
#
#  La règle vaut pour tout le site, donc le paramétrage est réservé au staff. L'écran des
#  demandes de vérification reste accessible aux directeurs avec leur permission existante.

from django.db import migrations

PERMISSION = ("verification_fiches_parametres", "Paramétrage | Demandes de vérification des fiches")


def affecter(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Utilisateur = apps.get_model("core", "Utilisateur")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.get_for_model(Utilisateur)
    codename, label = PERMISSION
    permission, _ = Permission.objects.get_or_create(
        codename=codename, content_type=ct, defaults={"name": label})

    for utilisateur in Utilisateur.objects.filter(is_active=True, categorie="utilisateur", is_staff=True):
        utilisateur.user_permissions.add(permission)


def retirer(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    Utilisateur = apps.get_model("core", "Utilisateur")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.get_for_model(Utilisateur)
    permission = Permission.objects.filter(codename=PERMISSION[0], content_type=ct).first()
    if not permission:
        return
    for groupe in Group.objects.filter(permissions=permission):
        groupe.permissions.remove(permission)
    for utilisateur in Utilisateur.objects.filter(user_permissions=permission):
        utilisateur.user_permissions.remove(permission)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0281_permission_verification_fiches"),
    ]

    operations = [
        migrations.RunPython(affecter, retirer),
    ]
