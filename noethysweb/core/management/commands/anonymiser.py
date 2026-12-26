# -*- coding: utf-8 -*-
#  Distribué sous licence GNU GPL.

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Exporte une copie anonymisée de la base et des médias pour le développement (la base source n'est jamais modifiée)"

    def add_arguments(self, parser):
        parser.add_argument("sortie", help="Archive zip à créer : à charger en local avec importer_anonymise")

    def handle(self, *args, **options):
        from outils.utils import utils_anonymisation
        try:
            utils_anonymisation.Exporter(options["sortie"])
        except utils_anonymisation.AnonymisationImpossible as erreur:
            raise CommandError(str(erreur))
        self.stdout.write(self.style.SUCCESS("Export anonymisé créé dans %s" % options["sortie"]))
        self.stdout.write("Mot de passe de tous les comptes : %s" % utils_anonymisation.MOT_DE_PASSE)
