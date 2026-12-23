# -*- coding: utf-8 -*-
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

"""Insertion de questions issues de la bibliothèque de questions standards.

Une question standard est un modèle : l'insertion en fait une copie indépendante dans un
questionnaire ou dans un formulaire. Les deux destinations partagent les mêmes types de
réponse (LISTE_CONTROLES_QUESTIONNAIRES), seules les contraintes de rattachement diffèrent.
"""

import logging
from django.db.models import Max, Q
from core.models import (
    QuestionStandard, QuestionnaireQuestion, SondageQuestion, Famille, Individu,
)
from core.utils import utils_questionnaires

logger = logging.getLogger(__name__)


def Normaliser_choix(controle, choix):
    """ Applique les mêmes règles que la saisie manuelle d'une question de questionnaire.

    Les listes à choix reçoivent un "RAS" de repli, et la sélection OUI/NON a des choix
    imposés (cf. Formulaire.clean() dans parametrage/forms/questionnaires.py).
    """
    if controle == "liste_coches_ouinon":
        return "OUI;NON"
    if controle in ("liste_deroulante", "liste_coches"):
        liste = [c.strip() for c in (choix or "").split(";") if c.strip()]
        if "RAS" not in liste:
            liste.append("RAS")
        return ";".join(liste)
    return choix


def Get_questions_disponibles(usage, user=None, structure=None):
    """ Questions standards proposables pour un usage donné ("questionnaires" ou "formulaires").

    Une question sans structure est commune à toutes les structures.
    """
    conditions = Q(**{"pour_%s" % usage: True})
    if structure:
        conditions &= Q(structure__isnull=True) | Q(structure=structure)
    elif user and not user.is_staff:
        conditions &= Q(structure__isnull=True) | Q(structure__in=user.structures.all())
    return QuestionStandard.objects.filter(conditions).order_by("ordre", "label")


def Inserer_dans_questionnaire(questions_standards=None, categorie="individu", structure=None, activite=None):
    """ Recopie des questions standards dans un questionnaire.

    Comme pour une saisie manuelle, les réponses vides sont créées pour toutes les fiches
    existantes, sinon la question n'apparaîtrait pas sur les fiches déjà enregistrées.
    """
    ordre = QuestionnaireQuestion.objects.filter(categorie=categorie).aggregate(Max("ordre"))["ordre__max"] or 0

    questions_creees = []
    for question_standard in questions_standards or []:
        ordre += 1
        question = QuestionnaireQuestion.objects.create(
            categorie=categorie,
            ordre=ordre,
            label=question_standard.label,
            controle=question_standard.controle,
            choix=Normaliser_choix(question_standard.controle, question_standard.choix),
            texte_aide=question_standard.texte_aide,
            structure=structure or question_standard.structure,
            activite=activite,
            visible=True,
            visible_portail=True,
            visible_fiche_renseignement=True,
        )
        questions_creees.append(question)

    if questions_creees:
        if categorie == "famille":
            liste_instances = Famille.objects.all()
        elif categorie == "individu":
            liste_instances = Individu.objects.all()
        else:
            liste_instances = []
        if liste_instances:
            for question in questions_creees:
                utils_questionnaires.Creation_reponses(categorie=categorie, liste_instances=liste_instances, question=question)

    logger.debug("Insertion de %d question(s) standard(s) dans le questionnaire %s", len(questions_creees), categorie)
    return questions_creees


def Inserer_dans_formulaire(questions_standards=None, page=None):
    """ Recopie des questions standards dans une page de formulaire """
    ordre = SondageQuestion.objects.filter(page=page).aggregate(Max("ordre"))["ordre__max"] or 0

    questions_creees = []
    for question_standard in questions_standards or []:
        ordre += 1
        questions_creees.append(SondageQuestion.objects.create(
            page=page,
            ordre=ordre,
            label=question_standard.label,
            controle=question_standard.controle,
            choix=Normaliser_choix(question_standard.controle, question_standard.choix),
            texte_aide=question_standard.texte_aide,
            obligatoire=question_standard.obligatoire,
        ))

    logger.debug("Insertion de %d question(s) standard(s) dans la page %s", len(questions_creees), page)
    return questions_creees
