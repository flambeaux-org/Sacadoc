# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import os
import re

# Numéro de version injecté lors du build de l'image (build-arg SACADOC_VERSION, issu du tag git).
# "0.0.0" désigne une version de développement : aucune recherche de mise à jour n'est faite.
VERSION = os.environ.get("SACADOC_VERSION", "0.0.0")

# Formats acceptés : numérotation historique (1.3.5.7.8) ou calendaire (2027.01.15, 2027.01.15-2).
# Doit rester identique à la regex du workflow de build et de l'agent de mise à jour (flbx-ansible).
VERSION_RE = re.compile(r"^\d+(\.\d+){1,4}(-\d+)?$")


def GetVersionTuple(version=""):
    """Renvoie un numéro de version au format tuple comparable, ou None si le format est invalide.

    Les versions calendaires sont toujours supérieures aux versions historiques : (2027, 1, 15) > (1, 3, 5, 7, 8).
    Un suffixe "-N" passe après la version sans suffixe : (2027, 1, 15) < (2027, 1, 15, 2).
    """
    if not version or not VERSION_RE.match(version):
        return None
    return tuple(int(part) for part in re.split(r"[.-]", version))


def IsDevVersion(version=None):
    """Vrai si l'application ne tourne pas depuis une image publiée (pas de mise à jour possible)."""
    tuple_version = GetVersionTuple(VERSION if version is None else version)
    return tuple_version is None or not any(tuple_version)
