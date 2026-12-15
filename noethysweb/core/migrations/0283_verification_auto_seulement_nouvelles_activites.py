# -*- coding: utf-8 -*-
#  Les campagnes automatiques ne concernent que les activités créées à partir de maintenant.
#
#  Activite.verification_auto vaut True par défaut, ce qui convient aux activités à venir.
#  Mais appliqué aux activités déjà en base, le premier passage de la tâche écrirait d'un
#  seul coup à toutes les familles de tous les séjours commençant dans les semaines
#  suivantes. On bascule donc l'existant en manuel : chaque directeur active sa campagne
#  quand il le décide, en cochant la case sur la fiche de son activité.

from django.db import migrations


def passer_existant_en_manuel(apps, schema_editor):
    Activite = apps.get_model("core", "Activite")
    Activite.objects.update(verification_auto=False)


def retablir(apps, schema_editor):
    Activite = apps.get_model("core", "Activite")
    Activite.objects.update(verification_auto=True)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0282_affecter_permission_verification_fiches"),
    ]

    operations = [
        migrations.RunPython(passer_existant_en_manuel, retablir),
    ]
