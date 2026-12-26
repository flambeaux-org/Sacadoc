"""Pièces jointes des mails : aucun fichier hors du répertoire media ne doit pouvoir être joint.

L'éditeur d'emails express acceptait le nom du document joint envoyé par le client, puis
l'ouvrait par MEDIA_ROOT + "/" + nom : "../settings_production.py" partait par mail.
"""

import json

import pytest
from django.core.cache import cache
from django.core.mail import EmailMultiAlternatives

from core.models import Destinataire, DocumentJoint, Mail, PieceJointe
from core.utils import utils_fichiers
from outils.utils import utils_email
from tests.unit.factories import AdresseMailFactory, FamilleFactory, OrganisateurFactory, UtilisateurFactory

URL_EDITEUR = "/utilisateur/outils/get_view_editeur_email"


@pytest.fixture
def media(settings, tmp_path):
    """ MEDIA_ROOT dans tmp, avec un document temporaire légitime et un secret à côté du média """
    settings.MEDIA_ROOT = str(tmp_path / "media")
    (tmp_path / "media" / "temp").mkdir(parents=True)
    (tmp_path / "media" / "temp" / "facture.pdf").write_bytes(b"%PDF facture")
    (tmp_path / "secret.txt").write_text("SECRET_KEY")
    return tmp_path


# --- Get_chemin_media -----------------------------------------------------------------------

@pytest.mark.parametrize("nom", ["/temp/facture.pdf", "temp/facture.pdf"])
def test_chemin_temp_accepte(media, nom):
    assert utils_fichiers.Get_chemin_media(nom, sous_repertoire="temp") == str(media / "media" / "temp" / "facture.pdf")


@pytest.mark.parametrize("nom", ["../secret.txt", "/temp/../../secret.txt", "temp/../../secret.txt", "temp", "/temp/", "", None,
                                 "temp/absent.pdf", "temp/fac\x00ture.pdf"])
def test_chemin_hors_temp_refuse(media, nom):
    assert utils_fichiers.Get_chemin_media(nom, sous_repertoire="temp") is None


def test_chemin_hors_media_refuse_sans_sous_repertoire(media):
    (media / "media" / "individus").mkdir()
    (media / "media" / "individus" / "photo.jpg").write_bytes(b"jpg")
    assert utils_fichiers.Get_chemin_media("../secret.txt") is None
    assert utils_fichiers.Get_chemin_media("individus") is None  # un dossier n'est pas un fichier joignable
    assert utils_fichiers.Get_chemin_media("individus/photo.jpg") == str(media / "media" / "individus" / "photo.jpg")


# --- Éditeur d'emails express ---------------------------------------------------------------

def ouvrir_editeur(client, nom_fichier):
    client.force_login(UtilisateurFactory())
    donnees = {"idfamille": FamilleFactory().pk, "categorie": "facture", "champs": {},
               "nom_fichier": nom_fichier, "label_fichier": "Facture"}
    return client.post(URL_EDITEUR, {"donnees": json.dumps(donnees)}, HTTP_X_REQUESTED_WITH="XMLHttpRequest")


@pytest.mark.django_db
def test_editeur_refuse_un_chemin_hors_temp(client, media):
    response = ouvrir_editeur(client, "../secret.txt")
    assert response.status_code == 400
    assert not DocumentJoint.objects.exists()
    assert not Mail.objects.exists()  # rien n'est créé avant le refus


@pytest.mark.django_db
def test_editeur_accepte_un_document_temporaire(client, media, settings):
    settings.SELECT2_THEME = "bootstrap4"  # requis pour rendre le formulaire, absent des settings de test
    response = ouvrir_editeur(client, "/temp/facture.pdf")
    assert response.status_code == 200
    assert list(DocumentJoint.objects.values_list("fichier", flat=True)) == ["/temp/facture.pdf"]


# --- Envoi : un document joint déjà en base qui pointe hors du média n'est pas joint ----------

@pytest.mark.django_db
def test_envoi_ignore_un_document_hors_media(media, monkeypatch, rf):
    cache.clear()
    OrganisateurFactory(pk=1)
    user = UtilisateurFactory()
    mail = Mail.objects.create(categorie="saisie_libre", objet="Objet", html="<p>Bonjour</p>",
                               adresse_exp=AdresseMailFactory(), utilisateur=user)
    destinataire = Destinataire.objects.create(categorie="famille", adresse="famille@test.org")
    destinataire.documents.add(DocumentJoint.objects.create(nom="Facture", fichier="/temp/facture.pdf"),
                               DocumentJoint.objects.create(nom="Secret", fichier="../secret.txt"))
    mail.destinataires.add(destinataire)
    # Une pièce ajoutée dans l'éditeur garde son nom d'origine : l'extension ne doit pas être doublée
    mail.pieces_jointes.add(PieceJointe.objects.create(nom="Programme.PDF", fichier="/temp/facture.pdf"))

    joints = []
    attach = EmailMultiAlternatives.attach
    def attach_enregistre(self, filename=None, content=None, mimetype=None):
        joints.append((filename, content))
        return attach(self, filename, content, mimetype)
    monkeypatch.setattr(EmailMultiAlternatives, "attach", attach_enregistre)

    request = rf.post("/")
    request.user = user
    request._messages = type("Messages", (), {"add": lambda *args, **kwargs: None})()
    utils_email.Envoyer_model_mail(idmail=mail.pk, request=request)
    cache.clear()

    assert joints == [("Programme.PDF", b"%PDF facture"), ("Facture.pdf", b"%PDF facture")]
