#!/bin/bash
# Point d'entrée du conteneur : publie les fichiers statiques, applique les migrations, lance gunicorn.
set -euo pipefail

: "${SACADOC_STATIC_ROOT:?SACADOC_STATIC_ROOT doit pointer vers le volume des fichiers statiques}"

cd /app/noethysweb

# Fichiers statiques collectés au build -> volume servi par le WAF.
# Pas de suppression : les anciens fichiers hashés restent disponibles pour les pages en cache.
# Pas de "cp -a" : il copierait aussi le label SELinux des fichiers de l'image, qui porte les catégories
# MCS propres à ce conteneur, et le conteneur du WAF ne pourrait pas les lire. Les copies doivent garder
# le label partagé que le montage :z donne au volume.
cp -R --preserve=mode,timestamps /app/static-build/. "${SACADOC_STATIC_ROOT}/"
# Page d'erreur servie par nginx quand l'application ne répond pas : suit les versions de Sacadoc
cp /app/server_error.html "${SACADOC_STATIC_ROOT}/server_error.html"

python manage.py migrate --noinput
python manage.py createcachetable
python manage.py update_permissions

exec gunicorn -c gunicorn.conf.py
