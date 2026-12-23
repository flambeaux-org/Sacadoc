# -*- coding: utf-8 -*-
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.forms import ModelForm
from django.db.models import Max
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Fieldset, HTML
from crispy_forms.bootstrap import Field
from core.forms.base import FormulaireBase
from core.utils.utils_commandes import Commandes
from core.models import QuestionStandard


class Formulaire(FormulaireBase, ModelForm):
    class Meta:
        model = QuestionStandard
        fields = ["label", "controle", "choix", "texte_aide", "ordre",
                  "pour_questionnaires", "pour_formulaires", "obligatoire", "structure"]

    def __init__(self, *args, **kwargs):
        super(Formulaire, self).__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = "questions_standards_form"
        self.helper.form_method = "post"
        self.helper.form_class = "form-horizontal"
        self.helper.label_class = "col-md-3"
        self.helper.field_class = "col-md-9"

        # Ordre : par défaut à la suite des questions existantes
        if not self.instance.pk:
            maximum = QuestionStandard.objects.aggregate(Max("ordre"))["ordre__max"] or 0
            self.fields["ordre"].initial = maximum + 1

        # Le type de réponse conditionne la forme des réponses déjà recopiées ailleurs,
        # mais une question standard n'a pas de réponse : il reste modifiable.
        self.fields["structure"].required = False
        self.fields["structure"].empty_label = "Toutes les structures"

        self.helper.layout = Layout(
            Commandes(annuler_url="{% url 'questions_standards_liste' %}"),
            Fieldset("Question",
                Field("label"),
                Field("controle"),
                Field("choix"),
                Field("texte_aide"),
            ),
            Fieldset("Utilisation",
                Field("pour_questionnaires"),
                Field("pour_formulaires"),
                Field("obligatoire"),
                Field("ordre"),
                Field("structure"),
            ),
            HTML(EXTRA_SCRIPT),
        )

    def clean(self):
        cleaned_data = super().clean()
        controle = cleaned_data.get("controle")
        choix = cleaned_data.get("choix")

        if controle in ("liste_deroulante", "liste_coches") and not (choix or "").strip():
            self.add_error("choix", "Vous devez saisir au moins un choix")

        if not cleaned_data.get("pour_questionnaires") and not cleaned_data.get("pour_formulaires"):
            self.add_error("pour_questionnaires", "Cochez au moins un usage, sinon la question ne sera jamais proposée")

        return cleaned_data


EXTRA_SCRIPT = """
<script>

// Le champ Choix n'a de sens que pour les listes
function On_change_controle() {
    $("#div_id_choix").hide();
    if (jQuery.inArray($('#id_controle').val(), ['liste_deroulante', 'liste_coches']) !== -1 ) {
        $("#div_id_choix").show();
    };
}

// L'option Obligatoire ne concerne que les formulaires
function On_change_usage() {
    $("#div_id_obligatoire").toggle($('#id_pour_formulaires').is(':checked'));
}

$(document).ready(function() {
    $('#id_controle').change(On_change_controle);
    On_change_controle();
    $('#id_pour_formulaires').change(On_change_usage);
    On_change_usage();
});

</script>
"""
