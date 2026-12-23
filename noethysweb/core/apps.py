#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django.apps import AppConfig


class Core(AppConfig):
    name = 'core'
    # Pour personnaliser l'affichage dans admin
    verbose_name = "Utilisateurs"

    def ready(self):
        _force_email_backend()


def _force_email_backend():
    """Impose settings.SACADOC_FORCE_EMAIL_BACKEND à tous les envois d'emails.

    L'application choisit son backend (SMTP, Mailjet, Brevo...) d'après les adresses d'expédition
    enregistrées en base : changer EMAIL_BACKEND ne suffit pas à empêcher les envois réels.
    Tous les envois passent par django.core.mail.get_connection, qu'on remplace ici.
    """
    from django.conf import settings
    from django.core import mail

    backend_force = getattr(settings, "SACADOC_FORCE_EMAIL_BACKEND", None)
    if not backend_force or getattr(mail.get_connection, "_sacadoc_force", False):
        return

    get_connection_origine = mail.get_connection

    def get_connection(backend=None, fail_silently=False, **kwds):
        # Les paramètres propres au backend d'origine (hôte, clé d'API...) sont ignorés
        return get_connection_origine(backend=backend_force, fail_silently=fail_silently)

    get_connection._sacadoc_force = True
    mail.get_connection = get_connection


class CustomAuth(AppConfig):
    name = 'django.contrib.auth'
    # Pour personnaliser l'affichage dans admin
    verbose_name = "Groupes d'utilisateurs"