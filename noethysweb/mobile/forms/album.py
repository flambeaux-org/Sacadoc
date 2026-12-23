# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django import forms
from crispy_forms.layout import Layout
from crispy_forms.bootstrap import Field

from parametrage.forms.albums import Formulaire_album as FormulaireBureau
from mobile.forms.base import Champs_oublies, Preselectionner_structure, Repli, Section


class SelectionMultipleFichiers(forms.ClearableFileInput):
    """ Un seul appui ouvre l'appareil photo ou la pellicule, et accepte plusieurs clichés """
    allow_multiple_selected = True


class Formulaire(FormulaireBureau):
    """ Album du bureau + envoi de plusieurs photos en une fois """

    # Champ neutre : un FileField rejetterait la liste de fichiers renvoyée par le
    # widget multiple. Les fichiers sont lus dans request.FILES par la vue.
    photos = forms.Field(
        label="Photos", required=False,
        widget=SelectionMultipleFichiers(attrs={"accept": "image/*"}),
        help_text="Choisissez plusieurs photos d'un coup, ou prenez-les sur le moment.")

    def __init__(self, *args, **kwargs):
        super(Formulaire, self).__init__(*args, **kwargs)
        # Disposition du bureau, pour savoir quels champs il affiche vraiment
        layout_bureau = self.helper.layout
        self.helper.form_id = "mobile_album_form"
        self.helper.form_class = ""
        self.helper.label_class = ""
        self.helper.field_class = ""
        self.helper.form_tag = False
        Preselectionner_structure(self)

        layout = Layout(
            Field("auteur", type="hidden"),
            Section("L'essentiel",
                Field("titre", placeholder="Ex : Journée du mardi"),
                Field("photos"),
            ),
            Repli("Description et structure",
                Field("description"),
                Field("structure"),
            ),
        )
        oublies = Champs_oublies(self, layout, layout_bureau)
        if oublies:
            layout.append(Repli("Autres paramètres", *oublies))
        self.helper.layout = layout

    def clean_photos(self):
        # FileField ne renvoie qu'un fichier : la liste complète est lue depuis request.FILES
        return self.cleaned_data.get("photos")
