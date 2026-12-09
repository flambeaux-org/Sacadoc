# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from crispy_forms.layout import HTML, Layout
from crispy_forms.bootstrap import Field

from parametrage.forms.articles import EXTRA_HTML, Formulaire as FormulaireBureau
from mobile.forms.base import Champs_oublies, Preselectionner_structure, Repli, Section


class Formulaire(FormulaireBureau):
    """ Même article, même validation : seule la disposition change """

    def __init__(self, *args, **kwargs):
        super(Formulaire, self).__init__(*args, **kwargs)
        # Disposition du bureau, pour savoir quels champs il affiche vraiment
        layout_bureau = self.helper.layout
        self.helper.form_id = "mobile_article_form"
        self.helper.form_class = ""           # pas de form-horizontal : une seule colonne
        self.helper.label_class = ""
        self.helper.field_class = ""
        self.helper.form_tag = False          # le gabarit fournit <form> et la barre d'action

        layout = Layout(
            Field("cropper_data"),
            Field("auteur", type="hidden"),
            Section("L'essentiel",
                Field("titre", placeholder="Titre de l'article"),
                Field("texte"),
            ),
            Section("Photo d'illustration",
                Field("type_image"),
                HTML("""
                    {% if form.instance.image %}
                        <div class="m-apercu"><img src="{{ form.instance.image.url }}" alt=""></div>
                    {% endif %}
                """),
                Field("image"),
                Field("image_article"),
            ),
            Repli("Qui le verra ?",
                Field("public"),
                Field("activites"),
                Field("groupes"),
                Field("periode"),
            ),
            Repli("Dates et apparence",
                Field("statut"),
                Field("date_debut"),
                Field("date_fin"),
                Field("couleur_fond"),
            ),
            Repli("Pièces jointes et album liés",
                Field("document"),
                Field("document_titre"),
                Field("album"),
                Field("sondage"),
            ),
            Repli("Fenêtre popup",
                Field("texte_popup"),
            ),
            Repli("Structure associée",
                Field("structure"),
            ),
        )
        oublies = Champs_oublies(self, layout, layout_bureau)
        if oublies:
            layout.append(Repli("Autres paramètres", *oublies))
        # EXTRA_HTML porte le recadrage d'image et l'affichage conditionnel : indispensable
        layout.append(HTML(EXTRA_HTML))
        self.helper.layout = layout
