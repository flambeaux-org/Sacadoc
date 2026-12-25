#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import os

# Build paths inside the project like this: os.path.join(BASE_DIR, ...)
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))

# URLS
URL_GESTION = "administrateur/"
URL_BUREAU = "utilisateur/"
URL_PORTAIL = ""
PORTAIL_ACTIF = True

MODE_DEMO = False

# SECURITY WARNING: keep the secret key used in production secret!
SECRET_KEY = 'fdjsqfq543Z4645RFsdfSs564Z5-z(YZdqswFSDf'

# SECURITY WARNING: don't run with debug turned on in production!
DEBUG = False

ALLOWED_HOSTS = ["localhost"]

X_FRAME_OPTIONS = 'SAMEORIGIN'
CSRF_COOKIE_SAMESITE = 'Strict'
SESSION_COOKIE_AGE = 60*60*12 # 12 heures
SESSION_EXPIRE_AT_BROWSER_CLOSE = True
LOGIN_REDIRECT_URL = "accueil"
# LOGIN_URL = "connexion"
# LOGOUT_REDIRECT_URL = "connexion"

# AXES
AXES_FAILURE_LIMIT = 10
AXES_COOLOFF_TIME = 1
AXES_LOCKOUT_URL = '/locked'
AXES_IPWARE_PROXY_COUNT = 1
AXES_META_PRECEDENCE_ORDER = [
    'HTTP_X_FORWARDED_FOR',
    'REMOTE_ADDR'
]

# UPLOAD PHOTOS
UPLOAD_FORM_PARALLEL_UPLOAD = False
UPLOAD_FORM_MAX_FILE_SIZE_MB = 10
UPLOAD_FORM_ALLOWED_FILE_TYPES = ".jpg .jpeg .png .gif .bmp .tif .tiff .pic .doc .docx .odt .dot .xls .xlsx .pdf .dwg .dxf .txt .mp4"
MY_UPLOAD_FORM_ACCEPT = "image/*"
MY_UPLOAD_FORM_MAX_IMAGE_SIZE = 1920

# DIVERS
DEFAULT_AUTO_FIELD = 'django.db.models.AutoField'
AUTH_USER_MODEL = 'core.Utilisateur'
DUREE_VALIDITE_MDP = 60*60*24*30
CORRECTEUR_JOURS_RETROACTION = 30

# CONFIGURATION ACCUEIL
CONFIG_ACCUEIL_DEFAUT = [
    [[8, "notes"], [4, "messages"]],
]

# Application definition
INSTALLED_APPS = [
    'django.contrib.admin',
    # 'django.contrib.auth',
    'core.apps.CustomAuth',
    'django.contrib.contenttypes',
    'django.contrib.sessions',
    'django.contrib.messages',
    'django.contrib.staticfiles',

    # Apps
    'core.apps.Core',
    'parametrage.apps.Parametrage',
    'fiche_famille.apps.FicheFamille',
    'fiche_individu.apps.FicheIndividu',
    'individus.apps.Individus',
    'locations.apps.Locations',
    'cotisations.apps.Cotisations',
    'consommations.apps.Consommations',
    'facturation.apps.Facturation',
    'outils.apps.Outils',
    'reglements.apps.Reglements',
    'comptabilite.apps.Comptabilite',
    'collaborateurs.apps.Collaborateurs',
    'aide.apps.Aide',
    'mobile.apps.Mobile',
    'portail.apps.Portail',

    # Autres librairies
    'datatableview',
    'crispy_forms',
    'django_select2',
    'django_summernote',
    'anymail',
    'formtools',
    'axes',
    'turnstile',
    'django_extensions',
    'upload_form',
    'dbbackup',
    'django_crontab',
    'django_cleanup.apps.CleanupConfig',
    
    # Two-Factor Authentication
    'django_otp',
    'django_otp.plugins.otp_totp',
    'django_otp.plugins.otp_static',
]

# import crispy_forms
# if int(crispy_forms.__version__.split(".")[0]) >= 2:
#     INSTALLED_APPS.append("crispy_bootstrap4")

# Liste des plugins
PLUGINS = []

# Ajouté pour permettre l'affichage de la debugtoolbar
INTERNAL_IPS = [
    '127.0.0.1',
]

MIDDLEWARE = [
    'noethysweb.log.StoreUidMiddleware',
    'django.middleware.security.SecurityMiddleware',
    'django.contrib.sessions.middleware.SessionMiddleware',
    'django.middleware.locale.LocaleMiddleware',
    'django.middleware.common.CommonMiddleware',
    'django.middleware.csrf.CsrfViewMiddleware',
    'django.contrib.auth.middleware.AuthenticationMiddleware',
    'django_otp.middleware.OTPMiddleware',
    'django.contrib.messages.middleware.MessageMiddleware',
    'django.middleware.clickjacking.XFrameOptionsMiddleware',
    'csp.middleware.CSPMiddleware',
    'axes.middleware.AxesMiddleware',
    'noethysweb.middleware.CustomMiddleware',
    'noethysweb.middleware.TwoFactorAuthMiddleware',
    'noethysweb.middleware.UserInHeaderMiddleware',
]

