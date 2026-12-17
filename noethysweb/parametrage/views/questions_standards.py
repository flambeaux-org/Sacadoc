# -*- coding: utf-8 -*-
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.urls import reverse_lazy
from core.views.mydatatableview import MyDatatable, columns
from core.views import crud
from core.models import QuestionStandard
from parametrage.forms.questions_standards import Formulaire


class Page(crud.Page):
    model = QuestionStandard
    menu_code = "questions_standards_liste"
    url_liste = "questions_standards_liste"
    url_ajouter = "questions_standards_ajouter"
    url_modifier = "questions_standards_modifier"
    url_supprimer = "questions_standards_supprimer"
    description_liste = ("Voici la bibliothèque des questions standards. Elles ne sont pas posées telles quelles : "
                         "elles servent à remplir rapidement un questionnaire ou un formulaire, depuis le bouton "
                         "« Insérer des questions standards » de ces écrans. L'insertion fait une copie, "
                         "que vous pourrez ensuite ajuster sans toucher à la question standard.")
    description_saisie = "Saisissez toutes les informations concernant la question standard et cliquez sur le bouton Enregistrer."
    objet_singulier = "une question standard"
    objet_pluriel = "des questions standards"
    boutons_liste = [
        {"label": "Ajouter", "classe": "btn btn-success", "href": reverse_lazy(url_ajouter), "icone": "fa fa-plus"},
    ]

    def test_func_page(self):
        # Bibliothèque commune à toutes les structures : réservée aux membres du staff
        return self.request.user.is_staff


class Liste(Page, crud.Liste):
    model = QuestionStandard

    def get_queryset(self):
        return QuestionStandard.objects.filter(self.Get_filtres("Q"))

    def get_context_data(self, **kwargs):
        context = super(Liste, self).get_context_data(**kwargs)
        context["impression_introduction"] = ""
        context["impression_conclusion"] = ""
        context["afficher_menu_brothers"] = True
        return context

    class datatable_class(MyDatatable):
        filtres = ["idquestion_standard", "label", "ordre"]
        actions = columns.TextColumn("Actions", sources=None, processor="Get_actions_standard")
        controle = columns.TextColumn("Type de réponse", sources="controle", processor="Get_controle")
        usages = columns.DisplayColumn("Proposée dans", sources=None, processor="Get_usages")
        structure = columns.DisplayColumn("Structure", sources="structure", processor="Get_structure")

        class Meta:
            structure_template = MyDatatable.structure_template
            columns = ["idquestion_standard", "ordre", "label", "controle", "usages", "structure"]
            ordering = ["ordre", "label"]

        def Get_controle(self, instance, **kwargs):
            return instance.get_controle_display()

        def Get_usages(self, instance, **kwargs):
            return instance.Get_usages()

        def Get_structure(self, instance, **kwargs):
            return instance.structure.nom if instance.structure else "Toutes"


class Ajouter(Page, crud.Ajouter):
    form_class = Formulaire


class Modifier(Page, crud.Modifier):
    form_class = Formulaire


class Supprimer(Page, crud.Supprimer):
    form_class = Formulaire
