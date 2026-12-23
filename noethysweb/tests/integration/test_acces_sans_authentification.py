"""Vues du bureau qui étaient accessibles sans connexion (ni permission, ni cloisonnement).

Pour chaque vue : un anonyme et une famille sont refusés sans effet en base, un directeur
d'une autre structure aussi, et le directeur de la bonne structure garde l'accès.
"""

import io
import zipfile

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.files.uploadedfile import SimpleUploadedFile
from django.urls import reverse

from core.models import CategorieTarif, Inscription, QuestionnaireQuestion, QuestionnaireReponse, Structure, Utilisateur
from tests.unit.factories import (
    ActiviteFactory, GroupeFactory, InscriptionFactory, PieceFactory, RattachementFactory, StructureFactory,
    UtilisateurFactory, create_famille_user,
)


def directeur(structure, *permissions):
    user = UtilisateurFactory(is_staff=False, is_superuser=False)
    user.structures.add(structure)
    content_type = ContentType.objects.get_for_model(Utilisateur)
    for codename in permissions:
        # --nomigrations : aucune Permission n'existe en base, on crée celle de la page
        permission, _ = Permission.objects.get_or_create(codename=codename, content_type=content_type, defaults={"name": codename})
        user.user_permissions.add(permission)
    return user


@pytest.fixture
def structure(db):
    return StructureFactory()


@pytest.fixture
def autre_structure(db):
    return StructureFactory()


@pytest.fixture
def famille_inscrite(structure):
    """ Un enfant inscrit à une activité de la structure """
    inscription = InscriptionFactory(activite=ActiviteFactory(structure=structure))
    RattachementFactory(individu=inscription.individu, famille=inscription.famille)
    return inscription


def refuse_sans_connexion(response):
    return response.status_code == 302 and "connexion" in response["Location"]


# --- Téléchargement groupé des pièces ------------------------------------------------------

@pytest.fixture
def piece(settings, tmp_path, famille_inscrite):
    settings.MEDIA_ROOT = str(tmp_path)
    return PieceFactory(famille=famille_inscrite.famille, individu=famille_inscrite.individu,
                        document=SimpleUploadedFile("identite.pdf", b"%PDF-1.4 contenu"))


@pytest.mark.django_db
def test_pieces_anonyme_redirige(client, piece):
    response = client.post(reverse("pieces_telecharger_plusieurs"), {"files": [piece.pk]})
    assert refuse_sans_connexion(response)


@pytest.mark.django_db
def test_pieces_famille_refusee(client, piece):
    user, _ = create_famille_user()
    client.force_login(user)
    response = client.post(reverse("pieces_telecharger_plusieurs"), {"files": [piece.pk]})
    assert response.status_code == 403


@pytest.mark.django_db
def test_pieces_autre_structure_refusee(client, piece, autre_structure):
    client.force_login(directeur(autre_structure, "liste_pieces_fournies"))
    response = client.post(reverse("pieces_telecharger_plusieurs"), {"files": [piece.pk]})
    assert response.status_code == 404


@pytest.mark.django_db
def test_pieces_directeur_telecharge_le_zip(client, piece, structure):
    client.force_login(directeur(structure, "liste_pieces_fournies"))
    response = client.post(reverse("pieces_telecharger_plusieurs"), {"files": [piece.pk]})
    assert response.status_code == 200
    with zipfile.ZipFile(io.BytesIO(response.content)) as archive:
        assert [archive.read(nom) for nom in archive.namelist()] == [b"%PDF-1.4 contenu"]


@pytest.mark.django_db
def test_pieces_sans_permission_refusee(client, piece, structure):
    client.force_login(directeur(structure))
    response = client.post(reverse("pieces_telecharger_plusieurs"), {"files": [piece.pk]})
    assert response.status_code == 403


# --- Inscriptions en lot -------------------------------------------------------------------

