# -*- coding: utf-8 -*-
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django import forms
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Fieldset, HTML
from crispy_forms.bootstrap import Field
from django_summernote.widgets import SummernoteInplaceWidget
from core.forms.base import FormulaireBase
from core.utils.utils_commandes import Commandes
from core.utils import utils_verification_fiches

AIDE_VARIABLES = (
    "<p class='text-muted'>Variables utilisables dans l'objet et dans le texte : "
    "<code>{prenoms}</code> (les prénoms concernés dans la famille), <code>{famille}</code>, "
    "<code>{activite}</code>, <code>{date_debut}</code>, <code>{echeance}</code>, "
    "<code>{lien}</code> et <code>{organisateur}</code>.</p>"
)


def Editeur():
    return SummernoteInplaceWidget(attrs={"summernote": {"width": "100%", "height": "150px"}})


class Formulaire(FormulaireBase, forms.Form):
    actif = forms.BooleanField(label="Activer les campagnes de vérification", required=False,
                               help_text="Décochez pour suspendre tous les envois automatiques du site.")
    delai_echeance = forms.IntegerField(label="Vérification exigée (jours avant le début du séjour)", min_value=0,
                                        help_text="La date limite de vérification est calculée à partir de la date de début de l'activité.")
    ouverture = forms.IntegerField(label="Ouverture de la campagne (jours avant la date limite)", min_value=0,
                                   help_text="Nombre de jours avant la date limite où la demande part aux familles.")
    cadence_relance = forms.IntegerField(label="Intervalle entre deux relances (jours)", min_value=1,
                                         help_text="Avant la date limite. Une famille ne peut pas être relancée plus souvent.")
    cadence_relance_retard = forms.IntegerField(label="Intervalle entre deux relances en retard (jours)", min_value=1,
                                                help_text="Une fois la date limite dépassée, jusqu'au début du séjour.")
    lien_portail = forms.CharField(label="Adresse du portail famille", required=False,
                                   help_text="Lien inséré dans les messages à la place de la variable {lien}.")

    objet_demande = forms.CharField(label="Objet", required=False)
    corps_demande = forms.CharField(label="Texte", required=False, widget=Editeur())
    objet_relance = forms.CharField(label="Objet", required=False)
    corps_relance = forms.CharField(label="Texte", required=False, widget=Editeur())
    objet_retard = forms.CharField(label="Objet", required=False)
    corps_retard = forms.CharField(label="Texte", required=False, widget=Editeur())

    def __init__(self, *args, **kwargs):
        super(Formulaire, self).__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = "verification_fiches_form"
        self.helper.form_method = "post"
        self.helper.form_class = "form-horizontal"
        self.helper.label_class = "col-md-4"
        self.helper.field_class = "col-md-8"

        for code, valeur in utils_verification_fiches.Get_parametres().items():
            if code in self.fields:
                self.fields[code].initial = valeur

        self.helper.layout = Layout(
            Commandes(annuler_url="{% url 'parametrage_toc' %}", ajouter=False),
            Fieldset("Règle du site",
                HTML("<p class='text-muted'>Les envois sont désactivés tant que cette case n'est pas cochée. "
                     "Relisez d'abord les textes ci-dessous : à la première exécution, toutes les familles "
                     "dont le séjour approche recevront un message.</p>"),
                Field("actif"),
                Field("delai_echeance"),
                Field("ouverture"),
                HTML("<p class='text-muted'>Exemple : avec 14 et 30, un séjour qui commence le 1er juillet "
                     "doit être vérifié pour le 17 juin, et la demande part le 18 mai.</p>"),
            ),
            Fieldset("Relances",
                Field("cadence_relance"),
                Field("cadence_relance_retard"),
                HTML("<p class='text-muted'>Les relances se poursuivent après la date limite, jusqu'au début "
                     "du séjour. Les messages partent de l'adresse d'expédition de la structure "
                     "qui organise l'activité.</p>"),
            ),
            Fieldset("Messages",
                Field("lien_portail"),
                HTML(AIDE_VARIABLES),
            ),
            Fieldset("Première demande",
                Field("objet_demande"),
                Field("corps_demande"),
            ),
            Fieldset("Relance avant la date limite",
                Field("objet_relance"),
                Field("corps_relance"),
            ),
            Fieldset("Relance après la date limite",
                Field("objet_retard"),
                Field("corps_retard"),
            ),
        )

    def clean(self):
        cleaned_data = super().clean()
        ouverture = cleaned_data.get("ouverture")
        if ouverture == 0:
            # Sans fenêtre d'ouverture, la demande partirait le jour même de la date limite
            self.add_error("ouverture", "La campagne doit s'ouvrir au moins un jour avant la date limite.")
        return cleaned_data
