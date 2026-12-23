# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import logging
logger = logging.getLogger(__name__)

from django.http import JsonResponse
from django.views.generic import TemplateView

from core.models import ComptaOperation
from mobile.views.base import PageMobile

EXTENSIONS = (".pdf", ".jpg", ".jpeg", ".png", ".heic", ".heif", ".webp")
TAILLE_MAX = 25 * 1024 * 1024


class View(PageMobile, TemplateView):
    """
    Rattrapage des justificatifs manquants.

    Un appui ouvre l'appareil photo, la photo part aussitôt et la ligne disparaît :
    aucune navigation, aucun formulaire à valider.
    """
    menu_code = "mobile_justificatifs"
    template_name = "mobile/justificatifs.html"
    titre_mobile = "Justificatifs manquants"

    def get_context_data(self, **kwargs):
        context = super(View, self).get_context_data(**kwargs)
        operations = list(self.Operations_sans_justificatif()[:200])
        context["operations"] = operations
        context["nbre_total"] = self.Operations_sans_justificatif().count()
        return context


def Envoyer_justificatif(request):
    """ Réception d'une photo pour une opération précise (appel Ajax) """
    if request.method != "POST":
        return JsonResponse({"erreur": "Méthode non autorisée"}, status=405)
    if not request.user.has_perm("core.mobile_justificatifs"):
        return JsonResponse({"erreur": "Vous n'avez pas accès à cette fonction"}, status=403)

    fichier = request.FILES.get("document")
    if not fichier:
        return JsonResponse({"erreur": "Aucune photo reçue"}, status=400)
    if fichier.size > TAILLE_MAX:
        return JsonResponse({"erreur": "Photo trop lourde (%d Mo maximum)" % (TAILLE_MAX // (1024 * 1024))}, status=400)
    if not fichier.name.lower().endswith(EXTENSIONS):
        return JsonResponse({"erreur": "Format non accepté : %s" % ", ".join(EXTENSIONS)}, status=400)

    # L'opération doit appartenir à un compte de l'utilisateur, et être encore sans pièce
    from django.db.models import Q
    condition_structure = Q(compte__structure__in=request.user.structures.all()) | Q(compte__structure__isnull=True)
    operation = ComptaOperation.objects.filter(condition_structure, pk=request.POST.get("idoperation")).first()
    if not operation:
        return JsonResponse({"erreur": "Opération introuvable"}, status=404)
    if operation.document:
        return JsonResponse({"erreur": "Cette opération a déjà un justificatif"}, status=409)

    operation.document = fichier
    operation.save(update_fields=["document"])
    logger.debug("Justificatif mobile ajouté à l'opération %s par %s", operation.pk, request.user)
    return JsonResponse({"statut": "ok", "idoperation": operation.pk, "url": operation.document.url})
