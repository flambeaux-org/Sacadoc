# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.urls import path
from django.views.generic import RedirectView
from core.decorators import secure_ajax
from mobile.views import accueil, album, article, individus, justificatifs, operation, presence


urlpatterns = [
    # L'entrée de menu mène directement dans l'espace mobile, sans table des matières
    path("mobile/toc", RedirectView.as_view(pattern_name="mobile_accueil"), name="mobile_toc"),
    path("mobile/", accueil.View.as_view(), name="mobile_accueil"),

    # Justificatifs : la raison d'être de l'espace mobile
    path("mobile/justificatifs", justificatifs.View.as_view(), name="mobile_justificatifs"),
    path("mobile/justificatifs/envoyer", secure_ajax(justificatifs.Envoyer_justificatif), name="mobile_justificatif_envoyer"),

    # Comptabilité
    path("mobile/operation/<str:type>", operation.Ajouter.as_view(), name="mobile_operation_ajouter"),

    # Sur le terrain
    path("mobile/individus", individus.Liste.as_view(), name="mobile_individus"),
    path("mobile/individus/<int:idactivite>/", individus.Liste.as_view(), name="mobile_individus"),
    path("mobile/individus/fiche/<int:idindividu>", individus.Fiche.as_view(), name="mobile_individu_fiche"),
    path("mobile/individus/documents/<int:idindividu>", individus.Documents.as_view(), name="mobile_individu_documents"),
    path("mobile/presence", presence.Liste.as_view(), name="mobile_presence"),
    path("mobile/presence/<int:idregistre>/", presence.Liste.as_view(), name="mobile_presence"),

    # Diffusion aux familles
    path("mobile/article", article.Ajouter.as_view(), name="mobile_article_ajouter"),
    path("mobile/album", album.Ajouter.as_view(), name="mobile_album_ajouter"),
]
