# -*- coding: utf-8 -*-
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django import forms
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Fieldset, HTML, Hidden
from crispy_forms.bootstrap import Field
from core.forms.base import FormulaireBase
from core.utils.utils_commandes import Commandes
from core.utils import utils_questions_standards
from core.models import Activite, Structure

LABEL_INSERER = "<i class='fa fa-plus margin-r-5'></i>Insérer les questions cochées"


class CasesACocherMultiples(forms.CheckboxSelectMultiple):
    """Cases à cocher acceptant réellement plusieurs valeurs.

    Le Django installé ici est modifié : son CheckboxSelectMultiple dérive de ChoiceWidget
    avec allow_multiple_selected = False et perd le value_from_datadict de SelectMultiple.
    Il ne renvoie donc qu'une seule valeur et le champ rejette la saisie avec
    « Saisissez une liste de valeurs ». On rétablit le comportement d'origine ici plutôt
    que de toucher à site-packages.
    """
    allow_multiple_selected = True

    def value_from_datadict(self, data, files, name):
        getter = getattr(data, "getlist", None)
        return getter(name) if getter else data.get(name)

    def value_omitted_from_data(self, data, files, name):
        # Aucune case cochée n'apparaît pas dans les données postées
        return False


class ChampQuestions(forms.ModelMultipleChoiceField):
    """ Affiche le type de réponse à côté de l'intitulé, pour choisir sans ouvrir la fiche """

    def label_from_instance(self, obj):
        return "%s — %s" % (obj.label, obj.get_controle_display())


class Formulaire(FormulaireBase, forms.Form):
    structure = forms.ModelChoiceField(label="Structure", queryset=Structure.objects.none(), required=True)
    activite = forms.ModelChoiceField(
        label="Activité", queryset=Activite.objects.none(), required=False,
        help_text="Laissez vide pour une question posée en dehors de toute activité.")
    questions = ChampQuestions(
        label="Questions à insérer", queryset=None, widget=CasesACocherMultiples(),
        help_text="Chaque question cochée sera recopiée. Vous pourrez ensuite la modifier sans toucher à la question standard.")

    def __init__(self, *args, **kwargs):
        self.categorie = kwargs.pop("categorie", "individu")
        super(Formulaire, self).__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = "questions_standards_inserer_form"
        self.helper.form_method = "post"
        self.helper.form_class = "form-horizontal"
        self.helper.label_class = "col-md-3"
        self.helper.field_class = "col-md-9"

        utilisateur = self.request.user if self.request else None
        self.fields["questions"].queryset = utils_questions_standards.Get_questions_disponibles(
            usage="questionnaires", user=utilisateur)

        if utilisateur:
            # FormulaireBase a déjà restreint "structure" aux structures de l'utilisateur
            self.fields["activite"].queryset = Activite.objects.filter(
                visible=True, structure__in=utilisateur.structures.all()).order_by("nom")
            if utilisateur.structures.count() == 1:
                self.fields["structure"].initial = utilisateur.structures.first()

        if not self.fields["questions"].queryset.exists():
            self.helper.layout = Layout(
                Commandes(annuler_url="{{ view.get_success_url }}", enregistrer=False, ajouter=False),
                HTML("<p class='text-muted'>Aucune question standard n'est proposée pour les questionnaires. "
                     "Demandez au staff d'en créer dans <b>Paramétrage &gt; Questions standards</b>.</p>"),
            )
            return

        self.helper.layout = Layout(
            Commandes(annuler_url="{{ view.get_success_url }}", ajouter=False, enregistrer_label=LABEL_INSERER),
            Fieldset("Rattachement",
                Field("structure"),
                Field("activite"),
            ),
            Fieldset("Questions standards",
                Field("questions"),
            ),
        )

    def clean(self):
        cleaned_data = super().clean()
        # QuestionnaireQuestion.structure n'est pas nullable. FormulaireBase rend le champ
        # facultatif pour les superutilisateurs : on reposte la contrainte ici, comme le
        # fait la saisie manuelle d'une question (parametrage/forms/questionnaires.py).
        if not cleaned_data.get("structure"):
            self.add_error("structure", "Vous devez sélectionner une structure.")
        return cleaned_data


class Formulaire_formulaire(FormulaireBase, forms.Form):
    """ Insertion dans une page de formulaire : le rattachement est déjà connu """
    questions = ChampQuestions(
        label="Questions à insérer", queryset=None, widget=CasesACocherMultiples(),
        help_text="Chaque question cochée sera recopiée dans cette page.")

    def __init__(self, *args, **kwargs):
        self.idpage = kwargs.pop("idpage", None)
        super(Formulaire_formulaire, self).__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = "questions_standards_page_form"
        self.helper.form_method = "post"
        self.helper.form_class = "form-horizontal"
        self.helper.label_class = "col-md-3"
        self.helper.field_class = "col-md-9"

        self.fields["questions"].queryset = utils_questions_standards.Get_questions_disponibles(
            usage="formulaires", user=self.request.user if self.request else None)

        if not self.fields["questions"].queryset.exists():
            self.helper.layout = Layout(
                HTML("<p class='text-muted'>Aucune question standard n'est proposée pour les formulaires. "
                     "Demandez au staff d'en créer dans <b>Paramétrage &gt; Questions standards</b>.</p>"),
                Commandes(enregistrer=False, ajouter=False, annuler=False, aide=False, autres_commandes=[
                    HTML("""<a class="btn btn-danger" title="Fermer" onclick="$('#modal_formulaire').modal('hide');"><i class="fa fa-ban margin-r-5"></i>Fermer</a> """),
                ]),
            )
            return

        self.helper.layout = Layout(
            Commandes(enregistrer=False, ajouter=False, annuler=False, aide=False, autres_commandes=[
                HTML("""<button type="submit" name="enregistrer" title="Insérer" class="btn btn-primary"><i class="fa fa-plus margin-r-5"></i>Insérer</button> """),
                HTML("""<a class="btn btn-danger" title="Annuler" onclick="$('#modal_formulaire').modal('hide');"><i class="fa fa-ban margin-r-5"></i>Annuler</a> """),
            ]),
            Hidden("idpage", value=self.idpage),
            Field("questions"),
        )
