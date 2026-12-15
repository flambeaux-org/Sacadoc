# -*- coding: utf-8 -*-
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.contrib import messages
from django.http import HttpResponseRedirect
from django.urls import reverse_lazy
from django.views.generic import TemplateView

from core.views.base import CustomView
from core.utils import utils_verification_fiches
from parametrage.forms.verification_fiches import Formulaire


class Modifier(CustomView, TemplateView):
    menu_code = "verification_fiches_parametres"
    template_name = "core/crud/edit.html"
    compatible_demo = False

    def test_func_page(self):
        # Règle commune à tout le site : réservée aux membres du staff
        return self.request.user.is_staff

    def get_context_data(self, **kwargs):
        context = super(Modifier, self).get_context_data(**kwargs)
        context["page_titre"] = "Vérification des fiches"
        context["box_titre"] = "Vérification des fiches par les familles"
        context["box_introduction"] = (
            "Définissez quand les familles doivent avoir vérifié les informations de leurs enfants "
            "et à quel rythme elles sont relancées. Ces réglages valent pour tout le site. "
            "Chaque activité choisit ensuite si ses demandes partent automatiquement ou à la main, "
            "depuis sa fiche.")
        context["form"] = context.get("form", Formulaire(request=self.request))
        return context

    def post(self, request, **kwargs):
        form = Formulaire(request.POST, request=self.request)
        if not form.is_valid():
            return self.render_to_response(self.get_context_data(form=form))

        utils_verification_fiches.Set_parametres(form.cleaned_data)
        messages.add_message(request, messages.SUCCESS, "Paramètres enregistrés")
        return HttpResponseRedirect(reverse_lazy("parametrage_toc"))
