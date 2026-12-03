# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.forms import ModelForm
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Fieldset, HTML
from crispy_forms.bootstrap import Field
from core.forms.base import FormulaireBase
from core.utils.utils_commandes import Commandes
from core.models import BaremeUrssaf


class Formulaire(FormulaireBase, ModelForm):
    class Meta:
        model = BaremeUrssaf
        fields = ["annee", "smic_horaire", "taux_accident_travail", "taux_deplafonne",
                  "taux_plafonne", "taux_formation", "structure"]

    def __init__(self, *args, **kwargs):
        super(Formulaire, self).__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = "baremes_urssaf_form"
        self.helper.form_method = "post"
        self.helper.form_class = "form-horizontal"
        self.helper.label_class = "col-md-4"
        self.helper.field_class = "col-md-8"

        if self.request and not self.request.user.is_staff:
            self.fields["structure"].required = True
            self.fields["structure"].empty_label = None
        else:
            self.fields["structure"].required = False
            self.fields["structure"].empty_label = "Toutes les structures"

        self.helper.layout = Layout(
            Commandes(annuler_url="{% url 'baremes_urssaf_liste' %}"),
            Fieldset("Généralités",
                Field("annee"),
                Field("smic_horaire"),
                Field("structure"),
            ),
            Fieldset("Taux de cotisations",
                Field("taux_accident_travail"),
                Field("taux_deplafonne"),
                Field("taux_plafonne"),
                Field("taux_formation"),
                HTML('<p class="text-muted">Les taux sont à saisir en pourcentage (ex : 12,77 pour 12,77 %). '
                     'Référence : <a href="https://www.urssaf.fr/accueil/employeur/calculer-cotisations/base-de-calcul/'
                     'bases-forfaitaires.html" target="_blank">bases forfaitaires des animateurs et directeurs d\'ACM</a>.</p>'),
            ),
        )
