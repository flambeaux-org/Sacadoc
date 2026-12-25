# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

"""Mise à jour de l'application.

Les versions sont publiées sous forme de releases GitHub (le message du tag sert de changelog)
et d'images de conteneur construites par la CI. L'application ne se met pas à jour elle-même :
elle dépose une demande (request.json) dans un répertoire partagé avec l'hôte
(settings.SACADOC_UPDATE_CONTROL_DIR). Un agent de l'hôte télécharge l'image, sauvegarde la base,
redémarre le conteneur, revient en arrière en cas d'échec, et écrit le résultat dans status.json.
"""

import datetime
import json
import logging
import os
import tempfile

import requests
from django.conf import settings
from django.core.cache import cache
from django.utils.html import format_html, format_html_join

from noethysweb import version

logger = logging.getLogger(__name__)

RELEASES_URL = "https://api.github.com/repos/flambeaux-org/Sacadoc/releases?per_page=30"
CACHE_KEY_RELEASES = "sacadoc_releases"
CACHE_TIMEOUT_RELEASES = 60 * 60
CACHE_TIMEOUT_ERREUR = 5 * 60

REQUEST_FILE = "request.json"
PROCESSING_FILE = "processing.json"
STATUS_FILE = "status.json"


def _fetch_releases():
    """Renvoie la liste des releases publiées (les plus récentes d'abord), ou None si GitHub est injoignable."""
    releases = cache.get(CACHE_KEY_RELEASES)
    if releases is not None:
        return releases or None

    logger.debug("Récupération des releases sur GitHub...")
    try:
        r = requests.get(RELEASES_URL, timeout=10, headers={"Accept": "application/vnd.github+json"})
        r.raise_for_status()
        releases = [release for release in r.json() if not release.get("draft") and not release.get("prerelease")]
    except (requests.exceptions.RequestException, ValueError) as err:
        logger.debug("Les releases n'ont pas pu être récupérées : %s", err)
        # Mémorise l'échec un court instant pour ne pas ralentir chaque page
        cache.set(CACHE_KEY_RELEASES, [], timeout=CACHE_TIMEOUT_ERREUR)
        return None

    cache.set(CACHE_KEY_RELEASES, releases, timeout=CACHE_TIMEOUT_RELEASES)
    return releases


def refresh_releases():
    """Vide le cache et interroge GitHub à nouveau. Renvoie False si GitHub est injoignable."""
    cache.delete(CACHE_KEY_RELEASES)
    return _fetch_releases() is not None


def _check_release(release, version_actuelle=None):
    """Renvoie le tag de la release s'il est plus récent que la version actuelle, sinon None."""
    version_actuelle = version_actuelle or version.VERSION
    tuple_online = version.GetVersionTuple(release.get("tag_name", ""))
    tuple_actuelle = version.GetVersionTuple(version_actuelle)
    if tuple_online is None or tuple_actuelle is None:
        return None
    if tuple_online <= tuple_actuelle:
        return None
    return release["tag_name"]


def search_update():
    """Renvoie le numéro de la version la plus récente si elle est plus récente que la version actuelle, sinon None."""
    if version.IsDevVersion():
        logger.debug("Version de développement, pas de recherche de mise à jour.")
        return None

    releases = _fetch_releases()
    if not releases:
        return None

    nouvelles = [release for release in releases if _check_release(release)]
    if not nouvelles:
        return None
    return max(nouvelles, key=lambda release: version.GetVersionTuple(release["tag_name"]))["tag_name"]


def Get_update_for_accueil(request=None):
    """Recherche si une nouvelle version est disponible (résultat mis en cache)."""
    return search_update()


def get_changelog():
    """Renvoie (nouvelle_version, changelog) : le changelog est construit à partir du texte des releases."""
    releases = _fetch_releases()
    if not releases:
        return None, format_html("{}", "Le changelog n'a pas pu être récupéré sur GitHub.")

    changelog = format_html_join(
        "\n\n",
        "<a href='{}' target='_blank' rel='noopener'>Version {}</a> - {}\n{}",
        (
            (
                release.get("html_url", ""),
                release.get("tag_name", ""),
                (release.get("published_at") or "")[:10],
                (release.get("body") or "").strip(),
            )
            for release in releases
        ),
    )
    return search_update(), changelog


def get_control_dir():
    return getattr(settings, "SACADOC_UPDATE_CONTROL_DIR", None)


def get_update_status():
    """Renvoie l'état de la dernière mise à jour, d'après les fichiers du répertoire de contrôle.

    state vaut : pending (demande déposée), running, success, rolled_back ou failed.
    """
    control_dir = get_control_dir()
    if not control_dir:
        return None

    if os.path.exists(os.path.join(control_dir, REQUEST_FILE)):
        return {"state": "pending"}

    try:
        with open(os.path.join(control_dir, STATUS_FILE), encoding="utf-8") as fichier:
            status = json.load(fichier)
    except FileNotFoundError:
        return None
    except (OSError, ValueError) as err:
        logger.warning("Fichier de statut de mise à jour illisible : %s", err)
        return None
    return status if isinstance(status, dict) else None


def is_update_in_progress():
    status = get_update_status()
    return bool(status and status.get("state") in ("pending", "running"))


def Update(utilisateur=None):
    """Demande à l'hôte d'installer la dernière version. Renvoie (succès, message)."""
    control_dir = get_control_dir()
    if not control_dir:
        return False, "La mise à jour depuis l'application n'est pas disponible sur cette installation."

    if is_update_in_progress():
        return False, "Une mise à jour est déjà en cours."

    nouvelle_version = search_update()
    if not nouvelle_version:
        return False, "Aucune nouvelle version disponible."

    demande = {
        "version": nouvelle_version,
        "requested_by": str(utilisateur) if utilisateur else None,
        "requested_at": datetime.datetime.now().isoformat(timespec="seconds"),
    }

    # Écriture atomique : l'agent de l'hôte ne doit jamais lire un fichier à moitié écrit
    try:
        fd, chemin_tmp = tempfile.mkstemp(dir=control_dir, prefix=".request-", suffix=".tmp")
        with os.fdopen(fd, "w", encoding="utf-8") as fichier:
            json.dump(demande, fichier)
        os.replace(chemin_tmp, os.path.join(control_dir, REQUEST_FILE))
    except OSError as err:
        logger.error("Impossible de déposer la demande de mise à jour : %s", err)
        return False, "Impossible de demander la mise à jour."

    logger.info("Mise à jour vers la version %s demandée par %s", nouvelle_version, demande["requested_by"])
    return True, f"Mise à jour vers la version {nouvelle_version} demandée. L'application va redémarrer dans quelques instants."
