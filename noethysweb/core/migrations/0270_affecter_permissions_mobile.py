# -*- coding: utf-8 -*-
#  Création et affectation des permissions de l'espace mobile.
#
#  La migration 0269 ne fait qu'AlterModelOptions : elle déclare les permissions dans le
#  modèle sans créer les lignes en base (cf. 0259, 0261, 0263 et 0267).
#
#  L'espace mobile ne donne accès à rien de nouveau : ce sont les mêmes écrans que sur
#  ordinateur, autrement présentés. Chaque permission mobile est donc accordée à qui
#  détient déjà son équivalent bureau, et à personne d'autre.

from django.db import migrations
from django.db.models import Q

# (permission mobile, libellé, permission bureau équivalente)
PERMISSIONS = [
    ("mobile_accueil", "Mobile | Ouvrir l'espace mobile", None),
    ("mobile_justificatifs", "Mobile | Photographier des justificatifs", "operations_tresorerie_liste"),
    ("mobile_operation_ajouter", "Mobile | Saisir une dépense ou une recette", "operations_tresorerie_liste"),
    ("mobile_article_ajouter", "Mobile | Écrire un article", "articles_liste"),
    ("mobile_album_ajouter", "Mobile | Publier des photos", "albums_liste"),
]


def affecter(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Utilisateur = apps.get_model("core", "Utilisateur")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.get_for_model(Utilisateur)
    creees = {}
    for codename, label, _reference in PERMISSIONS:
        creees[codename], _ = Permission.objects.get_or_create(
            codename=codename, content_type=ct, defaults={"name": label})

    beneficiaires = set()
    for codename, _label, reference in PERMISSIONS:
        if not reference:
            continue
        permission_bureau = Permission.objects.filter(codename=reference, content_type=ct).first()
        if not permission_bureau:
            continue
        utilisateurs = Utilisateur.objects.filter(is_active=True, categorie="utilisateur").filter(
            Q(user_permissions=permission_bureau) | Q(groups__permissions=permission_bureau)).distinct()
        for utilisateur in utilisateurs:
            utilisateur.user_permissions.add(creees[codename])
            beneficiaires.add(utilisateur.pk)

    # L'accueil mobile n'a de sens que pour qui dispose d'au moins une des actions
    for utilisateur in Utilisateur.objects.filter(pk__in=beneficiaires):
        utilisateur.user_permissions.add(creees["mobile_accueil"])


def retirer(apps, schema_editor):
    Permission = apps.get_model("auth", "Permission")
    Group = apps.get_model("auth", "Group")
    Utilisateur = apps.get_model("core", "Utilisateur")
    ContentType = apps.get_model("contenttypes", "ContentType")

    ct = ContentType.objects.get_for_model(Utilisateur)
    for codename, _label, _reference in PERMISSIONS:
        permission = Permission.objects.filter(codename=codename, content_type=ct).first()
        if not permission:
            continue
        for groupe in Group.objects.filter(permissions=permission):
            groupe.permissions.remove(permission)
        for utilisateur in Utilisateur.objects.filter(user_permissions=permission):
            utilisateur.user_permissions.remove(permission)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0269_permissions_mobile"),
    ]

    operations = [
        migrations.RunPython(affecter, retirer),
    ]
