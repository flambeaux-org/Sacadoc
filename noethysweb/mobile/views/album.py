# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import logging
logger = logging.getLogger(__name__)

from django.contrib import messages
from django.db import transaction
from django.http import HttpResponseRedirect
from django.urls import reverse_lazy
from django.utils.datastructures import MultiValueDict

from parametrage.forms.albums import Formulaire_importation
from parametrage.views.albums import Ajouter as AjouterBureau
from mobile.forms.album import Formulaire
from mobile.views.base import PageMobile


class Ajouter(PageMobile, AjouterBureau):
    """
    Création d'un album et envoi de ses photos en une fois.

    L'album est enregistré par la vue du bureau, et les photos par le même formulaire
    d'importation que l'écran « Consulter un album » — on hérite ainsi de la lecture des
    dates EXIF et des contrôles de format déjà en place.
    """
    menu_code = "mobile_album_ajouter"
    form_class = Formulaire
    template_name = "mobile/album.html"
    titre_mobile = "Nouvel album photos"

    def get_success_url(self):
        return reverse_lazy("mobile_accueil")

    def get_context_data(self, **kwargs):
        context = super(Ajouter, self).get_context_data(**kwargs)
        context["titre_mobile"] = self.titre_mobile
        context["url_retour"] = reverse_lazy("mobile_accueil")
        context["libelle_valider"] = "Publier"
        return context

    def Importer_photos(self, album, fichiers):
        """ Réutilise le formulaire d'importation du bureau, dates EXIF comprises """
        if not fichiers:
            return 0
        importation = Formulaire_importation(
            data={"idalbum": album.pk},
            files=MultiValueDict({"files": list(fichiers)}),
            idalbum=album.pk)
        if not importation.is_valid():
            logger.warning("Import photos mobile refusé pour l'album %s : %s", album.pk, importation.errors)
            messages.warning(self.request, "Certaines photos n'ont pas été acceptées : %s"
                             % importation.errors.as_text())
            return 0
        importation.form_valid(self.request)
        return len(fichiers)

    def form_valid(self, form):
        fichiers = self.request.FILES.getlist("photos")
        with transaction.atomic():
            # L'enregistrement de l'album reste celui du bureau (historique compris)
            super(Ajouter, self).form_valid(form)
            nbre = self.Importer_photos(self.object, fichiers)

            # La diffusion aux familles passe par un article, avec son propre réglage
            # de public : on ne la décide pas ici.
            messages.success(self.request, "Album « %s » créé avec %d photo(s). "
                             "Pour le montrer aux familles, écrivez un article et joignez-y cet album."
                             % (self.object.titre, nbre))

        logger.debug("Album mobile %s créé par %s (%d photos)", self.object.pk, self.request.user, nbre)
        # La vue du bureau renvoie vers l'album : au téléphone on revient à l'accueil
        return HttpResponseRedirect(self.get_success_url())
