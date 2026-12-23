"""Formules saisies par les utilisateurs : plus d'eval() libre.

[[...]] des modèles de documents et formules de l'état global des consommations passaient par
eval() : `[[__import__('os').system('...')]]` dans un modèle exécutait du code sur le serveur.
"""

import datetime
import types

import pytest

from consommations.utils.utils_impression_etat_global import Impression, Unite
from core.utils import utils_expression, utils_resolveur_formule

INJECTIONS = [
    "__import__('os').system('touch {fichier}')",
    "open('{fichier}', 'w')",
    "().__class__.__bases__[0].__subclasses__()",
    "(lambda: open('{fichier}', 'w'))()",
]


# --- Calcul arithmétique des modèles de documents -------------------------------------------

@pytest.mark.parametrize("texte,attendu", [("2*(3+4)", 14), ("10/4", 2.5), ("-3 + 1.5", -1.5), ("7 // 2 + 7 % 2", 4)])
def test_calcul_arithmetique(texte, attendu):
    assert utils_expression.Calculer_arithmetique(texte) == attendu


@pytest.mark.parametrize("texte", ["9**9**9", "abs(-1)", "x + 1", "'a' * 3"] + INJECTIONS)
def test_calcul_refuse_tout_sauf_l_arithmetique(texte, tmp_path):
    with pytest.raises((ValueError, SyntaxError)):
        utils_expression.Calculer_arithmetique(texte.format(fichier=tmp_path / "pirate"))
    assert not (tmp_path / "pirate").exists()


def test_resolveur_texte_calcule_toujours_les_montants():
    texte = "Total : [[{MONTANT}*2]]"
    assert utils_resolveur_formule.ResolveurTexte(texte, dictValeurs={"{MONTANT}": "10.00 €"}) == "Total : 20.00 €"


@pytest.mark.parametrize("injection", INJECTIONS)
def test_resolveur_texte_n_execute_pas_de_code(injection, tmp_path):
    texte = "[[%s]]" % injection.format(fichier=tmp_path / "pirate")
    assert utils_resolveur_formule.ResolveurTexte(texte, dictValeurs={}) == ""
    assert not (tmp_path / "pirate").exists()


# --- Formules de l'état global des consommations --------------------------------------------

def calcule(formule, unites=None):
    date = datetime.date(2026, 7, 1)
    faux_self = types.SimpleNamespace(dict_unites={date: unites or {}})
    return Impression.Calcule_formule(faux_self, formule=formule, date=date, debut=datetime.time(9, 0), fin=datetime.time(17, 30))


def test_formule_etat_global_duree():
    assert calcule("duree") == datetime.timedelta(hours=8, minutes=30)


def test_formule_etat_global_si_et_unites():
    unites = {"unite1": Unite(1, datetime.time(8, 0), datetime.time(12, 0))}
    formule = "SI(unite1 ET unite1.duree > datetime.timedelta(hours=3), unite1.duree, datetime.timedelta(0))"
    assert calcule(formule, unites) == datetime.timedelta(hours=4)
    assert calcule("SI(unite2, duree)") == datetime.timedelta(0)  # unité absente ce jour-là


@pytest.mark.parametrize("formule", INJECTIONS + ["duree.__class__", "datetime.datetime.now()", "SI.__globals__",
                                                  "'a' * (99999 * 99999 * 99999)"])
def test_formule_etat_global_refuse_le_code(formule, tmp_path):
    with pytest.raises(ValueError):
        calcule(formule.format(fichier=tmp_path / "pirate"))
    assert not (tmp_path / "pirate").exists()


def test_formule_etat_global_modulo_et_division_entiere():
    assert calcule("SI(7 % 2 == 1 ET 7 // 2 == 3, duree)") == datetime.timedelta(hours=8, minutes=30)
