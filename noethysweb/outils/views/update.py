# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.views.generic import TemplateView
from core.views.base import CustomView
from django.http import HttpResponseRedirect
from django.urls import reverse_lazy
from django.contrib import messages
from outils.utils import utils_update


class View(CustomView, TemplateView):
    template_name = "outils/update.html"
    menu_code = "update"

    def get_context_data(self, **kwargs):
        context = super(View, self).get_context_data(**kwargs)
        context['page_titre'] = "Mise à jour de l'application"
        version_disponible, changelog = utils_update.get_changelog()
        context['version_disponible'] = version_disponible
        context['changelog'] = changelog
        context['statut_update'] = utils_update.get_update_status()
        context['update_en_cours'] = utils_update.is_update_in_progress()
        context['update_possible'] = bool(utils_update.get_control_dir())
        return context

    def post(self, request):
        if "actualiser" in request.POST:
            succes = utils_update.refresh_releases()
            message = "La liste des versions a été actualisée." if succes else "La liste des versions n'a pas pu être récupérée sur GitHub."
        else:
            succes, message = utils_update.Update(utilisateur=request.user)
        messages.add_message(self.request, messages.SUCCESS if succes else messages.ERROR, message)
        return HttpResponseRedirect(reverse_lazy("update"))
