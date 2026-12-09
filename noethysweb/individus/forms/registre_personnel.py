# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django import forms
from django.db.models import Q
from django.forms import ModelForm
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Fieldset, Div, HTML
from crispy_forms.bootstrap import Field
from core.forms.base import FormulaireBase
from core.utils.utils_commandes import Commandes
from core.models import RegistrePersonnelLigne, RegistrePersonnelFonction, RegistrePersonnelQualification
from core.widgets import DatePickerWidget


class FormulaireLigne(FormulaireBase, ModelForm):
    """ Une personne du registre. Les champs sont ceux des colonnes du classeur Excel. """

    class Meta:
        model = RegistrePersonnelLigne
        fields = [
            "declare", "ordre", "nom", "nom_marital", "surnom", "prenom", "sexe", "date_naissance",
            "departement_naissance", "lieu_naissance", "pays_naissance", "nationalite",
            "situation_famille", "profession", "adresse", "code_postal", "ville", "tel_mobile", "mail",
            "date_arrivee", "date_depart", "fonction", "qualification", "qualification_complementaire",
            "num_secu", "stop_abus", "observations",
        ]
        widgets = {
            "date_naissance": DatePickerWidget(),
            "date_arrivee": DatePickerWidget(),
            "date_depart": DatePickerWidget(),
        }

    def __init__(self, *args, **kwargs):
        self.registre = kwargs.pop("registre", None)
        super(FormulaireLigne, self).__init__(*args, **kwargs)

        if self.registre and not self.instance.pk:
            self.instance.registre = self.registre

        # Les listes sont paramétrables : on ne propose que celles accessibles à l'utilisateur
        condition = Q(structure__isnull=True)
        if self.request:
            condition |= Q(structure__in=self.request.user.structures.all())
        self.fields["fonction"].queryset = RegistrePersonnelFonction.objects.filter(condition)
        self.fields["fonction"].empty_label = "---"
        self.fields["qualification"].queryset = RegistrePersonnelQualification.objects.filter(
            condition, ~Q(categorie=RegistrePersonnelQualification.CATEGORIE_COMPLEMENTAIRE))
        self.fields["qualification"].empty_label = "---"
        self.fields["qualification_complementaire"].queryset = RegistrePersonnelQualification.objects.filter(
            condition, categorie=RegistrePersonnelQualification.CATEGORIE_COMPLEMENTAIRE)
        self.fields["qualification_complementaire"].empty_label = "---"

        self.helper = FormHelper()
        self.helper.form_id = "registre_personnel_ligne_form"
        self.helper.form_method = "post"
        self.helper.form_class = "form-horizontal"
        self.helper.label_class = "col-md-3"
        self.helper.field_class = "col-md-9"
        self.helper.layout = Layout(
            Commandes(annuler_url="{% url 'registre_personnel' categorie=categorie %}"),
            Fieldset("Identité",
                Field("nom"), Field("nom_marital"), Field("surnom"), Field("prenom"),
                Field("sexe"), Field("date_naissance"), Field("departement_naissance"),
                Field("lieu_naissance"), Field("pays_naissance"), Field("nationalite"),
                Field("situation_famille"), Field("profession"),
            ),
            Fieldset("Coordonnées",
                Field("adresse"), Field("code_postal"), Field("ville"),
                Field("tel_mobile"), Field("mail"),
            ),
            Fieldset("Séjour",
                Field("date_arrivee"), Field("date_depart"),
                Field("fonction"), Field("qualification"), Field("qualification_complementaire"),
            ),
            Fieldset("Divers",
                Field("num_secu"), Field("declare"), Field("stop_abus"),
                Field("ordre"), Field("observations"),
            ),
        )

    def clean(self):
        cleaned_data = super(FormulaireLigne, self).clean()
        date_arrivee = cleaned_data.get("date_arrivee")
        date_depart = cleaned_data.get("date_depart")
        if date_arrivee and date_depart and date_depart < date_arrivee:
            self.add_error("date_depart", "La date de départ doit être postérieure à la date d'arrivée.")
        return cleaned_data


class FormulaireRecherche(forms.Form):
    """ Recherche d'un individu d'une famille pour pré-remplir une ligne du registre """
    recherche = forms.CharField(label="Nom ou prénom", required=False, max_length=100,
                                widget=forms.TextInput(attrs={"placeholder": "Saisissez un nom ou un prénom..."}))
