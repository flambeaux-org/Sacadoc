#  Test settings — inherits from settings.py and overrides only what's needed for testing.
#  Never use this file in production.

import os

from noethysweb.settings import *  # noqa: F401, F403

SECRET_KEY = "test-secret-key-not-for-production-only-used-in-pytest"

# debug is false to mimic production behavior
DEBUG = False

# Named SQLite file so --reuse-db can reuse the schema across local runs.
# TEST_DB_NAME lets parallel local runs use separate files (absolute path or name in BASE_DIR).
_TEST_DB_NAME = os.path.join(BASE_DIR, os.environ.get("TEST_DB_NAME", "test.sqlite3"))  # noqa: F405

DATABASES = {
    "default": {
        "ENGINE": "django.db.backends.sqlite3",
        "NAME": _TEST_DB_NAME,
        "TEST": {
            "NAME": _TEST_DB_NAME,
        }
    }
}

# In-memory cache: the database cache from settings.py would require DB access in every test.
CACHES = {
    "default": {
        "BACKEND": "django.core.cache.backends.locmem.LocMemCache",
    },
}

# Use an in-memory email backend so no real emails are sent during tests.
EMAIL_BACKEND = "django.core.mail.backends.console.EmailBackend"

# Disable django-axes brute-force lockout — it would block repeated test logins.
AXES_ENABLED = False

# Remove axes from the authentication backend pipeline.
AUTHENTICATION_BACKENDS = [
    "core.backends.EmailModelBackend",
]

# Remove axes middleware (requires AXES_ENABLED or it raises an error).
MIDDLEWARE = [m for m in MIDDLEWARE if "axes" not in m]  # noqa: F405

# Speed up password hashing in tests (MD5 instead of bcrypt/PBKDF2).
PASSWORD_HASHERS = [
    "django.contrib.auth.hashers.MD5PasswordHasher",
]

STORAGES = {
    "staticfiles": {
        "BACKEND": "django.contrib.staticfiles.storage.StaticFilesStorage",
    },
}

STATICFILES_STORAGE = 'django.contrib.staticfiles.storage.StaticFilesStorage'

# Explicitly disable Turnstile captcha — settings_production.py (imported by base
# settings) may have re-enabled it. Must be set here, after the wildcard import.
TURNSTILE_ENABLE = False