ROOT_URLCONF = 'noethysweb.urls'

TEMPLATES = [
    {
        'BACKEND': 'django.template.backends.django.DjangoTemplates',
        'DIRS': [],
        'APP_DIRS': True,
        'OPTIONS': {
            'context_processors': [
                'django.template.context_processors.debug',
                'django.template.context_processors.request',
                'django.contrib.auth.context_processors.auth',
                'django.contrib.messages.context_processors.messages',
                'django.template.context_processors.media',
            ],
        },
    },
]

WSGI_APPLICATION = 'noethysweb.wsgi.application'

AUTHENTICATION_BACKENDS = [
    'axes.backends.AxesBackend',
    'core.backends.EmailModelBackend',
]

# Database
DATABASE_PATH = os.environ.get("DATABASE_PATH", default=os.path.join(BASE_DIR, '..', 'db.sqlite3'))
DATABASES = {
    'default': {
        'ENGINE': 'django.db.backends.sqlite3',
        'NAME': DATABASE_PATH,
        'OPTIONS': {'timeout': 20},  # secondes d'attente d'un verrou (5 par défaut)
    }
}

# Cache en base (table créée par "manage.py createcachetable", lancé au démarrage du conteneur)
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.db.DatabaseCache",
        "LOCATION": "cache",
    },
}

# Emails
EMAIL_TIMEOUT = 30
DEFAULT_FROM_EMAIL = "noreply-sacadoc@flambeaux.org"
SERVER_EMAIL = DEFAULT_FROM_EMAIL

# Password validation
AUTH_PASSWORD_VALIDATORS = [
    {'NAME': 'django.contrib.auth.password_validation.UserAttributeSimilarityValidator',},
    {'NAME': 'django.contrib.auth.password_validation.MinimumLengthValidator',},
    {'NAME': 'django.contrib.auth.password_validation.CommonPasswordValidator',},
    {'NAME': 'django.contrib.auth.password_validation.NumericPasswordValidator',},
]

# Internationalization
LANGUAGE_CODE = 'fr'
TIME_ZONE = 'Europe/Paris'
USE_I18N = True
USE_L10N = True
USE_TZ = False
DATE_FORMAT = "d/m/Y"
TELEPHONE_FORMAT_FR = True
LANGUAGES = (
    ("en", "English"),
    ("fr", "Français"),
)
LOCALE_PATHS = (
    os.path.join(BASE_DIR, "locale"),
)

# URL publique pour accéder aux fichiers statiques
STATIC_ROOT = os.path.join(BASE_DIR, 'static')
STATIC_URL = '/static/'
STATICFILES_STORAGE = 'noethysweb.storage.ForgivingManifestStaticFilesStorage'

# Media (uploads)
MEDIA_URL = '/media/'
MEDIA_ROOT = os.path.join(BASE_DIR, 'media')

# Crispy forms
CRISPY_ALLOWED_TEMPLATE_PACKS = "bootstrap4"
CRISPY_TEMPLATE_PACK = 'bootstrap4'

# Summernote
SUMMERNOTE_THEME = 'bs4'

# Django-resize
DJANGORESIZED_DEFAULT_SIZE = [1024, 1024]
DJANGORESIZED_DEFAULT_QUALITY = 75
DJANGORESIZED_DEFAULT_KEEP_META = False
DJANGORESIZED_DEFAULT_FORCE_FORMAT = "WEBP"
DJANGORESIZED_DEFAULT_FORMAT_EXTENSIONS = {'JPEG': ".jpg", 'PNG': ".png", "WEBP": ".webp"}
DJANGORESIZED_DEFAULT_NORMALIZE_ROTATION = True

