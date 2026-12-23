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
from core.models import RegistrePersonnelFonction


class Formulaire(FormulaireBase, ModelForm):
    class Meta:
        model = RegistrePersonnelFonction
        fields = ["nom", "ordre", "structure", "urssaf_smic_semaine", "urssaf_smic_jour"]

    def __init__(self, *args, **kwargs):
        super(Formulaire, self).__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = "registre_personnel_fonctions_form"
        self.helper.form_method = "post"
        self.helper.form_class = "form-horizontal"
        self.helper.label_class = "col-md-2"
        self.helper.field_class = "col-md-10"

        # Une fonction sans structure est commune à toutes les structures : réservé au staff
        if self.request and not self.request.user.is_staff:
            self.fields["structure"].required = True
            self.fields["structure"].empty_label = None
        else:
            self.fields["structure"].required = False
            self.fields["structure"].empty_label = "Toutes les structures"

        self.helper.layout = Layout(
            Commandes(annuler_url="{% url 'registre_personnel_fonctions_liste' %}"),
            Fieldset("Généralités",
                Field("nom"),
                Field("ordre"),
                Field("structure"),
            ),
            Fieldset("Cotisations URSSAF sur assiettes forfaitaires",
                Field("urssaf_smic_semaine"),
                Field("urssaf_smic_jour"),
                HTML("<p class='text-muted'>Quand les deux forfaits sont renseignés, le moins coûteux est retenu "
                     "pour chaque personne. Laissez les deux à zéro si la fonction n'entre pas dans le calcul.</p>"),
            ),
        )
