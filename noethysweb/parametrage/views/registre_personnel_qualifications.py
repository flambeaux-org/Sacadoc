# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.urls import reverse_lazy
from core.views.mydatatableview import MyDatatable, columns
from core.views import crud
from core.models import RegistrePersonnelQualification
from parametrage.forms.registre_personnel_qualifications import Formulaire


class Page(crud.Page):
    model = RegistrePersonnelQualification
    menu_code = "registre_personnel_qualifications_liste"
    url_liste = "registre_personnel_qualifications_liste"
    url_ajouter = "registre_personnel_qualifications_ajouter"
    url_modifier = "registre_personnel_qualifications_modifier"
    url_supprimer = "registre_personnel_qualifications_supprimer"
    description_liste = ("Voici ci-dessous la liste des qualifications proposées dans le registre du personnel. "
                         "Les qualifications de catégorie « Qualification complémentaire » alimentent la colonne accolée "
                         "(secourisme, baignade...).")
    description_saisie = "Saisissez le code et sa signification, puis cliquez sur le bouton Enregistrer."
    objet_singulier = "une qualification du registre du personnel"
    objet_pluriel = "des qualifications du registre du personnel"
    boutons_liste = [
        {"label": "Ajouter", "classe": "btn btn-success", "href": reverse_lazy(url_ajouter), "icone": "fa fa-plus"},
    ]

    def test_func_page(self):
        # Paramétrage commun à toutes les structures : réservé aux membres du staff
        return self.request.user.is_staff


class Liste(Page, crud.Liste):
    model = RegistrePersonnelQualification

    def get_queryset(self):
        return RegistrePersonnelQualification.objects.filter(self.Get_filtres("Q"), self.Get_condition_structure())

    def get_context_data(self, **kwargs):
        context = super(Liste, self).get_context_data(**kwargs)
        context["impression_introduction"] = ""
        context["impression_conclusion"] = ""
        context["afficher_menu_brothers"] = True
        return context

    class datatable_class(MyDatatable):
        filtres = ["idqualification", "code", "nom", "categorie", "ordre"]
        actions = columns.TextColumn("Actions", sources=None, processor="Get_actions_standard")
        categorie = columns.DisplayColumn("Catégorie", sources="categorie", processor="Get_categorie")
        decompte = columns.DisplayColumn("Décompte", sources=None, processor="Get_decompte")
        structure = columns.DisplayColumn("Structure", sources="structure", processor="Get_structure")

        class Meta:
            structure_template = MyDatatable.structure_template
            columns = ["idqualification", "code", "nom", "categorie", "decompte", "ordre", "structure"]
            ordering = ["categorie", "ordre", "code"]

        def Get_categorie(self, instance, **kwargs):
            return instance.get_categorie_display()

        def Get_decompte(self, instance, **kwargs):
            if instance.diplome:
                return "Diplômé"
            if instance.stagiaire:
                return "Stagiaire"
            return ""

        def Get_structure(self, instance, **kwargs):
            return "Toutes les structures" if instance.structure_id is None else str(instance.structure)


class Ajouter(Page, crud.Ajouter):
    form_class = Formulaire


class Modifier(Page, crud.Modifier):
    form_class = Formulaire


class Supprimer(Page, crud.Supprimer):
    form_class = Formulaire
