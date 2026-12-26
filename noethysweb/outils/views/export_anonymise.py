# -*- coding: utf-8 -*-
#  Distribué sous licence GNU GPL.

import os
from django.contrib import messages
from django.http import FileResponse, Http404, HttpResponseRedirect
from django.urls import reverse_lazy
from django.views import generic
from core.views.base import CustomView
from outils.utils import utils_anonymisation


class Page(CustomView):
    menu_code = "export_anonymise"
    compatible_demo = False

    def test_func_page(self):
        # L'export couvre toutes les structures : une permission accordée par erreur ne doit pas suffire
        return self.request.user.is_superuser


class View(Page, generic.TemplateView):
    template_name = "outils/export_anonymise.html"

    def get_context_data(self, **kwargs):
        context = super(View, self).get_context_data(**kwargs)
        context['page_titre'] = "Export anonymisé"
        context['etat'], context['detail'] = utils_anonymisation.Get_etat()
        if context['etat'] == "pret":
            context['taille'] = os.path.getsize(utils_anonymisation.CHEMIN_ARCHIVE)
            context['mot_de_passe'] = utils_anonymisation.MOT_DE_PASSE
        return context

    def post(self, request):
        if not utils_anonymisation.Lancer():
            messages.add_message(request, messages.ERROR, "Un export est déjà en cours")
        return HttpResponseRedirect(reverse_lazy("export_anonymise"))


class Telecharger(Page, generic.View):
    def get(self, request):
        try:
            archive = open(utils_anonymisation.CHEMIN_ARCHIVE, "rb")
        except FileNotFoundError:
            raise Http404("Aucun export disponible")
        return FileResponse(archive, as_attachment=True, filename="sacadoc_anonymise.zip")
