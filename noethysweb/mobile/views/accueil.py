# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.views.generic import TemplateView

from mobile.views.base import PageMobile


class View(PageMobile, TemplateView):
    menu_code = "mobile_accueil"
    template_name = "mobile/accueil.html"
    titre_mobile = "Sacadoc mobile"

    def get_context_data(self, **kwargs):
        context = super(View, self).get_context_data(**kwargs)
        context["url_retour"] = None
        # Le compteur met le travail en attente sous les yeux, sans avoir à ouvrir l'écran
        if self.request.user.has_perm("core.mobile_justificatifs"):
            context["nbre_sans_justificatif"] = self.Operations_sans_justificatif().count()
        return context
