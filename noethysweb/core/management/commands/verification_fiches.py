# -*- coding: utf-8 -*-
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.core.management.base import BaseCommand


class Command(BaseCommand):
    help = "Ouvre les campagnes de vérification des fiches et envoie les relances dues"

    def handle(self, *args, **kwargs):
        from core.utils import utils_verification_fiches
        bilan = utils_verification_fiches.Traiter()
        self.stdout.write("Vérification des fiches : %d activité(s), %d ouverture(s), %d relance(s), "
                          "%d message(s) envoyé(s), %d échec(s)."
                          % (bilan["activites"], bilan["ouvertures"], bilan["relances"],
                             bilan["envois"], bilan["echecs"]))
