# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.urls import reverse_lazy

from parametrage.views.articles import Ajouter as AjouterBureau
from mobile.forms.article import Formulaire
from mobile.views.base import PageMobile


class Ajouter(PageMobile, AjouterBureau):
    """
    Écriture d'un article au téléphone.

    La vue du bureau est reprise telle quelle — enregistrement, historique, message de
    confirmation : seuls le gabarit, la disposition du formulaire et la destination
    après validation changent.
    """
    menu_code = "mobile_article_ajouter"
    form_class = Formulaire
    template_name = "mobile/formulaire.html"
    titre_mobile = "Nouvel article"

    def get_success_url(self):
        return reverse_lazy("mobile_accueil")

    def get_context_data(self, **kwargs):
        context = super(Ajouter, self).get_context_data(**kwargs)
        context["titre_mobile"] = self.titre_mobile
        context["url_retour"] = reverse_lazy("mobile_accueil")
        context["libelle_valider"] = "Publier l'article"
        return context
