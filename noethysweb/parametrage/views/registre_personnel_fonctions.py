# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.urls import reverse_lazy
from django.db.models import Count
from core.views.mydatatableview import MyDatatable, columns
from core.views import crud
from core.models import RegistrePersonnelFonction
from parametrage.forms.registre_personnel_fonctions import Formulaire


class Page(crud.Page):
    model = RegistrePersonnelFonction
    menu_code = "registre_personnel_fonctions_liste"
    url_liste = "registre_personnel_fonctions_liste"
    url_ajouter = "registre_personnel_fonctions_ajouter"
    url_modifier = "registre_personnel_fonctions_modifier"
    url_supprimer = "registre_personnel_fonctions_supprimer"
    description_liste = "Voici ci-dessous la liste des fonctions proposées dans le registre du personnel."
    description_saisie = "Saisissez le nom de la fonction et cliquez sur le bouton Enregistrer."
    objet_singulier = "une fonction du registre du personnel"
    objet_pluriel = "des fonctions du registre du personnel"
    boutons_liste = [
        {"label": "Ajouter", "classe": "btn btn-success", "href": reverse_lazy(url_ajouter), "icone": "fa fa-plus"},
    ]

    def test_func_page(self):
        # Paramétrage commun à toutes les structures : réservé aux membres du staff
        return self.request.user.is_staff


class Liste(Page, crud.Liste):
    model = RegistrePersonnelFonction

    def get_queryset(self):
        return RegistrePersonnelFonction.objects.filter(
            self.Get_filtres("Q"), self.Get_condition_structure()).annotate(nbre_lignes=Count("registrepersonnelligne"))

    def get_context_data(self, **kwargs):
        context = super(Liste, self).get_context_data(**kwargs)
        context["impression_introduction"] = ""
        context["impression_conclusion"] = ""
        context["afficher_menu_brothers"] = True
        return context

    class datatable_class(MyDatatable):
        filtres = ["idfonction", "nom", "ordre"]
        actions = columns.TextColumn("Actions", sources=None, processor="Get_actions_standard")
        structure = columns.DisplayColumn("Structure", sources="structure", processor="Get_structure")
        nbre_lignes = columns.TextColumn("Utilisations", sources="nbre_lignes")
        urssaf = columns.DisplayColumn("Assiette URSSAF", sources=None, processor="Get_urssaf")

        class Meta:
            structure_template = MyDatatable.structure_template
            columns = ["idfonction", "nom", "ordre", "urssaf", "structure", "nbre_lignes"]
            ordering = ["ordre", "nom"]

        def Get_urssaf(self, instance, **kwargs):
            forfaits = []
            if instance.urssaf_smic_semaine:
                forfaits.append("%s SMIC/semaine" % instance.urssaf_smic_semaine.normalize())
            if instance.urssaf_smic_jour:
                forfaits.append("%s SMIC/jour" % instance.urssaf_smic_jour.normalize())
            return " ou ".join(forfaits) if forfaits else "—"

        def Get_structure(self, instance, **kwargs):
            return "Toutes les structures" if instance.structure_id is None else str(instance.structure)


class Ajouter(Page, crud.Ajouter):
    form_class = Formulaire


class Modifier(Page, crud.Modifier):
    form_class = Formulaire


class Supprimer(Page, crud.Supprimer):
    form_class = Formulaire
