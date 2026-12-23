# -*- coding: utf-8 -*-
#  Création et affectation de la permission de la bibliothèque de questions standards.
#
#  La migration 0277 ne fait qu'AlterModelOptions : elle déclare la permission dans le
#  modèle, mais ne crée pas la ligne en base (cf. 0259, 0261, 0263 et 0275). On la crée ici.
#
#  La bibliothèque est commune à toutes les structures, donc réservée au staff : la vue le
#  contrôle aussi via test_func_page() et l'entrée de menu est en staff_only. L'insertion
#  depuis un questionnaire ou un formulaire ne demande pas cette permission, seulement
#  celle de l'écran d'où elle est lancée.

from django.db import migrations

PERMISSION = ("questions_standards_liste", "Individus | Bibliothèque de questions standards")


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
        ("core", "0277_questions_standards"),
    ]

    operations = [
        migrations.RunPython(affecter, retirer),
    ]
