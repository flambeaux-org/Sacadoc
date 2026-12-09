# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.db.models import Q
from django.urls import reverse

from core.models import ComptaOperation, CompteBancaire
from core.views.base import CustomView


class PageMobile(CustomView):
    """ Base des écrans mobiles : même contrôle d'accès que le bureau, autre habillage """
    titre_mobile = ""

    def Get_condition_structure(self):
        return Q(structure__in=self.request.user.structures.all()) | Q(structure__isnull=True)

    def Comptes_accessibles(self):
        return CompteBancaire.objects.filter(self.Get_condition_structure()).order_by("nom")

    def Operations_sans_justificatif(self):
        """
        Dépenses des comptes accessibles qui n'ont aucun justificatif.

        C'est le besoin qui motive la saisie au téléphone : on photographie le ticket
        au moment où on l'a en main, sinon il se perd avant le retour à l'ordinateur.
        Virements internes et régularisations d'avances sont écartés : leur pièce est
        l'opération elle-même.
        """
        return (ComptaOperation.objects
                .filter(compte__in=self.Comptes_accessibles(), type="debit")
                .filter(Q(document="") | Q(document__isnull=True))
                .filter(virement__isnull=True, regul_avance=False)
                .select_related("compte", "mode")
                .order_by("-date", "-pk"))

    def get_context_data(self, **kwargs):
        context = super(PageMobile, self).get_context_data(**kwargs)
        context["titre_mobile"] = self.titre_mobile
        context.setdefault("url_retour", reverse("mobile_accueil"))
        return context
