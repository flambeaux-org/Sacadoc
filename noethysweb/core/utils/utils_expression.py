# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

""" Évaluation des formules saisies par les utilisateurs, sans eval() libre (pas d'accès à Python) """

import ast
import operator

OPERATEURS_ARITHMETIQUES = {
    ast.Add: operator.add, ast.Sub: operator.sub, ast.Mult: operator.mul,
    ast.Div: operator.truediv, ast.FloorDiv: operator.floordiv, ast.Mod: operator.mod,
}
OPERATEURS_UNAIRES = {ast.UAdd: operator.pos, ast.USub: operator.neg}


def Calculer_arithmetique(texte):
    """ Calcule une expression faite uniquement de nombres, + - * / // % et parenthèses (ValueError sinon) """
    def calculer(noeud):
        if isinstance(noeud, ast.Expression):
            return calculer(noeud.body)
        if isinstance(noeud, ast.Constant) and type(noeud.value) in (int, float):
            return noeud.value
        if isinstance(noeud, ast.BinOp) and type(noeud.op) in OPERATEURS_ARITHMETIQUES:
            return OPERATEURS_ARITHMETIQUES[type(noeud.op)](calculer(noeud.left), calculer(noeud.right))
        if isinstance(noeud, ast.UnaryOp) and type(noeud.op) in OPERATEURS_UNAIRES:
            return OPERATEURS_UNAIRES[type(noeud.op)](calculer(noeud.operand))
        raise ValueError("Élément interdit dans un calcul : %s" % type(noeud).__name__)
    return calculer(ast.parse(texte.strip(), mode="eval"))


NOEUDS_AUTORISES = (
    ast.Expression, ast.BoolOp, ast.And, ast.Or, ast.UnaryOp, ast.Not, ast.UAdd, ast.USub,
    ast.BinOp, ast.Add, ast.Sub, ast.Mult, ast.Div, ast.FloorDiv, ast.Mod, ast.Compare, ast.Eq, ast.NotEq, ast.Lt, ast.LtE, ast.Gt, ast.GtE,
    ast.Constant, ast.Name, ast.Load, ast.Attribute, ast.Call, ast.keyword,
)


def Compiler_formule(texte, noms, appels):
    """ Compile une formule après vérification de son arbre : seuls les noms de `noms`, les appels de `appels`
    (noms ou chemins 'module.fonction') et des attributs sans '_' en tête sont acceptés. ValueError sinon. """
    arbre = ast.parse(texte.strip(), mode="eval")

    def chemin(noeud):
        if isinstance(noeud, ast.Name):
            return noeud.id
        if isinstance(noeud, ast.Attribute):
            return "%s.%s" % (chemin(noeud.value), noeud.attr)
        raise ValueError("Appel interdit")

    for noeud in ast.walk(arbre):
        if not isinstance(noeud, NOEUDS_AUTORISES):
            raise ValueError("Élément interdit dans une formule : %s" % type(noeud).__name__)
        # Pas de texte : 'a' * 10**15 suffirait à épuiser la mémoire du serveur
        if isinstance(noeud, ast.Constant) and not (noeud.value is None or type(noeud.value) in (int, float, bool)):
            raise ValueError("Constante interdite dans une formule : %r" % noeud.value)
        if isinstance(noeud, ast.Name) and noeud.id not in noms:
            raise ValueError("Nom inconnu dans une formule : %s" % noeud.id)
        if isinstance(noeud, ast.Attribute) and noeud.attr.startswith("_"):
            raise ValueError("Attribut interdit dans une formule : %s" % noeud.attr)
        if isinstance(noeud, ast.Call) and chemin(noeud.func) not in appels:
            raise ValueError("Fonction interdite dans une formule")
    return compile(arbre, "<formule>", "eval")


def Evaluer_formule(texte, variables, appels):
    """ Évalue une formule vérifiée par Compiler_formule, sans builtins Python """
    code = Compiler_formule(texte, noms=set(variables), appels=appels)
    return eval(code, {"__builtins__": {}}, dict(variables))