@pytest.fixture
def lot(structure, famille_inscrite):
    """ Nouvelle activité de la structure, où inscrire l'enfant déjà inscrit ailleurs """
    activite = ActiviteFactory(structure=structure)
    CategorieTarif.objects.create(activite=activite, nom="Normal")
    groupe = GroupeFactory(activite=activite)
    url = reverse("inscription_button", args=[activite.pk, groupe.pk, "0", famille_inscrite.individu.pk])
    return activite, url


@pytest.mark.django_db
def test_lot_anonyme_ne_cree_rien(client, lot):
    activite, url = lot
    for methode in (client.get, client.post):
        assert refuse_sans_connexion(methode(url))
    assert not Inscription.objects.filter(activite=activite).exists()


@pytest.mark.django_db
def test_lot_get_refuse_meme_connecte(client, lot, structure):
    activite, url = lot
    client.force_login(directeur(structure, "inscriptions_activite_lot"))
    assert client.get(url).status_code == 405
    assert not Inscription.objects.filter(activite=activite).exists()


@pytest.mark.django_db
def test_lot_autre_structure_ne_cree_rien(client, lot, autre_structure):
    activite, url = lot
    client.force_login(directeur(autre_structure, "inscriptions_activite_lot"))
    client.post(url)
    assert not Inscription.objects.filter(activite=activite).exists()


@pytest.mark.django_db
def test_lot_directeur_inscrit(client, lot, structure, famille_inscrite):
    activite, url = lot
    client.force_login(directeur(structure, "inscriptions_activite_lot"))
    assert client.post(url).status_code == 302
    assert Inscription.objects.filter(activite=activite, individu=famille_inscrite.individu).count() == 1


@pytest.mark.django_db
def test_lot_groupe_d_une_autre_activite_refuse(client, structure, famille_inscrite):
    activite = ActiviteFactory(structure=structure)
    CategorieTarif.objects.create(activite=activite, nom="Normal")
    groupe_etranger = GroupeFactory(activite=ActiviteFactory(structure=structure))
    client.force_login(directeur(structure, "inscriptions_activite_lot"))
    client.post(reverse("inscription_button", args=[activite.pk, groupe_etranger.pk, "0", famille_inscrite.individu.pk]))
    assert not Inscription.objects.filter(activite=activite).exists()


# --- Archivage des structures --------------------------------------------------------------

@pytest.mark.django_db
def test_archive_anonyme_sans_effet(client, structure):
    url = reverse("structure_toggle_archive", args=[structure.pk])
    for methode in (client.get, client.post):
        assert refuse_sans_connexion(methode(url))
    assert Structure.objects_all.get(pk=structure.pk).actif


@pytest.mark.django_db
def test_archive_autre_structure_refusee(client, structure, autre_structure):
    client.force_login(directeur(autre_structure, "structures_liste"))
    response = client.post(reverse("structure_toggle_archive", args=[structure.pk]))
    assert response.status_code == 404
    assert Structure.objects_all.get(pk=structure.pk).actif


@pytest.mark.django_db
def test_archive_get_refuse(client, structure):
    client.force_login(directeur(structure, "structures_liste"))
    assert client.get(reverse("structure_toggle_archive", args=[structure.pk])).status_code == 405
    assert Structure.objects_all.get(pk=structure.pk).actif


@pytest.mark.django_db
def test_archive_directeur_archive_sa_structure(client, structure):
    client.force_login(directeur(structure, "structures_liste"))
    assert client.post(reverse("structure_toggle_archive", args=[structure.pk])).status_code == 302
    assert not Structure.objects_all.get(pk=structure.pk).actif


# --- Validation des réponses aux questionnaires ---------------------------------------------

@pytest.fixture
def reponse(structure, famille_inscrite):
    question = QuestionnaireQuestion.objects.create(label="Allergies", categorie="individu", controle="ligne_texte", ordre=1,
                                                    structure=structure, activite=famille_inscrite.activite)
    return QuestionnaireReponse.objects.create(question=question, individu=famille_inscrite.individu, reponse="Aucune")


