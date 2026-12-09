# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import collections
import datetime
import io as _io
import logging
import os
import time
logger = logging.getLogger(__name__)

from django.contrib import messages
from django.core.files.base import ContentFile
from django.core.files.storage import default_storage
from django.db.models import Q
from django.shortcuts import redirect
from django.urls import reverse
from django.utils.http import urlencode
from django.views.generic import TemplateView

from core.models import Activite, ContactUrgence, Individu, Information, Inscription, Piece, Rattachement
from individus.utils import utils_impression_renseignements, utils_impression_renseignements_pieces
from mobile.views.base import PageMobile


class Liste(PageMobile, TemplateView):
    """
    Inscrits d'une activité.

    Même périmètre que les écrans « Edition des renseignements » et « Liste des
    informations médicales » : on choisit l'activité, puis on ouvre la fiche du bureau
    ou le résumé consultable sans quitter le téléphone.
    """
    menu_code = "mobile_individus"
    template_name = "mobile/individus.html"
    titre_mobile = "Fiches des inscrits"

    def Activites_accessibles(self):
        return (Activite.objects.filter(structure__in=self.request.user.structures.all())
                .order_by("-date_debut", "nom"))

    def Get_activite(self):
        activites = self.Activites_accessibles()
        idactivite = self.kwargs.get("idactivite")
        if idactivite:
            return activites.filter(pk=idactivite).first()
        return activites.first()

    def get_context_data(self, **kwargs):
        context = super(Liste, self).get_context_data(**kwargs)
        activite = self.Get_activite()
        context["activites"] = self.Activites_accessibles()
        context["activite"] = activite
        if not activite:
            context["inscrits"] = []
            return context

        inscriptions = (Inscription.objects.filter(activite=activite)
                        .select_related("individu", "famille", "groupe")
                        .order_by("individu__nom", "individu__prenom"))

        identifiants = [i.individu_id for i in inscriptions]
        # Deux requêtes d'ensemble plutôt qu'une par ligne
        informations = set(Information.objects.filter(
            individu__in=identifiants).values_list("individu_id", flat=True))
        nbre_documents = collections.Counter()
        for modele in (Piece, Information):
            nbre_documents.update(modele.objects.filter(individu__in=identifiants)
                                  .exclude(document="").exclude(document=None)
                                  .values_list("individu_id", flat=True))

        recherche = (self.request.GET.get("recherche") or "").strip().lower()
        inscrits = []
        for inscription in inscriptions:
            individu = inscription.individu
            if recherche and recherche not in ("%s %s" % (individu.nom, individu.prenom)).lower():
                continue
            inscrits.append({
                "individu": individu,
                "groupe": inscription.groupe,
                "medical": individu.pk in informations,
                "url_fiche": "%s?%s" % (
                    reverse("mobile_individu_fiche", kwargs={"idindividu": individu.pk}),
                    urlencode({"activite": activite.pk, "recherche": recherche})),
                "url_documents": "%s?%s" % (
                    reverse("mobile_individu_documents", kwargs={"idindividu": individu.pk}),
                    urlencode({"activite": activite.pk})),
                "nbre_documents": nbre_documents.get(individu.pk, 0),
            })
        context["inscrits"] = inscrits
        context["recherche"] = recherche
        return context


class Fiche(PageMobile, TemplateView):
    """
    Résumé consultable d'un individu, en HTML.

    Volontairement pas un PDF : la page pèse quelques kilo-octets là où l'édition
    du bureau fabrique un fichier de plusieurs centaines, ce qui compte en 4G sur un
    camp. On n'y charge que ce qui sert sur le terrain.
    """
    menu_code = "mobile_individus"
    template_name = "mobile/individu_fiche.html"

    def Get_individu(self):
        """ L'individu doit être inscrit à une activité accessible à l'utilisateur """
        return Individu.objects.filter(
            pk=self.kwargs.get("idindividu"),
            inscription__activite__structure__in=self.request.user.structures.all()
        ).select_related("medecin").prefetch_related(
            "allergies", "maladies", "dispmed", "regimes_alimentaires").distinct().first()

    def Url_retour(self):
        """
        Retour vers la liste telle qu'on l'a quittée.

        Sans l'activité et la recherche, on retombait sur la première activité : il
        fallait tout resélectionner après chaque fiche consultée.
        """
        idactivite = self.request.GET.get("activite")
        recherche = self.request.GET.get("recherche") or ""
        if idactivite and idactivite.isdigit():
            url = reverse("mobile_individus", kwargs={"idactivite": int(idactivite)})
        else:
            url = reverse("mobile_individus")
        return "%s?%s" % (url, urlencode({"recherche": recherche})) if recherche else url

    def get(self, request, *args, **kwargs):
        if not self.Get_individu():
            messages.error(request, "Cette fiche n'est pas accessible pour vos structures.")
            return redirect(self.Url_retour())
        return super(Fiche, self).get(request, *args, **kwargs)

    def get_context_data(self, **kwargs):
        context = super(Fiche, self).get_context_data(**kwargs)
        individu = self.Get_individu()
        context["individu"] = individu
        context["titre_mobile"] = "%s %s" % (individu.nom.upper(), individu.prenom)
        context["url_retour"] = self.Url_retour()

        rattachements = (Rattachement.objects.filter(individu=individu)
                         .select_related("famille").order_by("famille__nom"))
        context["familles"] = [r.famille for r in rattachements]
        context["informations"] = (Information.objects.filter(individu=individu)
                                   .select_related("categorie").order_by("intitule"))
        context["contacts"] = ContactUrgence.objects.filter(
            Q(individu=individu) | Q(famille__in=[r.famille_id for r in rattachements])
        ).order_by("nom", "prenom")
        context["inscriptions"] = (Inscription.objects.filter(individu=individu)
                                   .select_related("activite", "groupe")
                                   .order_by("-activite__date_debut")[:5])
        context["nbre_documents"] = (
            Piece.objects.filter(individu=individu).exclude(document="").exclude(document=None).count()
            + Information.objects.filter(individu=individu).exclude(document="").exclude(document=None).count())
        context["url_documents"] = "%s?%s" % (
            reverse("mobile_individu_documents", kwargs={"idindividu": individu.pk}),
            urlencode({"activite": self.request.GET.get("activite") or ""}))
        return context