# Logging
LOGGING = {
    'version': 1,
    'disable_existing_loggers': False,
    'formatters': {
        'complet': {
            'format': '[{levelname} {asctime} {module}]  {message} uid={request_uid}',
            'style': '{',
        },
        'simple': {
            'format': '{levelname} {message}',
            'style': '{',
        },
        'json': {
            'class': 'noethysweb.log.JsonFormatter'
        }
    },
    'filters': {
        'require_debug_true': {
            '()': 'django.utils.log.RequireDebugTrue',
        },
        'require_debug_false': {
            '()': 'django.utils.log.RequireDebugFalse'
        },
        'request_uid': {
            '()': 'noethysweb.log.RequestUIDFilter'
        },
    },
    'handlers': {
        'console': {
            'level': 'DEBUG',
            'filters': ['require_debug_true', 'request_uid'],
            'class': 'logging.StreamHandler',
            'formatter': 'complet',
        },
        'file': {
            'level': 'DEBUG',
            'filters': ['request_uid'],
            'class': 'logging.handlers.RotatingFileHandler',
            'formatter': 'complet',
            'filename': os.environ.get('DEBUG_LOG_FILE', default=os.path.join(BASE_DIR, '..', 'debug.log')),
            'backupCount': 10,
            'maxBytes': 5242880, # 5*1024*1024 bytes (5MB)
        },
        'json_file': {
            'level': 'DEBUG',
            'filters': ['request_uid'],
            "class": "logging.FileHandler",
            'filename': os.environ.get('DEBUG_JSON_LOG_FILE', default=os.path.join(BASE_DIR, '..', 'debug_json.log')),
            'formatter': 'json',
        },
        'mail_admins': {
            'level': 'ERROR',
            'filters': ['require_debug_false'],
            'class': 'django.utils.log.AdminEmailHandler',
            'include_html': True,
        },
    },
    'loggers': {
        # Retire les handlers par défaut de Django (sinon mails d'erreur en double) :
        # tout passe par root.
        'django': {
            'handlers': [],
            'level': 'INFO',
            'propagate': True,
        },
    },
    'root': {
        'handlers': ['console', 'file', 'mail_admins', 'json_file'],
        'level': 'DEBUG',
    },
}

CSP_DEFAULT_SRC = (
    "'self'",
    "https://api-adresse.data.gouv.fr/",
)

CSP_IMG_SRC = (
    "'self'",
    "data:",
    "https://*.openstreetmap.org",
    "https://api-adresse.data.gouv.fr/",
)

CSP_FONT_SRC = (
    "'self'",
    "data:",
    "https://fonts.gstatic.com",
)

CSP_STYLE_SRC = (
    "'self'",
    "'unsafe-inline'",
    "https://fonts.googleapis.com",
    "https://cdnjs.cloudflare.com",
)

CSP_SCRIPT_SRC = (
    "'self'",
    "'unsafe-inline'",
    "https://ajax.googleapis.com",
    "https://cdnjs.cloudflare.com",
    "https://cdn.jsdelivr.net",
    "https://challenges.cloudflare.com",
)

CSP_FRAME_SRC = (
    "'self'",
    "https://www.youtube.com",
    "https://www.youtube-nocookie.com",
    "https://docs.google.com",
    "https://challenges.cloudflare.com",
)

CSP_FRAME_ANCESTORS = (
    "'self'",
)

# Turnstile Captcha
TURNSTILE_SITEKEY = '1x00000000000000000000AA'
TURNSTILE_SECRET = '1x0000000000000000000000000000000AA'
TURNSTILE_ENABLE = False

# Chargement des settings de production
try:
    from .settings_production import *
except ImportError as err:
    # Dans le conteneur, settings_production.py est monté par l'hôte : son absence est une erreur
    # (sinon l'application démarrerait avec la SECRET_KEY de développement)
    if os.environ.get("SACADOC_REQUIRE_PRODUCTION_SETTINGS") == "1":
        raise
    print("Settings en production non trouvés : Utilisation des settings par défaut.")

# Surcharges par variables d'environnement, définies par le conteneur (prioritaires sur settings_production)
if os.environ.get("DATABASE_PATH"):
    DATABASES["default"]["NAME"] = os.environ["DATABASE_PATH"]
if os.environ.get("SACADOC_MEDIA_ROOT"):
    MEDIA_ROOT = os.environ["SACADOC_MEDIA_ROOT"]
if os.environ.get("SACADOC_STATIC_ROOT"):
    STATIC_ROOT = os.environ["SACADOC_STATIC_ROOT"]
# Backend imposé à TOUS les envois d'emails, quelle que soit l'adresse d'expédition configurée en base
# (ex. "django.core.mail.backends.filebased.EmailBackend" sur une instance de test avec des données réelles).
# Voir core/apps.py.
SACADOC_FORCE_EMAIL_BACKEND = os.environ.get("SACADOC_FORCE_EMAIL_BACKEND")
if SACADOC_FORCE_EMAIL_BACKEND:
    EMAIL_BACKEND = SACADOC_FORCE_EMAIL_BACKEND
    EMAIL_FILE_PATH = os.environ.get("SACADOC_EMAIL_FILE_PATH", os.path.join(os.path.dirname(MEDIA_ROOT), "emails"))
# Répertoire partagé avec l'agent de mise à jour de l'hôte (voir outils/utils/utils_update.py)
SACADOC_UPDATE_CONTROL_DIR = os.environ.get("SACADOC_UPDATE_CONTROL_DIR")

# Intégration des plugins
for nom_plugin in PLUGINS:
    INSTALLED_APPS.append("plugins.%s.apps.%s" % (nom_plugin, nom_plugin))

# Activation de la debug_toolbar si debug
ENABLE_DEBUG_TOOLBAR = False
if DEBUG:
    ENABLE_DEBUG_TOOLBAR = True
    MIDDLEWARE.insert(0, "debug_toolbar.middleware.DebugToolbarMiddleware")
    INSTALLED_APPS.append("debug_toolbar")
