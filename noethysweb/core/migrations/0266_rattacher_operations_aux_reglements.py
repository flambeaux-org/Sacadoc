# -*- coding: utf-8 -*-
#  Rattache les opérations de trésorerie existantes à leur règlement.
#
#  Jusqu'ici le lien n'existait que par convention : l'opération créée depuis un règlement
#  portait l'ID de ce règlement dans num_piece (cf. fiche_famille/views/famille_reglements.py
#  et portail/views/attente_paiement.py). On matérialise ce lien pour pouvoir verrouiller
#  l'opération et pour que la suppression du règlement emporte la sienne.
#
#  Le rattachement est volontairement prudent : seules les recettes dont le num_piece
#  désigne un règlement du même compte et du même montant sont reliées. Les numéros de
#  pièce saisis à la main (1, 2, 54...) peuvent entrer en collision avec un ID de
#  règlement, d'où ces deux garde-fous.

from django.db import migrations


def rattacher(apps, schema_editor):
    ComptaOperation = apps.get_model("core", "ComptaOperation")
    Reglement = apps.get_model("core", "Reglement")

    candidates = ComptaOperation.objects.filter(type="credit", reglement__isnull=True).exclude(num_piece=None).exclude(num_piece="")
    identifiants = {}
    for operation in candidates:
        if (operation.num_piece or "").isdigit():
            identifiants.setdefault(int(operation.num_piece), []).append(operation)
    if not identifiants:
        return

    reglements = Reglement.objects.filter(pk__in=identifiants).in_bulk()
    for idreglement, operations in identifiants.items():
        reglement = reglements.get(idreglement)
        if not reglement:
            continue
        for operation in operations:
            if operation.compte_id == reglement.compte_id and operation.montant == reglement.montant:
                operation.reglement_id = idreglement
                operation.save(update_fields=["reglement"])


def detacher(apps, schema_editor):
    ComptaOperation = apps.get_model("core", "ComptaOperation")
    ComptaOperation.objects.filter(reglement__isnull=False).update(reglement=None)


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0265_operation_liee_au_reglement"),
    ]

    operations = [
        migrations.RunPython(rattacher, detacher),
    ]
