# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import datetime
import logging
logger = logging.getLogger(__name__)

from django.contrib import messages
from django.shortcuts import redirect
from django.views.generic import TemplateView

from core.models import Inscription, Pointage, Registre
from individus.views.registre_presence import _get_dates
from mobile.views.base import PageMobile


class Liste(PageMobile, TemplateView):
    """
    Pointage d'un registre existant.

    L'écran se limite à compléter : la création et la configuration d'un registre
    restent sur l'ordinateur. Une date à la fois, pour ne pas avoir à viser une case
    dans une grille au doigt.
    """
    menu_code = "mobile_presence"
    template_name = "mobile/presence.html"
    titre_mobile = "Registre de présence"

    def Registres_accessibles(self):
        return (Registre.objects.filter(structure__in=self.request.user.structures.all())
                .select_related("activite").order_by("nom"))

    def Get_registre(self):
        registres = self.Registres_accessibles()
        idregistre = self.kwargs.get("idregistre")
        if idregistre:
            return registres.filter(pk=idregistre).first()
        return registres.first()

    def Dates_du_registre(self, registre):
        """ Sépare les séances exploitables de celles qui ne sont pas des dates.

        La saisie valide aujourd'hui le format JJ/MM/AAAA (cf. clean_date_seance), mais les
        registres créés avant peuvent contenir des libellés libres. Le pointage ne sait pas
        les enregistrer : on les écarte au lieu de laisser strptime lever une ValueError.
        """
        dates, ignorees = [], []
        for libelle in _get_dates(registre):
            try:
                datetime.datetime.strptime(libelle, "%d/%m/%Y")
            except (ValueError, TypeError):
                ignorees.append(libelle)
            else:
                dates.append(libelle)
        return dates, ignorees

    def Get_date(self, dates):
        """ Date demandée, sinon celle d'aujourd'hui si elle est au programme, sinon la première """
        demandee = self.request.GET.get("date")
        if demandee in dates:
            return demandee
        aujourdhui = datetime.date.today().strftime("%d/%m/%Y")
        if aujourdhui in dates:
            return aujourdhui
        return dates[0] if dates else None

    def get_context_data(self, **kwargs):
        context = super(Liste, self).get_context_data(**kwargs)
        registre = self.Get_registre()
        context["registres"] = self.Registres_accessibles()
        context["registre"] = registre
        # Le pointage est enregistré par l'écran du bureau, qui exige sa propre permission
        context["peut_pointer"] = self.request.user.has_perm("core.registre_presence")
        if not registre:
            context["dates"] = []
            context["individus"] = []
            return context

        dates, ignorees = self.Dates_du_registre(registre)
        if ignorees:
            messages.warning(self.request, "Ces séances ne sont pas des dates valides et sont ignorées : %s. "
                                           "Corrigez-les sur ordinateur dans la configuration du registre."
                                           % ", ".join(ignorees))
        date = self.Get_date(dates)
        context["dates"] = dates
        context["date"] = date

        inscriptions = (Inscription.objects.filter(activite=registre.activite)
                        .select_related("individu", "groupe")
                        .order_by("individu__nom", "individu__prenom"))
        presents = set()
        if date:
            jour = datetime.datetime.strptime(date, "%d/%m/%Y").date()
            presents = set(Pointage.objects.filter(registre=registre, date_presence=jour)
                           .values_list("individu_id", flat=True))
        context["individus"] = [{
            "individu": inscription.individu,
            "groupe": inscription.groupe,
            "present": inscription.individu_id in presents,
        } for inscription in inscriptions]
        context["nbre_presents"] = len([i for i in context["individus"] if i["present"]])
        return context

    def get(self, request, *args, **kwargs):
        if not self.Registres_accessibles().exists():
            messages.error(request, "Aucun registre de présence n'existe pour vos structures. "
                                    "Créez-le d'abord sur ordinateur.")
            return redirect("mobile_accueil")
        return super(Liste, self).get(request, *args, **kwargs)
