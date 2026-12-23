"""Bibliothèque de questions standards.

Une question standard est un modèle réutilisable : on la recopie dans un questionnaire
(informations durables) ou dans une page de formulaire (informations ponctuelles).
L'insertion fait une copie indépendante, pour qu'une correction ultérieure de la question
standard n'invalide pas des réponses déjà saisies.
"""

import json

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from core.models import (Individu, QuestionnaireQuestion, QuestionnaireReponse, QuestionStandard,
                         Sondage, SondagePage, SondageQuestion, Utilisateur)
from core.utils import utils_questions_standards
from tests.unit.factories import ActiviteFactory, IndividuFactory, StructureFactory, UtilisateurFactory


@pytest.fixture
def structure(db):
    return StructureFactory()


@pytest.fixture
def staff(structure):
    utilisateur = UtilisateurFactory(is_staff=True)
    utilisateur.structures.add(structure)
    return utilisateur


@pytest.fixture
def navigateur(client, staff):
    client.force_login(staff)
    return client


def question_standard(**kwargs):
    kwargs.setdefault("label", "Sait-il nager ?")
    kwargs.setdefault("controle", "liste_coches_ouinon")
    return QuestionStandard.objects.create(**kwargs)


def utilisateur_non_staff(structure, codenames):
    """Les tests tournent avec --nomigrations : aucune Permission n'existe, on les crée."""
    utilisateur = UtilisateurFactory(is_staff=False, is_superuser=False)
    utilisateur.structures.add(structure)
    content_type = ContentType.objects.get_for_model(Utilisateur)
    for codename in codenames:
        permission, _ = Permission.objects.get_or_create(codename=codename, content_type=content_type,
                                                         defaults={"name": codename})
        utilisateur.user_permissions.add(permission)
    return utilisateur


# --- Paramétrage de la bibliothèque ----------------------------------------------------

@pytest.mark.django_db
def test_la_liste_s_affiche_pour_le_staff(navigateur):
    question_standard()
    reponse = navigateur.get(reverse("questions_standards_liste"))
    assert reponse.status_code == 200


@pytest.mark.django_db
def test_la_bibliotheque_est_refusee_hors_staff(client, structure):
    # Paramétrage commun à toutes les structures : réservé au staff, même si la permission
    # a été accordée par erreur.
    client.force_login(utilisateur_non_staff(structure, ["questions_standards_liste"]))
    assert client.get(reverse("questions_standards_liste")).status_code == 403


@pytest.mark.django_db
@pytest.mark.parametrize("nom_url", ["questions_standards_ajouter"])
def test_les_pages_de_saisie_s_affichent(navigateur, nom_url):
    assert navigateur.get(reverse(nom_url)).status_code == 200


@pytest.mark.django_db
def test_creation_depuis_le_formulaire(navigateur, structure):
    reponse = navigateur.post(reverse("questions_standards_ajouter"), {
        "label": "Taille du vêtement", "controle": "liste_deroulante",
        "choix": "S;M;L", "ordre": 1, "pour_questionnaires": "on", "structure": structure.pk,
    })
    assert reponse.status_code == 302
    assert QuestionStandard.objects.get(label="Taille du vêtement").choix == "S;M;L"


@pytest.mark.django_db
def test_une_liste_sans_choix_est_refusee(navigateur):
    reponse = navigateur.post(reverse("questions_standards_ajouter"), {
        "label": "Couleur", "controle": "liste_deroulante", "choix": "", "ordre": 1,
        "pour_questionnaires": "on",
    })
    assert reponse.status_code == 200
    assert "choix" in reponse.context["form"].errors
    assert not QuestionStandard.objects.exists()


@pytest.mark.django_db
def test_une_question_sans_usage_est_refusee(navigateur):
    reponse = navigateur.post(reverse("questions_standards_ajouter"), {
        "label": "Inutilisable", "controle": "bloc_texte", "ordre": 1,
    })
    assert reponse.status_code == 200
    assert not QuestionStandard.objects.exists()


# --- Filtrage par usage et par structure -----------------------------------------------

@pytest.mark.django_db
def test_seules_les_questions_de_l_usage_demande_sont_proposees():
    pour_questionnaires = question_standard(label="A", pour_questionnaires=True, pour_formulaires=False)
    pour_formulaires = question_standard(label="B", pour_questionnaires=False, pour_formulaires=True)

    assert list(utils_questions_standards.Get_questions_disponibles("questionnaires")) == [pour_questionnaires]
    assert list(utils_questions_standards.Get_questions_disponibles("formulaires")) == [pour_formulaires]


