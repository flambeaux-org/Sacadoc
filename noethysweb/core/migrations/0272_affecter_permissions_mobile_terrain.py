# -*- coding: utf-8 -*-
#  Création et affectation des permissions mobiles « sur le terrain ».
#
#  Comme en 0270 : la migration précédente ne fait qu'AlterModelOptions, les lignes en
#  base sont créées ici. Chaque permission mobile est donnée à qui détient déjà son
#  équivalent sur ordinateur — l'espace mobile n'ouvre aucun accès nouveau.

from django.db import migrations
from django.db.models import Q

# (permission mobile, libellé, permissions bureau équivalentes)
PERMISSIONS = [
    ("mobile_presence", "Mobile | Pointer les présences", ["registre_presence"]),
    ("mobile_individus", "Mobile | Fiches et infos médicales",
     ["informations_liste", "edition_renseignements"]),
]


def affecter(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Utilisateur = apps.get_model("core", "Utilisateur")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.get_for_model(Utilisateur)
    accueil = Permission.objects.filter(codename="mobile_accueil", content_type=ct).first()

    for codename, label, references in PERMISSIONS:
        permission, _ = Permission.objects.get_or_create(
            codename=codename, content_type=ct, defaults={"name": label})
        conditions = Q(pk__in=[])
        for reference in references:
            permission_bureau = Permission.objects.filter(codename=reference, content_type=ct).first()
            if permission_bureau:
                conditions |= Q(user_permissions=permission_bureau) | Q(groups__permissions=permission_bureau)
        utilisateurs = Utilisateur.objects.filter(
            is_active=True, categorie="utilisateur").filter(conditions).distinct()
        for utilisateur in utilisateurs:
            utilisateur.user_permissions.add(permission)
            # Sans l'accueil, l'onglet Mobile resterait invisible
            if accueil:
                utilisateur.user_permissions.add(accueil)


def retirer(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    Utilisateur = apps.get_model("core", "Utilisateur")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.get_for_model(Utilisateur)
    for codename, _label, _references in PERMISSIONS:
        permission = Permission.objects.filter(codename=codename, content_type=ct).first()
        if not permission:
            continue
        for groupe in Group.objects.filter(permissions=permission):
            groupe.permissions.remove(permission)
        for utilisateur in Utilisateur.objects.filter(user_permissions=permission):
            utilisateur.user_permissions.remove(permission)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0271_permissions_mobile_terrain"),
    ]

    operations = [
        migrations.RunPython(affecter, retirer),
    ]
