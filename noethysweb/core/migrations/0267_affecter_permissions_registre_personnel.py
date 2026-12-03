# -*- coding: utf-8 -*-
#  Création et affectation des permissions du registre du personnel.
#
#  La migration 0265 ne fait qu'AlterModelOptions : elle déclare les permissions dans le
#  modèle, mais ne crée pas les lignes en base (cf. 0259, 0261 et 0263). On les crée ici.
#
#  Le registre lui-même est donné à tous les utilisateurs actifs : chaque directeur de camp
#  doit pouvoir remplir le registre de son activité. Le paramétrage (listes et barème) est
#  commun à toutes les structures, donc réservé au staff — les vues le contrôlent aussi via
#  test_func_page(), et les entrées de menu sont en staff_only.

from django.db import migrations

PERMISSION_REGISTRE = ("registre_personnel", "Individus | Remplir le registre du personnel d'une activité")
PERMISSIONS_PARAMETRAGE = [
    ("registre_personnel_fonctions_liste", "Individus | Fonctions dans l'équipe"),
    ("registre_personnel_qualifications_liste", "Individus | Qualifications"),
    ("baremes_urssaf_liste", "Individus | Barèmes URSSAF"),
]
TOUTES = [PERMISSION_REGISTRE] + PERMISSIONS_PARAMETRAGE


def affecter(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Utilisateur = apps.get_model("core", "Utilisateur")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.get_for_model(Utilisateur)
    permissions = {}
    for codename, label in TOUTES:
        permissions[codename], _ = Permission.objects.get_or_create(
            codename=codename, content_type=ct, defaults={"name": label})

    # Le registre : tous les comptes de type "utilisateur" encore actifs
    for utilisateur in Utilisateur.objects.filter(is_active=True, categorie="utilisateur"):
        utilisateur.user_permissions.add(permissions[PERMISSION_REGISTRE[0]])

    # Le paramétrage : le staff seulement
    permissions_parametrage = [permissions[codename] for codename, _label in PERMISSIONS_PARAMETRAGE]
    for utilisateur in Utilisateur.objects.filter(is_active=True, categorie="utilisateur", is_staff=True):
        utilisateur.user_permissions.add(*permissions_parametrage)


def retirer(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    Utilisateur = apps.get_model("core", "Utilisateur")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.get_for_model(Utilisateur)
    for codename, _label in TOUTES:
        permission = Permission.objects.filter(codename=codename, content_type=ct).first()
        if not permission:
            continue
        for groupe in Group.objects.filter(permissions=permission):
            groupe.permissions.remove(permission)
        for utilisateur in Utilisateur.objects.filter(user_permissions=permission):
            utilisateur.user_permissions.remove(permission)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0266_registre_personnel_donnees_defaut"),
    ]

    operations = [
        migrations.RunPython(affecter, retirer),
    ]