@pytest.mark.django_db
def test_une_question_sans_structure_est_proposee_a_tous(structure):
    commune = question_standard(label="Commune", structure=None)
    autre = question_standard(label="Autre structure", structure=StructureFactory())
    propre = question_standard(label="Ma structure", structure=structure)

    disponibles = list(utils_questions_standards.Get_questions_disponibles("questionnaires", structure=structure))
    assert commune in disponibles and propre in disponibles and autre not in disponibles


# --- Insertion dans un questionnaire ---------------------------------------------------

@pytest.mark.django_db
def test_insertion_dans_un_questionnaire_cree_une_copie(structure):
    standard = question_standard(label="Sait-il nager ?", controle="liste_coches_ouinon")

    questions = utils_questions_standards.Inserer_dans_questionnaire(
        questions_standards=[standard], categorie="individu", structure=structure)

    assert len(questions) == 1
    question = QuestionnaireQuestion.objects.get(label="Sait-il nager ?")
    assert question.controle == "liste_coches_ouinon"
    assert question.categorie == "individu"
    assert question.structure == structure

    # La copie est indépendante : modifier le modèle ne touche pas la question insérée
    standard.label = "Nage-t-il ?"
    standard.save()
    question.refresh_from_db()
    assert question.label == "Sait-il nager ?"


@pytest.mark.django_db
def test_insertion_passe_par_la_meme_routine_de_reponses_que_la_saisie_manuelle(structure, monkeypatch):
    """L'insertion doit déclencher Creation_reponses comme le fait la vue Ajouter.

    On vérifie l'appel et non des QuestionnaireReponse en base : dans cette version,
    Creation_reponses construit sa liste d'ajouts sans jamais la bulk_create, donc le
    chemin manuel ne crée rien non plus.
    """
    IndividuFactory()
    appels = []
    monkeypatch.setattr(utils_questions_standards.utils_questionnaires, "Creation_reponses",
                        lambda **kwargs: appels.append(kwargs))

    utils_questions_standards.Inserer_dans_questionnaire(
        questions_standards=[question_standard(controle="bloc_texte")], categorie="individu", structure=structure)

    assert len(appels) == 1
    assert appels[0]["categorie"] == "individu"
    assert appels[0]["question"] == QuestionnaireQuestion.objects.get()
    assert list(appels[0]["liste_instances"]) == list(Individu.objects.all())


@pytest.mark.django_db
def test_les_choix_recoivent_le_repli_ras(structure):
    # Même normalisation que la saisie manuelle (cf. Formulaire.clean des questionnaires)
    utils_questions_standards.Inserer_dans_questionnaire(
        questions_standards=[question_standard(controle="liste_deroulante", choix="S;M;L")],
        categorie="individu", structure=structure)

    assert QuestionnaireQuestion.objects.get().choix == "S;M;L;RAS"


@pytest.mark.django_db
def test_la_selection_ouinon_impose_ses_choix(structure):
    utils_questions_standards.Inserer_dans_questionnaire(
        questions_standards=[question_standard(controle="liste_coches_ouinon", choix="n'importe quoi")],
        categorie="individu", structure=structure)

    assert QuestionnaireQuestion.objects.get().choix == "OUI;NON"


@pytest.mark.django_db
def test_les_questions_inserees_se_placent_a_la_suite(structure):
    QuestionnaireQuestion.objects.create(categorie="individu", ordre=7, label="Existante",
                                         controle="bloc_texte", structure=structure)

    utils_questions_standards.Inserer_dans_questionnaire(
        questions_standards=[question_standard(label="A"), question_standard(label="B")],
        categorie="individu", structure=structure)

    assert [q.ordre for q in QuestionnaireQuestion.objects.order_by("ordre")] == [7, 8, 9]


@pytest.mark.django_db
def test_la_page_d_insertion_s_affiche(navigateur):
    question_standard()
    reponse = navigateur.get(reverse("questions_standards_inserer", kwargs={"categorie": "individu"}))
    assert reponse.status_code == 200


@pytest.mark.django_db
def test_la_page_d_insertion_s_affiche_sans_aucune_question_standard(navigateur):
    # Le formulaire bascule sur un message d'explication plutôt que sur une liste vide
    reponse = navigateur.get(reverse("questions_standards_inserer", kwargs={"categorie": "individu"}))
    assert reponse.status_code == 200
    assert "Aucune question standard" in reponse.content.decode()


