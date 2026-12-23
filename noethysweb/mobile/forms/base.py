# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

"""
Outils communs aux formulaires mobiles.

Le principe : on hérite du formulaire du bureau — donc de tous ses champs, de son
`clean()` et de son `save()` — et on ne remplace que la disposition. Rien n'est retiré,
l'écran est seulement réorganisé pour le pouce : une colonne, l'essentiel visible,
le reste dans des blocs repliables.
"""

from crispy_forms.layout import HTML, Div, Field, Fieldset


def Section(titre, *champs):
    """ Bloc blanc toujours ouvert """
    return Fieldset(titre, *champs, css_class="m-section")


def Repli(titre, *champs, **kwargs):
    """
    Bloc repliable en <details> natif : pas de JavaScript, et l'état reste correct
    même si le navigateur du téléphone bloque les scripts.
    """
    ouvert = " open" if kwargs.get("ouvert") else ""
    return Div(
        HTML('<details class="m-repli"%s><summary>%s</summary><div class="m-section">' % (ouvert, titre)),
        *champs,
        HTML("</div></details>")
    )


def Champs_du_layout(layout):
    """
    Noms de champs déjà placés dans une disposition crispy.

    Hidden() porte son nom dans `name` et non dans `fields` : sans ce cas, les champs
    cachés étaient considérés comme absents et réapparaissaient en clair dans le bloc
    de rattrapage — le type d'opération redemandé alors qu'il vient du menu.
    """
    noms = set()

    def parcourir(element):
        if isinstance(element, str):
            noms.add(element)
            return
        nom = getattr(element, "name", None)
        if isinstance(nom, str):
            noms.add(nom)
        for enfant in getattr(element, "fields", []) or []:
            parcourir(enfant)

    for element in layout.fields:
        parcourir(element)
    return noms


def Preselectionner_structure(form):
    """
    Pré-remplit la structure quand l'utilisateur n'en a qu'une.

    Le champ est obligatoire pour les non-superusers et se trouve dans un bloc replié :
    sans ça, l'enregistrement échouait sans que la cause soit visible à l'écran.
    """
    champ = form.fields.get("structure")
    if not champ or getattr(form.instance, "structure_id", None):
        return
    structures = list(champ.queryset[:2])
    if len(structures) != 1:
        return
    form.initial.setdefault("structure", structures[0].pk)
    # Sur un formulaire envoyé, `initial` ne sert plus : on complète la donnée reçue
    if form.is_bound and not form.data.get(form.add_prefix("structure")):
        form.data = form.data.copy()
        form.data[form.add_prefix("structure")] = structures[0].pk


def Champs_oublies(form, layout, layout_bureau=None):
    """
    Champs que le bureau affiche mais que la disposition mobile a oubliés.

    Garde-fou : un champ ajouté plus tard au formulaire du bureau réapparaît
    automatiquement sur le téléphone au lieu d'être silencieusement perdu.

    Un champ absent des deux dispositions est masqué volontairement — `present_debut`
    et `present_fin` sont pilotés par le champ « période » — et le faire réapparaître
    au téléphone serait une régression, pas une sécurité.
    """
    places = Champs_du_layout(layout)
    oublies = [nom for nom in form.fields if nom not in places]
    if layout_bureau is not None:
        affiches_par_le_bureau = Champs_du_layout(layout_bureau)
        oublies = [nom for nom in oublies if nom in affiches_par_le_bureau]
    return [Field(nom) for nom in oublies]
