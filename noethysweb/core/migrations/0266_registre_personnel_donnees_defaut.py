# -*- coding: utf-8 -*-
#  Fonctions, qualifications et barème URSSAF par défaut du registre du personnel.
#
#  Les fonctions et qualifications reprennent les listes de l'onglet du classeur Excel
#  "modèle registre". Les assiettes forfaitaires et le barème reprennent l'onglet
#  "Cotisations Sociales" du classeur "Budget - v1 - 2026".

from django.db import migrations

# (nom, assiette hebdomadaire en SMIC horaires, assiette journalière en SMIC horaires)
# 0 = le forfait ne s'applique pas à cette fonction.
FONCTIONS = [
    ("Directeur", "25.00", "0.00"),
    ("Directeur Adjoint", "17.50", "0.00"),
    ("Econome", "17.50", "0.00"),
    ("Assistant sanitaire", "7.50", "1.50"),
    ("Animateur", "5.00", "1.00"),
    # Le classeur range le personnel technique dans la rubrique Animateur
    ("Cuisinier", "5.00", "1.00"),
]

# (code, libellé, catégorie, diplômé, stagiaire)
QUALIFICATIONS = [
    ("AD", "diplômé", "animation", True, False),
    ("A1", "ayant suivi une session de formation", "animation", False, True),
    ("A2", "ayant déjà suivi un stage pratique", "animation", False, True),
    ("A3", "ayant suivi une session d'approfondissement", "animation", False, True),
    ("AP", "en cours de stage pratique", "animation", False, True),
    ("A", "sans formation", "animation", False, False),
    ("DD", "diplômé", "direction", True, False),
    ("D1", "ayant suivi une session de formation", "direction", False, True),
    ("D12", "ayant suivi une session de formation et un stage pratique", "direction", False, True),
    ("D123", "1 session formation, 1 stage pratique, 1 session perf", "direction", False, True),
    ("D1234", "en cours de 2e stage pratique", "direction", False, True),
    ("secourisme", "Secourisme", "complementaire", False, False),
    ("baignade", "Baignade", "complementaire", False, False),
]

# Taux du classeur : régime local (Bas-Rhin, Haut-Rhin, Moselle), risque 55.2EC
BAREME = {
    "annee": 2025,
    "smic_horaire": "11.8800",
    "taux_accident_travail": "2.1400",
    "taux_deplafonne": "12.7700",
    "taux_plafonne": "8.5500",
    "taux_formation": "1.5660",
}


def creer(apps, schema_editor):
    Fonction = apps.get_model("core", "RegistrePersonnelFonction")
    Qualification = apps.get_model("core", "RegistrePersonnelQualification")
    Bareme = apps.get_model("core", "BaremeUrssaf")

    for ordre, (nom, coef_semaine, coef_jour) in enumerate(FONCTIONS, start=1):
        Fonction.objects.get_or_create(nom=nom, structure=None, defaults={
            "ordre": ordre, "urssaf_smic_semaine": coef_semaine, "urssaf_smic_jour": coef_jour})

    for ordre, (code, nom, categorie, diplome, stagiaire) in enumerate(QUALIFICATIONS, start=1):
        Qualification.objects.get_or_create(code=code, categorie=categorie, structure=None, defaults={
            "nom": nom, "diplome": diplome, "stagiaire": stagiaire, "ordre": ordre})

    Bareme.objects.get_or_create(annee=BAREME["annee"], structure=None, defaults=BAREME)


def supprimer(apps, schema_editor):
    Fonction = apps.get_model("core", "RegistrePersonnelFonction")
    Qualification = apps.get_model("core", "RegistrePersonnelQualification")
    Bareme = apps.get_model("core", "BaremeUrssaf")
    Ligne = apps.get_model("core", "RegistrePersonnelLigne")

    # On ne touche pas aux valeurs déjà utilisées dans un registre
    Fonction.objects.filter(nom__in=[item[0] for item in FONCTIONS], structure=None).exclude(
        pk__in=Ligne.objects.filter(fonction__isnull=False).values("fonction_id")).delete()
    utilisees = set(Ligne.objects.filter(qualification__isnull=False).values_list("qualification_id", flat=True))
    utilisees |= set(Ligne.objects.filter(qualification_complementaire__isnull=False).values_list(
        "qualification_complementaire_id", flat=True))
    Qualification.objects.filter(code__in=[item[0] for item in QUALIFICATIONS], structure=None).exclude(
        pk__in=utilisees).delete()
    Bareme.objects.filter(annee=BAREME["annee"], structure=None).delete()


class Migration(migrations.Migration):

    dependencies = [
        ("core", "0265_registre_personnel"),
    ]

    operations = [
        migrations.RunPython(creer, supprimer),
    ]
