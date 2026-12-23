from django.core import mail as djangomail
from django.core.mail.backends.locmem import EmailBackend as LocmemBackend

from core.apps import _force_email_backend


def test_backend_impose_meme_si_un_autre_est_demande(settings, monkeypatch):
    monkeypatch.setattr(djangomail, "get_connection", djangomail.get_connection)
    settings.SACADOC_FORCE_EMAIL_BACKEND = "django.core.mail.backends.locmem.EmailBackend"
    _force_email_backend()

    connexion = djangomail.get_connection(
        backend="django.core.mail.backends.smtp.EmailBackend", host="smtp.exemple.org", port=587, username="u", password="p",
    )
    assert isinstance(connexion, LocmemBackend)

    djangomail.outbox = []
    djangomail.EmailMessage("Sujet", "Corps", "a@exemple.org", ["b@exemple.org"]).send()
    assert len(djangomail.outbox) == 1


def test_sans_reglage_rien_ne_change(settings, monkeypatch):
    origine = djangomail.get_connection
    monkeypatch.setattr(djangomail, "get_connection", origine)
    settings.SACADOC_FORCE_EMAIL_BACKEND = None
    _force_email_backend()
    assert djangomail.get_connection is origine
