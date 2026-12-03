# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

"""
Cotisations sociales sur assiettes forfaitaires des animateurs et directeurs d'ACM.

Reprise du calcul du classeur "Budget" (onglet « Cotisations Sociales ») :
https://www.urssaf.fr/accueil/employeur/calculer-cotisations/base-de-calcul/bases-forfaitaires.html

  * l'assiette d'une fonction est un nombre de SMIC horaires, par semaine et/ou par jour ;
  * toute semaine entamée est due (15 jours = 3 semaines) ;
  * quand une fonction a les deux forfaits, on retient le moins coûteux des deux ;
  * la cotisation est l'assiette multipliée par le total des taux du barème.
"""

import decimal
import math

from django.db.models import F, Q

from core.models import BaremeUrssaf

CENT = decimal.Decimal("100")
ZERO = decimal.Decimal("0")


def _arrondi(montant):
    return decimal.Decimal(montant).quantize(decimal.Decimal("0.01"), rounding=decimal.ROUND_HALF_UP)


def Get_bareme(structure=None, annee=None):
    """ Barème le plus pertinent : celui de la structure s'il existe, sinon le barème commun """
    conditions = Q(structure__isnull=True)
    if structure:
        conditions |= Q(structure=structure)
    baremes = BaremeUrssaf.objects.filter(conditions)
    if annee:
        baremes = baremes.filter(annee__lte=annee)
    # Le barème propre à la structure prime sur le barème commun, à année égale
    return baremes.order_by("-annee", F("structure_id").desc(nulls_last=True)).first()


def Nbre_semaines(nbre_jours):
    """ Toute semaine entamée est due : 15 jours comptent pour 3 semaines """
    if not nbre_jours or nbre_jours <= 0:
        return 0
    return int(math.ceil(nbre_jours / 7))


def Calculer_ligne(ligne, bareme):
    """
    Cotisation d'une personne du registre.

    Renvoie None quand le calcul n'est pas possible (pas de fonction, pas de dates, ou
    fonction sans assiette forfaitaire paramétrée) ; la vue en fait un motif d'exclusion.
    """
    if not bareme or not ligne.fonction:
        return None
    nbre_jours = ligne.nbre_jours
    if not nbre_jours:
        return None

    coef_semaine = ligne.fonction.urssaf_smic_semaine or ZERO
    coef_jour = ligne.fonction.urssaf_smic_jour or ZERO
    if not coef_semaine and not coef_jour:
        return None

    nbre_semaines = Nbre_semaines(nbre_jours)
    assiettes = {}
    if coef_semaine:
        assiettes["semaine"] = coef_semaine * nbre_semaines * bareme.smic_horaire
    if coef_jour:
        assiettes["jour"] = coef_jour * nbre_jours * bareme.smic_horaire

    # Le classeur retient systématiquement le forfait le moins coûteux des deux
    base, assiette = min(assiettes.items(), key=lambda item: item[1])
    cotisation = assiette * bareme.taux_total / CENT
    # Les valeurs exactes servent aux totaux : on n'arrondit qu'une fois, à l'affichage,
    # sinon la somme de huit arrondis s'écarte du montant déclaré à l'URSSAF.
    return {
        "ligne": ligne,
        "nbre_jours": nbre_jours,
        "nbre_semaines": nbre_semaines,
        "base": base,
        "assiette_exacte": assiette,
        "cotisation_exacte": cotisation,
        "assiette": _arrondi(assiette),
        "cotisation": _arrondi(cotisation),
    }


def Calculer(lignes, bareme):
    """
    Coût URSSAF d'un registre, détaillé par fonction.

    Renvoie un dictionnaire prêt pour l'affichage : barème utilisé, une ligne par fonction,
    le total, et la liste des personnes non calculables avec leur motif.
    """
    resultat = {"bareme": bareme, "fonctions": [], "total": ZERO, "total_assiette": ZERO,
                "nbre_calcules": 0, "exclusions": []}
    if not bareme:
        return resultat

    details = {}
    for ligne in lignes:
        calcul = Calculer_ligne(ligne, bareme)
        if not calcul:
            resultat["exclusions"].append({"ligne": ligne, "motif": Motif_exclusion(ligne, bareme)})
            continue
        detail = details.setdefault(ligne.fonction_id, {
            "fonction": ligne.fonction, "nombre": 0, "nbre_jours": 0, "nbre_semaines": 0,
            "assiette": ZERO, "cotisation": ZERO, "bases": set()})
        detail["nombre"] += 1
        detail["nbre_jours"] += calcul["nbre_jours"]
        detail["nbre_semaines"] += calcul["nbre_semaines"]
        detail["assiette"] += calcul["assiette_exacte"]
        detail["cotisation"] += calcul["cotisation_exacte"]
        detail["bases"].add(calcul["base"])

    for detail in details.values():
        detail["base"] = "jour" if detail["bases"] == {"jour"} else ("semaine" if detail["bases"] == {"semaine"} else "mixte")
        resultat["total"] += detail["cotisation"]
        resultat["total_assiette"] += detail["assiette"]
        resultat["nbre_calcules"] += detail["nombre"]
        detail["assiette"] = _arrondi(detail["assiette"])
        detail["cotisation"] = _arrondi(detail["cotisation"])
        resultat["fonctions"].append(detail)

    resultat["fonctions"].sort(key=lambda detail: (detail["fonction"].ordre, detail["fonction"].nom))
    resultat["total"] = _arrondi(resultat["total"])
    resultat["total_assiette"] = _arrondi(resultat["total_assiette"])
    return resultat


def Motif_exclusion(ligne, bareme):
    if not ligne.fonction:
        return "Fonction non renseignée"
    if not ligne.nbre_jours:
        return "Dates d'arrivée et de départ incomplètes"
    if not (ligne.fonction.urssaf_smic_semaine or ligne.fonction.urssaf_smic_jour):
        return "Aucune assiette forfaitaire paramétrée pour la fonction « %s »" % ligne.fonction.nom
    return "Calcul impossible"