@pytest.mark.django_db
def test_insertion_depuis_la_page(navigateur, structure):
    activite = ActiviteFactory(structure=structure)
    standard = question_standard(label="Régime alimentaire", controle="bloc_texte")

    reponse = navigateur.post(reverse("questions_standards_inserer", kwargs={"categorie": "individu"}), {
        "questions": [standard.pk], "structure": structure.pk, "activite": activite.pk,
    })

    assert reponse.status_code == 302
    question = QuestionnaireQuestion.objects.get(label="Régime alimentaire")
    assert question.activite == activite and question.structure == structure


@pytest.mark.django_db
def test_insertion_sans_structure_refusee(navigateur):
    # QuestionnaireQuestion.structure n'est pas nullable
    standard = question_standard()
    reponse = navigateur.post(reverse("questions_standards_inserer", kwargs={"categorie": "individu"}),
                              {"questions": [standard.pk]})
    assert reponse.status_code == 200
    assert not QuestionnaireQuestion.objects.exists()


@pytest.mark.django_db
def test_le_bouton_d_insertion_est_propose_sur_la_liste_des_questions(navigateur):
    reponse = navigateur.get(reverse("questions_liste", kwargs={"categorie": "individu"}))
    assert reverse("questions_standards_inserer", kwargs={"categorie": "individu"}) in reponse.content.decode()


# --- Insertion dans un formulaire ------------------------------------------------------

@pytest.fixture
def page_formulaire(structure):
    sondage = Sondage.objects.create(titre="Sortie", structure=structure)
    return SondagePage.objects.create(sondage=sondage, titre="Page 1", ordre=1)


@pytest.mark.django_db
def test_insertion_dans_une_page_de_formulaire(page_formulaire):
    standard = question_standard(label="Sait-il nager ?", obligatoire=True)

    utils_questions_standards.Inserer_dans_formulaire(questions_standards=[standard], page=page_formulaire)

    question = SondageQuestion.objects.get()
    assert question.page == page_formulaire
    assert question.label == "Sait-il nager ?"
    assert question.obligatoire is True


@pytest.mark.django_db
def test_les_questions_de_formulaire_se_placent_a_la_suite(page_formulaire):
    SondageQuestion.objects.create(page=page_formulaire, ordre=3, label="Existante", controle="bloc_texte")

    utils_questions_standards.Inserer_dans_formulaire(
        questions_standards=[question_standard(label="A"), question_standard(label="B")], page=page_formulaire)

    assert [q.ordre for q in SondageQuestion.objects.order_by("ordre")] == [3, 4, 5]


@pytest.mark.django_db
def test_ajax_formulaire_de_choix(navigateur, page_formulaire):
    question_standard()
    reponse = navigateur.post(reverse("ajax_sondages_get_form_questions_standards"),
                              {"idpage": page_formulaire.pk},
                              HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    assert reponse.status_code == 200
    assert "questions_standards_page_form" in json.loads(reponse.content)["form_html"]


@pytest.mark.django_db
def test_ajax_insertion(navigateur, page_formulaire):
    standard = question_standard(label="Comment nous connaissez-vous ?", controle="bloc_texte")

    reponse = navigateur.post(reverse("ajax_sondages_valid_form_questions_standards"),
                              {"idpage": page_formulaire.pk, "questions": [standard.pk]},
                              HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    assert reponse.status_code == 200
    donnees = json.loads(reponse.content)
    assert donnees["succes"] is True
    assert [q["titre_question"] for q in donnees["questions"]] == ["Comment nous connaissez-vous ?"]
    assert SondageQuestion.objects.filter(page=page_formulaire).count() == 1


@pytest.mark.django_db
def test_ajax_insertion_sans_selection_renvoie_une_erreur(navigateur, page_formulaire):
    question_standard()
    reponse = navigateur.post(reverse("ajax_sondages_valid_form_questions_standards"),
                              {"idpage": page_formulaire.pk},
                              HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    assert reponse.status_code == 401
    assert not SondageQuestion.objects.exists()


@pytest.mark.django_db
def test_le_bouton_est_present_sur_l_ecran_du_formulaire(navigateur, page_formulaire):
    reponse = navigateur.get(reverse("sondages_consulter", kwargs={"pk": page_formulaire.sondage.pk}))
    assert reponse.status_code == 200
    assert "bouton_questions_standards" in reponse.content.decode()