def poster_reponse(client, reponse):
    return client.post(reverse("questionnaires_individus_modif_valid", args=[reponse.question.pk]),
                       {"reponse_%d" % reponse.pk: "Modifiée"})


@pytest.mark.django_db
def test_questionnaire_anonyme_sans_effet(client, reponse):
    assert refuse_sans_connexion(poster_reponse(client, reponse))
    reponse.refresh_from_db()
    assert reponse.reponse == "Aucune"


@pytest.mark.django_db
def test_questionnaire_autre_structure_refusee(client, reponse, autre_structure):
    client.force_login(directeur(autre_structure, "questionnaires_individus_modif"))
    assert poster_reponse(client, reponse).status_code == 404
    reponse.refresh_from_db()
    assert reponse.reponse == "Aucune"


@pytest.mark.django_db
def test_questionnaire_directeur_modifie(client, reponse, structure):
    client.force_login(directeur(structure, "questionnaires_individus_modif"))
    assert poster_reponse(client, reponse).status_code == 302
    reponse.refresh_from_db()
    assert reponse.reponse == "Modifiée"


@pytest.mark.django_db
def test_questionnaire_sans_activite_ne_plante_plus(client, structure, famille_inscrite):
    question = QuestionnaireQuestion.objects.create(label="Taille", categorie="individu", controle="ligne_texte", ordre=2, structure=structure)
    reponse = QuestionnaireReponse.objects.create(question=question, individu=famille_inscrite.individu, reponse="1m20")
    client.force_login(directeur(structure, "questionnaires_individus_modif"))
    assert poster_reponse(client, reponse).status_code == 302
    reponse.refresh_from_db()
    assert reponse.reponse == "Modifiée"


# --- Fiche médicale PDF ----------------------------------------------------------------------

def url_pdf_medical(inscription):
    return reverse("individu_medical_telecharger_pdf", args=[inscription.famille.pk, inscription.individu.pk])


@pytest.mark.django_db
def test_pdf_medical_anonyme_redirige(client, famille_inscrite):
    assert refuse_sans_connexion(client.get(url_pdf_medical(famille_inscrite)))


@pytest.mark.django_db
def test_pdf_medical_famille_refusee(client, famille_inscrite):
    user, _ = create_famille_user()
    client.force_login(user)
    assert client.get(url_pdf_medical(famille_inscrite)).status_code == 403


@pytest.mark.django_db
def test_pdf_medical_autre_structure_refusee(client, famille_inscrite, autre_structure):
    client.force_login(directeur(autre_structure, "individu_medical"))
    assert client.get(url_pdf_medical(famille_inscrite)).status_code == 403


@pytest.mark.django_db
def test_pdf_medical_sans_permission_medicale_refuse(client, famille_inscrite, structure):
    client.force_login(directeur(structure))
    assert client.get(url_pdf_medical(famille_inscrite)).status_code == 403


@pytest.mark.django_db
def test_questionnaire_lecture_seule_ne_peut_pas_modifier(client, reponse, structure):
    client.force_login(directeur(structure, "questionnaires_individus_liste"))
    assert poster_reponse(client, reponse).status_code == 403
    reponse.refresh_from_db()
    assert reponse.reponse == "Aucune"


@pytest.mark.django_db
def test_pdf_medical_directeur_de_la_structure_passe_le_controle(client, famille_inscrite, structure, monkeypatch):
    # La génération du PDF demande un modèle de document : on s'arrête juste après le contrôle d'accès
    class ImpressionArretee:
        erreurs = ["arret apres controle"]
        def __init__(self, *args, **kwargs):
            pass
    monkeypatch.setattr("individus.utils.utils_impression_renseignements.Impression", ImpressionArretee)
    client.force_login(directeur(structure, "individu_medical"))
    response = client.get(url_pdf_medical(famille_inscrite))
    assert (response.status_code, response.content) == (401, b"arret apres controle")
