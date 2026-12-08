# -*- coding: utf-8 -*-
#  Pré-coche « espèces » sur les modes de règlement et les comptes dont le nom ne laisse
#  aucun doute, pour que le contrôle soit opérationnel sans ressaisie.
#
#  C'est une simple amorce basée sur le libellé : à relire dans les écrans de paramétrage.
#  Aucun décochage n'est fait, et la migration inverse ne touche à rien de ce qui aurait
#  été coché à la main entre-temps.

from django.db import migrations
from django.db.models import Q

MOTS_MODES = ["espèce", "especes", "espece", "liquide", "numéraire", "numeraire"]
MOTS_COMPTES = ["caisse", "espèce", "espece"]


def detecter(apps, schema_editor):
    ModeReglement = apps.get_model("core", "ModeReglement")
    CompteBancaire = apps.get_model("core", "CompteBancaire")

    condition_modes = Q(pk__in=[])
    for mot in MOTS_MODES:
        condition_modes |= Q(label__icontains=mot)
    ModeReglement.objects.filter(condition_modes).update(especes=True)

    condition_comptes = Q(pk__in=[])
    for mot in MOTS_COMPTES:
        condition_comptes |= Q(nom__icontains=mot)
    CompteBancaire.objects.filter(condition_comptes).update(especes=True)


def annuler(apps, schema_editor):
    # Le champ disparaît avec la migration précédente : rien à défaire ici
    pass


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0267_comptes_et_modes_especes"),
    ]

    operations = [
        migrations.RunPython(detecter, annuler),
    ]
