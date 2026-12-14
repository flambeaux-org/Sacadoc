# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.contrib import messages
from django.http import Http404
from django.shortcuts import redirect
from django.urls import reverse_lazy

from comptabilite.views.operations_tresorerie import Ajouter as AjouterBureau
from mobile.forms.operation import Formulaire
from mobile.views.base import PageMobile

LIBELLES = {"debit": "Nouvelle dépense", "credit": "Nouvelle recette"}


class Ajouter(PageMobile, AjouterBureau):
    """
    Saisie d'une opération au téléphone.

    On hérite de la vue du bureau : elle porte tout ce qui fait qu'une opération est
    correcte — poste analytique par défaut, contrôle de la ventilation, numéro de pièce
    attribué sous transaction, déductions soldées. Seuls le gabarit, la disposition du
    formulaire et le choix du compte changent ici.
    """
    menu_code = "mobile_operation_ajouter"
    form_class = Formulaire
    template_name = "mobile/operation.html"

    def dispatch(self, request, *args, **kwargs):
        self.type = kwargs.get("type", "debit")
        # Le formulaire mobile ne gère que ces deux types (pas les avances ni les remboursements)
        if self.type not in LIBELLES:
            raise Http404("Type d'opération inconnu")
        # La vue du bureau lit le compte dans self.kwargs["categorie"]. Un visiteur non connecté
        # n'a pas de structures : on laisse LoginRequiredMixin le renvoyer vers la connexion.
        compte = self.Get_compte() if request.user.is_authenticated else None
        kwargs["categorie"] = self.kwargs["categorie"] = compte.pk if compte else 0
        return super(Ajouter, self).dispatch(request, *args, **kwargs)

    def Get_compte(self):
        """ Compte choisi, sinon celui par défaut, sinon le premier accessible """
        comptes = self.Comptes_accessibles()
        idcompte = self.request.GET.get("compte") or self.request.POST.get("compte")
        if idcompte:
            compte = comptes.filter(pk=idcompte).first()
            if compte:
                return compte
        return comptes.filter(defaut=True).first() or comptes.first()

    @property
    def titre_mobile(self):
        return LIBELLES.get(self.type, "Nouvelle opération")

    def get(self, request, *args, **kwargs):
        if not self.Get_compte():
            messages.error(request, "Aucun compte bancaire n'est accessible pour vos structures.")
            return redirect("mobile_accueil")
        return super(Ajouter, self).get(request, *args, **kwargs)

    def get_success_url(self):
        return reverse_lazy("mobile_accueil")

    def get_context_data(self, **kwargs):
        context = super(Ajouter, self).get_context_data(**kwargs)
        context["titre_mobile"] = self.titre_mobile
        context["url_retour"] = reverse_lazy("mobile_accueil")
        context["type_operation"] = self.type
        context["compte"] = self.Get_compte()
        context["comptes"] = self.Comptes_accessibles()
        context["libelle_valider"] = "Enregistrer la dépense" if self.type == "debit" else "Enregistrer la recette"
        return context