class Documents(PageMobile, TemplateView):
    """
    Recueil PDF d'un individu : fiche de renseignements, pièces fournies, documents médicaux.

    Même contenu et mêmes fonctions que l'écran « Edition des renseignements » du bureau
    (`utils_impression_renseignements.Impression`, `formater_piece_jointe`,
    `formater_information_jointe`), pour un rendu identique.
    """
    menu_code = "mobile_individus"

    def Get_individu(self):
        return Individu.objects.filter(
            pk=self.kwargs.get("idindividu"),
            inscription__activite__structure__in=self.request.user.structures.all()).distinct().first()

    def Url_retour(self):
        idactivite = self.request.GET.get("activite")
        if idactivite and idactivite.isdigit():
            return reverse("mobile_individus", kwargs={"idactivite": int(idactivite)})
        return reverse("mobile_individus")

    def Chemin(self, document):
        if hasattr(document, "path"):
            return document.path
        from django.conf import settings
        return os.path.join(settings.MEDIA_ROOT, document.name)

    def Ajouter_fiche(self, individu, recueil, largeur, hauteur):
        """ Fiche de renseignements en tête du recueil, comme sur le bureau """
        from django.conf import settings
        from pypdf import PdfReader

        rattachement = Rattachement.objects.filter(individu=individu).first()
        if not rattachement:
            recueil.add_page(utils_impression_renseignements_pieces.generer_page_erreur(
                "Rattachement introuvable pour %s" % individu.nom.upper(), largeur, hauteur))
            return
        try:
            impression = utils_impression_renseignements.Impression(
                titre="Renseignements",
                dict_donnees={"rattachements": [rattachement.pk], "tri": "nom", "mode_condense": False},
                request=self.request)
            chemin = os.path.normpath(os.path.join(
                settings.MEDIA_ROOT, impression.Get_nom_fichier().strip("/")))
            if not os.path.exists(chemin):
                raise IOError(chemin)
            with open(chemin, "rb") as fichier:
                for page in PdfReader(fichier).pages:
                    recueil.add_page(page)
            # Le fichier unitaire n'a plus lieu d'être une fois intégré au recueil
            try:
                os.remove(chemin)
            except OSError:
                pass
        except Exception:
            logger.exception("Fiche de renseignements illisible (individu %s)", individu.pk)
            recueil.add_page(utils_impression_renseignements_pieces.generer_page_erreur(
                "Fiche de renseignements indisponible pour %s" % individu.nom.upper(), largeur, hauteur))

    def get(self, request, *args, **kwargs):
        from pypdf import PdfWriter
        from reportlab.lib.pagesizes import A4

        individu = self.Get_individu()
        if not individu:
            messages.error(request, "Cette fiche n'est pas accessible pour vos structures.")
            return redirect(self.Url_retour())

        pieces = list(Piece.objects.select_related("type_piece").filter(individu=individu)
                      .exclude(document="").exclude(document=None))
        informations = list(Information.objects.filter(individu=individu)
                            .exclude(document="").exclude(document=None).order_by("intitule"))

        largeur, hauteur = A4
        recueil = PdfWriter()

        def ajouter(lecteur):
            for page in lecteur.pages:
                recueil.add_page(page)

        self.Ajouter_fiche(individu, recueil, largeur, hauteur)

        for piece in pieces:
            nom = piece.type_piece.nom if piece.type_piece else "Document"
            try:
                if os.path.exists(self.Chemin(piece.document)):
                    ajouter(utils_impression_renseignements_pieces.formater_piece_jointe(
                        piece, individu, largeur, hauteur))
                else:
                    recueil.add_page(utils_impression_renseignements_pieces.generer_page_erreur(
                        "Document introuvable : %s" % nom.upper(), largeur, hauteur))
            except Exception:
                logger.exception("Pièce illisible (individu %s, pièce %s)", individu.pk, piece.pk)
                recueil.add_page(utils_impression_renseignements_pieces.generer_page_erreur(
                    "Erreur de lecture du document : %s" % nom.upper(), largeur, hauteur))

        for information in informations:
            try:
                if os.path.exists(self.Chemin(information.document)):
                    ajouter(utils_impression_renseignements_pieces.formater_information_jointe(
                        information, individu, largeur, hauteur))
                else:
                    recueil.add_page(utils_impression_renseignements_pieces.generer_page_erreur(
                        "Document introuvable : %s" % information.intitule.upper(), largeur, hauteur))
            except Exception:
                logger.exception("Document médical illisible (individu %s, information %s)",
                                 individu.pk, information.pk)
                recueil.add_page(utils_impression_renseignements_pieces.generer_page_erreur(
                    "Erreur de lecture du document : %s" % information.intitule.upper(), largeur, hauteur))

        tampon = _io.BytesIO()
        recueil.write(tampon)
        nom_fichier = "fiches_completes/Documents_%s_%s_%s.pdf" % (
            individu.nom.upper().replace(" ", "_"), datetime.date.today().strftime("%Y%m%d"), int(time.time()))
        chemin = default_storage.save(nom_fichier, ContentFile(tampon.getvalue()))
        logger.debug("Recueil mobile des documents de l'individu %s : %s", individu.pk, chemin)
        return redirect(default_storage.url(chemin))
