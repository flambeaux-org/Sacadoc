# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import importlib
from django.http import JsonResponse, HttpResponseForbidden
from django.shortcuts import get_object_or_404
from django.template.context_processors import csrf
from crispy_forms.utils import render_crispy_form

# Seuls les formulaires utilisés par le widget Select_avec_commandes_advanced peuvent être appelés
FORMULAIRES_AUTORISES = {
    "parametrage.forms.comptes_comptables",
    "parametrage.forms.comptes_bancaires",
    "parametrage.forms.modes_reglements",
    "parametrage.forms.avance",
}


def Peut_modifier(user, instance):
    """ Objet d'une structure de l'utilisateur ; un objet commun (structure vide) est réservé au staff.
    Un modèle sans champ structure (ex. comptes comptables) est une configuration globale, comme avant. """
    if user.is_superuser or not hasattr(instance, "structure_id"):
        return True
    if instance.structure_id is None:
        return user.is_staff
    return user.structures.filter(pk=instance.structure_id).exists()


def Modifier(request):
    action = request.POST.get("action", None)

    # Récupération du formulaire
    nom_module = request.POST.get("module_form", None)
    if nom_module not in FORMULAIRES_AUTORISES:
        return HttpResponseForbidden()
    module_form = getattr(importlib.import_module(nom_module), "Formulaire")

    # Récupération de l'instance ; le libellé renvoyé ne peut être qu'un champ du modèle
    model = module_form.Meta.model
    champ_nom = request.POST.get("champ_nom", "nom")
    if champ_nom not in {champ.name for champ in model._meta.concrete_fields}:
        return HttpResponseForbidden()
    instance = get_object_or_404(model, pk=int(request.POST["pk"])) if request.POST.get("pk", None) else None
    if instance and not Peut_modifier(request.user, instance):
        return HttpResponseForbidden()

    # Suppression
    if action == "supprimer":
        try:
            instance.delete()
        except:
            return JsonResponse({"erreur": "Vous ne pouvez pas supprimer cette donnée"}, status=401)
        return JsonResponse({"action": action, "id": int(request.POST["pk"]), "nom": getattr(instance, champ_nom)})

    # Création et rendu html du formulaire
    if action in ("ajouter", "modifier"):
        form = module_form(request=request, instance=instance)
        del form.helper[0]
        return JsonResponse({"form_html": render_crispy_form(form, context=csrf(request))})

    # Validation du formulaire
    form = module_form(request.POST, request=request)
    if not form.is_valid():
        messages_erreurs = ["%s : %s" % (field.title(), erreur[0].message) for field, erreur in form.errors.as_data().items()]
        return JsonResponse({"erreur": messages_erreurs}, status=401)

    # Création : la structure choisie doit être une structure de l'utilisateur
    if not Peut_modifier(request.user, form.instance):
        return HttpResponseForbidden()
    objet = form.save()
    return JsonResponse({"action": "modifier" if instance else "ajouter", "id": objet.pk, "nom": getattr(objet, champ_nom)})
