# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Demande à l'hôte d'installer la dernière version de l'application"

    def handle(self, *args, **kwargs):
        from outils.utils import utils_update
        succes, message = utils_update.Update(utilisateur="manage.py updater")
        self.stdout.write(message)
        if not succes:
            raise SystemExit(1)
