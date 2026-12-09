# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from crispy_forms.layout import HTML, Div, Hidden, Layout
from crispy_forms.bootstrap import Field, PrependedText

from core.widgets import Formset
from core.utils import utils_preferences
from comptabilite.forms.operations_tresorerie import Formulaire as FormulaireBureau
from mobile.forms.base import Champs_oublies, Section


class Formulaire(FormulaireBureau):
    """
    Opération de trésorerie au téléphone.

    Tout compte en comptabilité : aucun champ n'est relégué dans un repli. L'ordre suit
    le geste réel — on photographie le ticket, on tape le montant, on range.
    Le type (dépense ou recette) vient du bouton choisi dans le menu : il reste caché.
    """

    def __init__(self, *args, **kwargs):
        idcompte = kwargs.get("categorie")
        type_operation = kwargs.get("type")
        super(Formulaire, self).__init__(*args, **kwargs)
        if self.instance.pk:
            type_operation = self.instance.type

        # Disposition du bureau, pour savoir quels champs il affiche vraiment
        layout_bureau = self.helper.layout
        self.helper.form_id = "mobile_operation_form"
        self.helper.form_class = ""
        self.helper.label_class = ""
        self.helper.field_class = ""
        self.helper.form_tag = False

        if "montant" in self.fields:
            self.fields["montant"].widget.attrs.update({"inputmode": "decimal", "placeholder": "0,00"})
        if "libelle" in self.fields:
            self.fields["libelle"].widget.attrs.setdefault("placeholder", "Ex : courses Lidl")

        # Le justificatif d'abord : c'est la raison d'être de la saisie au téléphone
        essentiel = []
        if "document" in self.fields:
            essentiel.append(Field("document"))
        essentiel += [
            PrependedText("montant", utils_preferences.Get_symbole_monnaie()),
            Field("libelle"),
            Field("date"),
            Field("mode"),
        ]

        complements = [Field("avance"), Field("observation")]
        if "num_piece" in self.fields:
            complements.insert(0, Field("num_piece"))
        if "deductions" in self.fields:
            complements.append(Field("deductions"))

        layout = Layout(
            Hidden("compte", value=idcompte),
            Hidden("type", value=type_operation),
            Section("L'essentiel", *essentiel),
            Section("Ventilation",
                Div(Formset("formset_categories")),
                HTML('<p class="m-aide">Plusieurs catégories possibles : le total doit couvrir '
                     'le montant de l\'opération.</p>'),
            ),
            Section("Complément", *complements),
        )
        oublies = Champs_oublies(self, layout, layout_bureau)
        if oublies:
            layout.append(Section("Autres paramètres", *oublies))
        self.helper.layout = layout
