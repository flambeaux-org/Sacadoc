# -*- coding: utf-8 -*-
#  Distribué sous licence GNU GPL.

from django.core.management.base import BaseCommand, CommandError


class Command(BaseCommand):
    help = "Installe en local une archive créée par anonymiser, chiffrée avec la SECRET_KEY du poste"
    requires_system_checks = []

    def add_arguments(self, parser):
        parser.add_argument("archive")

    def handle(self, *args, **options):
        from outils.utils import utils_anonymisation
        try:
            utils_anonymisation.Importer(options["archive"])
        except utils_anonymisation.AnonymisationImpossible as erreur:
            raise CommandError(str(erreur))
        self.stdout.write(self.style.SUCCESS("Import terminé. Lancez maintenant : python manage.py migrate, puis createcachetable"))
        self.stdout.write("Mot de passe de tous les comptes : %s" % utils_anonymisation.MOT_DE_PASSE)
