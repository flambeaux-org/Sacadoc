#!/bin/bash
# Point d'entrée du conteneur : publie les fichiers statiques, applique les migrations, lance gunicorn.
set -euo pipefail

: "${SACADOC_STATIC_ROOT:?SACADOC_STATIC_ROOT doit pointer vers le volume des fichiers statiques}"

cd /app/noethysweb

# Fichiers statiques collectés au build -> volume servi par le WAF.
# Pas de suppression : les anciens fichiers hashés restent disponibles pour les pages en cache.
cp -a /app/static-build/. "${SACADOC_STATIC_ROOT}/"
# Page d'erreur servie par nginx quand l'application ne répond pas : suit les versions de Sacadoc
cp /app/server_error.html "${SACADOC_STATIC_ROOT}/server_error.html"

python manage.py migrate --noinput
python manage.py update_permissions

exec gunicorn -c gunicorn.conf.py
