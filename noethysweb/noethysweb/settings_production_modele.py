#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

#########################################################################################
#              FICHIER DE CONFIGURATION A MODIFIER SELON LES BESOINS
#
# Modèle du fichier settings_production.py monté par l'hôte dans le conteneur.
# Ne contient que ce qui est propre au serveur ou secret : les réglages communs
# (cache, sessions, expéditeur des emails...) sont dans settings.py.
# La base de données, les médias et les fichiers statiques sont définis par les
# variables d'environnement du conteneur (DATABASE_PATH, SACADOC_MEDIA_ROOT, SACADOC_STATIC_ROOT).
#
# Valeurs à personnaliser impérativement avant une mise en ligne :
# SECRET_KEY, ADMINS, ALLOWED_HOSTS, TURNSTILE_SITEKEY, TURNSTILE_SECRET
#
#########################################################################################

import os
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

#########################################################################################
# CLE SECRETE : Saisissez une clé aléatoire complexe de votre choix (50 caract. minimum)
#########################################################################################

SECRET_KEY = 'cle_secrete_a_modifier_imperativement'

#########################################################################################
# MODE DEMO : Pour désactiver des fonctionnalités
#########################################################################################

MODE_DEMO = False

#########################################################################################
# MODE DEBUG : Conserver False en production impérativement
#########################################################################################

DEBUG = False

#########################################################################################
# EMAILS : destinataires des rapports d'erreurs et serveur SMTP
#########################################################################################

ADMINS = [("Admin 1", "admin1@example.org"), ("Admin 2", "admin2@example.org")]
EMAIL_HOST = "host.containers.internal"

#########################################################################################
# URLS : à personnaliser selon les souhaits
# Il est fortement conseillé de définir une URL aléatoire pour le URL_GESTION
# Et de définir une URL un peu plus complexe pour le URL_BUREAU
#########################################################################################

URL_GESTION = "administrateur/"
URL_BUREAU = "utilisateur/"
URL_PORTAIL = ""
PORTAIL_ACTIF = True

#########################################################################################
# HOSTS : Saisissez les hosts autorisés (IP ou urls du serveur).
# Obligatoire pour fonctionner sur un serveur.
# Exemple : ALLOWED_HOSTS = ["127.0.0.1", "www.monsite.com"]
#########################################################################################

ALLOWED_HOSTS = ["sacadoc.flambeaux.org"]

#########################################################################################
# SECURITE : Les paramètres par défaut conviendront généralement.
# Nécessitent HTTPS : à ne pas reprendre dans settings.py (développement en http).
#########################################################################################

CSRF_COOKIE_SECURE = True
SESSION_COOKIE_SECURE = True
SECURE_BROWSER_XSS_FILTER = True
SECURE_CONTENT_TYPE_NOSNIFF = True
SECURE_SSL_REDIRECT = True
X_FRAME_OPTIONS = 'DENY'
# No HSTS : already sent by nginx
# SECURE_HSTS_SECONDS = 15768000
# SECURE_HSTS_INCLUDE_SUBDOMAINS = True
# SECURE_HSTS_PRELOAD = True

# CSP_REPORT_URI = ("https://csp report uri",)

#########################################################################################
# TURNSTILE : captcha Cloudflare
#########################################################################################

TURNSTILE_SITEKEY = '<your sitekey>'
TURNSTILE_SECRET = '<your secret key>'
TURNSTILE_ENABLE = True
