# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.urls import reverse_lazy
from core.views.mydatatableview import MyDatatable, columns
from core.views import crud
from core.models import BaremeUrssaf
from parametrage.forms.baremes_urssaf import Formulaire


class Page(crud.Page):
    model = BaremeUrssaf
    menu_code = "baremes_urssaf_liste"
    url_liste = "baremes_urssaf_liste"
    url_ajouter = "baremes_urssaf_ajouter"
    url_modifier = "baremes_urssaf_modifier"
    url_supprimer = "baremes_urssaf_supprimer"
    description_liste = ("Voici ci-dessous les barèmes de cotisations sur assiettes forfaitaires utilisés pour estimer "
                         "le coût URSSAF d'un registre du personnel. Le barème le plus récent de l'année du séjour est retenu.")
    description_saisie = "Saisissez le SMIC horaire et les taux de l'année, puis cliquez sur le bouton Enregistrer."
    objet_singulier = "un barème URSSAF"
    objet_pluriel = "des barèmes URSSAF"
    boutons_liste = [
        {"label": "Ajouter", "classe": "btn btn-success", "href": reverse_lazy(url_ajouter), "icone": "fa fa-plus"},
    ]

    def test_func_page(self):
        # Paramétrage commun à toutes les structures : réservé aux membres du staff
        return self.request.user.is_staff


class Liste(Page, crud.Liste):
    model = BaremeUrssaf

    def get_queryset(self):
        return BaremeUrssaf.objects.filter(self.Get_filtres("Q"), self.Get_condition_structure())

    def get_context_data(self, **kwargs):
        context = super(Liste, self).get_context_data(**kwargs)
        context["impression_introduction"] = ""
        context["impression_conclusion"] = ""
        context["afficher_menu_brothers"] = True
        return context

    class datatable_class(MyDatatable):
        filtres = ["idbareme", "annee"]
        actions = columns.TextColumn("Actions", sources=None, processor="Get_actions_standard")
        taux_total = columns.DisplayColumn("Total des taux", sources=None, processor="Get_taux_total")
        structure = columns.DisplayColumn("Structure", sources="structure", processor="Get_structure")

        class Meta:
            structure_template = MyDatatable.structure_template
            columns = ["idbareme", "annee", "smic_horaire", "taux_accident_travail", "taux_deplafonne",
                       "taux_plafonne", "taux_formation", "taux_total", "structure"]
            ordering = ["-annee"]
            labels = {
                "smic_horaire": "SMIC horaire",
                "taux_accident_travail": "AT (%)",
                "taux_deplafonne": "Déplafonnée (%)",
                "taux_plafonne": "Plafonnée (%)",
                "taux_formation": "Formation (%)",
            }

        def Get_taux_total(self, instance, **kwargs):
            return "%s %%" % instance.taux_total.normalize()

        def Get_structure(self, instance, **kwargs):
            return "Toutes les structures" if instance.structure_id is None else str(instance.structure)


class Ajouter(Page, crud.Ajouter):
    form_class = Formulaire


class Modifier(Page, crud.Modifier):
    form_class = Formulaire


class Supprimer(Page, crud.Supprimer):
    form_class = Formulaire
