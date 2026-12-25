"""Fiche collaborateur : liste, création, suppression, onglets et cloisonnement par groupes superviseurs.

Règles testées :
- un collaborateur est visible d'un utilisateur s'il est sans groupe, dans un groupe sans superviseur
  ou dans un groupe dont l'utilisateur est superviseur ;
- les onglets de la fiche renvoient 403 pour un collaborateur hors périmètre ;
- les données saisies dans les onglets (identité, coordonnées chiffrées, qualifications, groupes, notes)
  sont enregistrées en base.
"""

import pytest
from core.models import (
    Collaborateur,
    ContratCollaborateur,
    GroupeCollaborateurs,
    Historique,
    Note,
    TypeQualificationCollaborateur,
)
from django.db import IntegrityError, connection
from django.urls import reverse
from tests.bureau.collaborateurs_fixtures import *  # noqa: F401,F403
from tests.bureau.collaborateurs_fixtures import dans, lignes_liste

COLONNES_LISTE = ["idcollaborateur", "nom", "prenom", "rue_resid", "cp_resid", "ville_resid"]

ONGLETS = [
    "collaborateur_resume", "collaborateur_identite", "collaborateur_identite_modifier", "collaborateur_groupes",
    "collaborateur_groupes_modifier", "collaborateur_questionnaire", "collaborateur_questionnaire_modifier",
    "collaborateur_coords", "collaborateur_coords_modifier", "collaborateur_qualifications",
    "collaborateur_qualifications_modifier", "collaborateur_pieces_liste", "collaborateur_pieces_ajouter",
    "collaborateur_contrats_liste", "collaborateur_contrats_ajouter", "collaborateur_evenements_liste",
    "collaborateur_evenements_ajouter", "collaborateur_appliquer_modele_planning", "collaborateur_outils",
    "collaborateur_historique", "collaborateur_notes_ajouter",
]


def purge_historique_orphelin():
    """La suppression d'un collaborateur journalise l'action avec l'id supprimé (voir test dédié) : on nettoie
    pour ne pas faire échouer le contrôle des clés étrangères au teardown des autres tests."""
    Historique.objects.filter(collaborateur_id__isnull=False).exclude(
        collaborateur_id__in=Collaborateur.objects.values("pk")).delete()


def noms_liste(client):
    return [ligne["nom"] for ligne in lignes_liste(client, reverse("collaborateur_liste"), COLONNES_LISTE)]


@pytest.mark.django_db
class TestListe:
    def test_page_liste(self, directeur_client):
        response = directeur_client.get(reverse("collaborateur_liste"))
        assert response.status_code == 200

    def test_liste_contenu_et_chiffrement(self, directeur_client):
        Collaborateur.objects.create(nom="Dupont", prenom="Jean", rue_resid="1 rue des Lilas", cp_resid="75001", ville_resid="PARIS")
        lignes = lignes_liste(directeur_client, reverse("collaborateur_liste"), COLONNES_LISTE)
        assert len(lignes) == 1
        assert (lignes[0]["nom"], lignes[0]["prenom"]) == ("Dupont", "Jean")
        assert (lignes[0]["rue_resid"], lignes[0]["cp_resid"], lignes[0]["ville_resid"]) == ("1 rue des Lilas", "75001", "PARIS")

    def test_liste_triee_par_nom(self, directeur_client):
        for nom in ("Zola", "Adam", "Moreau"):
            Collaborateur.objects.create(nom=nom, prenom="X")
        assert noms_liste(directeur_client) == ["Adam", "Moreau", "Zola"]

    def test_liste_anonyme_redirige(self, client):
        response = client.get(reverse("collaborateur_liste"))
        assert response.status_code == 302 and "connexion" in response.url

    def test_liste_interdite_aux_familles(self, client, db, organisateur):
        from tests.unit.factories import FamilleUtilisateurFactory

        client.force_login(FamilleUtilisateurFactory())
        assert client.get(reverse("collaborateur_liste")).status_code in (302, 403)


@pytest.mark.django_db
class TestPerimetre:
    def test_liste_masque_les_collaborateurs_des_autres_groupes(self, directeur_client, collab, collab_prive):
        assert noms_liste(directeur_client) == ["Martin"]

    def test_superviseur_voit_son_groupe(self, autre_client, collab, collab_prive):
        assert sorted(noms_liste(autre_client)) == ["Martin", "Secret"]

    def test_groupe_sans_superviseur_visible_de_tous(self, directeur_client):
        groupe = GroupeCollaborateurs.objects.create(nom="Ouvert")
        Collaborateur.objects.create(nom="Ouvert", prenom="O").groupes.add(groupe)
        assert noms_liste(directeur_client) == ["Ouvert"]

    def test_liste_sans_doublon_si_deux_groupes_supervises(self, directeur_client, directeur):
        """Un collaborateur appartenant à deux groupes supervisés par l'utilisateur ne doit apparaître qu'une fois."""
        collab = Collaborateur.objects.create(nom="Double", prenom="D")
        for nom in ("G1", "G2"):
            groupe = GroupeCollaborateurs.objects.create(nom=nom)
            groupe.superviseurs.add(directeur)
            collab.groupes.add(groupe)
        assert noms_liste(directeur_client) == ["Double"]

    @pytest.mark.parametrize("name", ONGLETS)
    def test_onglets_interdits_hors_perimetre(self, directeur_client, collab_prive, name):
        assert directeur_client.get(reverse(name, args=[collab_prive.pk])).status_code == 403

    @pytest.mark.parametrize("name", ONGLETS)
    def test_onglets_accessibles_dans_le_perimetre(self, directeur_client, collab, name):
        response = directeur_client.get(reverse(name, args=[collab.pk]))
        assert response.status_code == 200, name
        assert response.context["collaborateur"] == collab

    def test_onglet_collaborateur_inexistant(self, directeur_client, db):
        assert directeur_client.get(reverse("collaborateur_resume", args=[999999])).status_code == 403

    def test_superviseur_accede_a_la_fiche(self, autre_client, collab_prive):
        assert autre_client.get(reverse("collaborateur_resume", args=[collab_prive.pk])).status_code == 200

    def test_modification_identite_hors_perimetre_refusee(self, directeur_client, collab_prive):
        response = directeur_client.post(reverse("collaborateur_identite_modifier", args=[collab_prive.pk]),
                                         {"civilite": "M", "nom": "Pirate", "prenom": "P"})
        assert response.status_code == 403
        collab_prive.refresh_from_db()
        assert collab_prive.nom == "Secret"

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/collaborateur.py:Supprimer n'est pas un Onglet : "
                              "aucun contrôle du périmètre (groupes superviseurs) avant la suppression.")
    def test_suppression_hors_perimetre_refusee(self, directeur_client, collab_prive):
        response = directeur_client.post(reverse("collaborateur_supprimer", args=[collab_prive.pk]))
        purge_historique_orphelin()
        assert response.status_code in (403, 404)
        assert Collaborateur.objects.filter(pk=collab_prive.pk).exists()


@pytest.mark.django_db
class TestCreationSuppression:
    def test_page_ajout(self, directeur_client):
        assert directeur_client.get(reverse("collaborateur_ajouter")).status_code == 200

    def test_ajout(self, directeur_client, directeur):
        groupe = GroupeCollaborateurs.objects.create(nom="Équipe")
        groupe.superviseurs.add(directeur)
        response = directeur_client.post(reverse("collaborateur_ajouter"), {
            "civilite": "MME", "nom": "Durand", "prenom": "Claire", "groupes": [groupe.pk]})
        collab = Collaborateur.objects.get(nom="Durand")
        assert response.status_code == 302
        assert response.url == reverse("collaborateur_resume", args=[collab.pk])
        assert (collab.civilite, collab.prenom) == ("MME", "Claire")
        assert list(collab.groupes.all()) == [groupe]
        assert Historique.objects.filter(collaborateur_id=collab.pk).exists()

    def test_ajout_sans_nom_refuse(self, directeur_client, db):
        response = directeur_client.post(reverse("collaborateur_ajouter"), {"civilite": "M", "nom": "", "prenom": "X"})
        assert response.status_code == 200
        assert "nom" in response.context["form"].errors
        assert not Collaborateur.objects.exists()

    def test_ajout_civilite_invalide_refuse(self, directeur_client, db):
        response = directeur_client.post(reverse("collaborateur_ajouter"), {"civilite": "ROBOT", "nom": "Z"})
        assert response.status_code == 200
        assert "civilite" in response.context["form"].errors

    def test_suppression(self, directeur_client, collab):
        url = reverse("collaborateur_supprimer", args=[collab.pk])
        assert directeur_client.get(url).status_code == 200
        response = directeur_client.post(url)
        purge_historique_orphelin()
        assert response.status_code == 302
        assert not Collaborateur.objects.filter(pk=collab.pk).exists()

    @pytest.mark.xfail(strict=True, raises=IntegrityError,
                       reason="BUG: core/views/crud.py:Supprimer.delete enregistre l'historique avec collaborateur_id après "
                              "la suppression de la fiche : la ligne d'historique référence un collaborateur inexistant.")
    def test_suppression_ne_laisse_pas_d_historique_orphelin(self, directeur_client, collab):
        directeur_client.post(reverse("collaborateur_supprimer", args=[collab.pk]))
        try:
            connection.check_constraints()
        finally:
            purge_historique_orphelin()

    def test_suppression_protegee_par_un_contrat(self, directeur_client, contrat):
        response = directeur_client.post(reverse("collaborateur_supprimer", args=[contrat.collaborateur_id]))
        assert response.status_code == 303
        assert Collaborateur.objects.filter(pk=contrat.collaborateur_id).exists()
        assert ContratCollaborateur.objects.filter(pk=contrat.pk).exists()
        messages = [str(m) for m in directeur_client.get(reverse("collaborateur_liste")).context["messages"]]
        assert any("impossible" in m for m in messages)


@pytest.mark.django_db
class TestOnglets:
    # Ces droits n'existent plus dans utils_permissions.py : un directeur ne voit aucun onglet
    @pytest.mark.droits(*["collaborateur_%s" % code for code in (
        "resume", "identite", "groupes", "questionnaire", "coords", "qualifications", "pieces", "contrats", "evenements", "outils")])
    def test_resume_liste_les_onglets_et_les_alertes(self, directeur_client, collab):
        response = directeur_client.get(reverse("collaborateur_resume", args=[collab.pk]))
        codes = [onglet["code"] for onglet in response.context["liste_onglets"]]
        assert codes == ["resume", "identite", "groupes", "questionnaire", "coords", "qualifications",
                         "pieces", "contrats", "evenements", "outils"]
        assert response.context["nbre_alertes"] == 0
        assert response.context["pieces_fournir"] == []

    def test_resume_affiche_les_pieces_a_fournir(self, directeur_client, collab):
        from core.models import TypePieceCollaborateur

        TypePieceCollaborateur.objects.create(nom="Carte d'identité", obligatoire="OUI")
        response = directeur_client.get(reverse("collaborateur_resume", args=[collab.pk]))
        assert response.context["nbre_alertes"] == 1
        assert "Carte d&#x27;identité" in response.content.decode() or "Carte d'identité" in response.content.decode()

    def test_identite(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_identite_modifier", args=[collab.pk]),
                                         {"civilite": "M", "nom": "Nouveau", "prenom": "Nom", "nom_jfille": "Ancien"})
        assert response.status_code == 302
        assert response.url == reverse("collaborateur_identite", args=[collab.pk])
        collab.refresh_from_db()
        assert (collab.civilite, collab.nom, collab.prenom, collab.nom_jfille) == ("M", "Nouveau", "Nom", "Ancien")

    def test_identite_nom_obligatoire(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_identite_modifier", args=[collab.pk]),
                                         {"civilite": "M", "nom": "", "prenom": "Nom"})
        assert response.status_code == 200
        collab.refresh_from_db()
        assert collab.nom == "Martin"

    def test_coordonnees_chiffrees(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_coords_modifier", args=[collab.pk]), {
            "rue_resid": "12 rue des Acacias", "cp_resid": "69001", "ville_resid": "LYON",
            "tel_domicile": "04.72.00.00.00", "tel_mobile": "06.00.00.00.00", "mail": "alice@perso.test",
            "travail_tel": "04.72.11.11.11", "travail_mail": "alice@pro.test"})
        assert response.status_code == 302, getattr(response, "context", None) and response.context["form"].errors
        collab.refresh_from_db()
        assert (collab.rue_resid, collab.cp_resid, collab.ville_resid) == ("12 rue des Acacias", "69001", "LYON")
        assert (collab.mail, collab.travail_mail) == ("alice@perso.test", "alice@pro.test")
        assert collab.tel_mobile == "06.00.00.00.00"

    def test_coordonnees_mail_invalide(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_coords_modifier", args=[collab.pk]), {"mail": "pas-un-mail"})
        assert response.status_code == 200
        assert "mail" in response.context["form"].errors
        collab.refresh_from_db()
        assert collab.mail is None

    def test_qualifications(self, directeur_client, collab):
        q1 = TypeQualificationCollaborateur.objects.create(nom="BAFA")
        q2 = TypeQualificationCollaborateur.objects.create(nom="BAFD")
        response = directeur_client.post(reverse("collaborateur_qualifications_modifier", args=[collab.pk]),
                                         {"qualifications": [q1.pk, q2.pk]})
        assert response.status_code == 302
        assert set(collab.qualifications.all()) == {q1, q2}
        directeur_client.post(reverse("collaborateur_qualifications_modifier", args=[collab.pk]), {"qualifications": [q2.pk]})
        assert list(collab.qualifications.all()) == [q2]

    def test_groupes(self, directeur_client, collab, directeur):
        groupe = GroupeCollaborateurs.objects.create(nom="Équipe A")
        groupe.superviseurs.add(directeur)
        response = directeur_client.post(reverse("collaborateur_groupes_modifier", args=[collab.pk]), {"groupes": [groupe.pk]})
        assert response.status_code == 302
        assert list(collab.groupes.all()) == [groupe]

    def test_outils_liste_les_actions(self, directeur_client, collab):
        response = directeur_client.get(reverse("collaborateur_outils", args=[collab.pk]))
        urls = [item["url"] for bloc in response.context["items_menu"][0] for item in bloc["items"]]
        assert reverse("collaborateur_historique", args=[collab.pk]) in urls
        assert reverse("collaborateur_emails_ajouter", args=[collab.pk]) in urls

    def test_historique_affiche_les_actions(self, directeur_client, collab):
        directeur_client.post(reverse("collaborateur_identite_modifier", args=[collab.pk]),
                              {"civilite": "M", "nom": "Changé", "prenom": "X"})
        assert Historique.objects.filter(collaborateur_id=collab.pk).exists()
        lignes = lignes_liste(directeur_client, reverse("collaborateur_historique", args=[collab.pk]),
                              ["idaction", "horodatage", "utilisateur", "titre", "detail"])
        assert len(lignes) == 1
        assert "Changé" in lignes[0]["detail"]

    def test_historique_limite_au_collaborateur(self, directeur_client, collab):
        autre = Collaborateur.objects.create(nom="Autre", prenom="A")
        directeur_client.post(reverse("collaborateur_identite_modifier", args=[autre.pk]), {"civilite": "M", "nom": "Zzz", "prenom": "A"})
        lignes = lignes_liste(directeur_client, reverse("collaborateur_historique", args=[collab.pk]),
                              ["idaction", "horodatage", "utilisateur", "titre", "detail"])
        assert lignes == []


def donnees_note(collab, structure=None, **extra):
    data = {"collaborateur": collab.pk, "type": "INSTANTANE", "texte": "À rappeler",
            "acces": "structure" if structure else "tous", "structure": structure.pk if structure else "",
            "date_parution": dans(0).strftime("%d/%m/%Y"), "priorite": "NORMALE"}
    data.update(extra)
    return data


@pytest.mark.django_db
class TestNotes:
    def test_ajout_modification_suppression(self, directeur_client, collab, structure):
        response = directeur_client.post(reverse("collaborateur_notes_ajouter", args=[collab.pk]), donnees_note(collab, structure))
        assert response.status_code == 302, response.context["form"].errors if response.context else ""
        assert response.url == reverse("collaborateur_resume", args=[collab.pk])
        note = Note.objects.get(collaborateur=collab)
        assert (note.texte, note.utilisateur, note.structure) == ("À rappeler", None, structure)

        directeur_client.post(reverse("collaborateur_notes_modifier", args=[collab.pk, note.pk]),
                              donnees_note(collab, structure, texte="Rappelé"))
        note.refresh_from_db()
        assert note.texte == "Rappelé"

        resume = directeur_client.get(reverse("collaborateur_resume", args=[collab.pk]))
        assert note in resume.context["notes"]

        directeur_client.post(reverse("collaborateur_notes_supprimer", args=[collab.pk, note.pk]))
        assert not Note.objects.filter(pk=note.pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: FormulaireBase rend le champ structure obligatoire pour tous sauf les superutilisateurs, alors que la "
                              "page le masque : un directeur ne peut pas enregistrer une note pour tous les utilisateurs.")
    def test_ajout_pour_tous_les_utilisateurs(self, directeur_client, collab):
        directeur_client.post(reverse("collaborateur_notes_ajouter", args=[collab.pk]), donnees_note(collab))
        assert Note.objects.filter(collaborateur=collab).exists()

    @pytest.mark.xfail(strict=True, raises=Note.DoesNotExist,
                       reason="BUG: FormulaireBase rend le champ structure obligatoire pour tous sauf les superutilisateurs, alors que la "
                              "page le masque : un directeur ne peut pas enregistrer une note pour lui-même.")
    def test_note_personnelle_invisible_pour_les_autres(self, directeur_client, autre_client, collab):
        directeur_client.post(reverse("collaborateur_notes_ajouter", args=[collab.pk]), donnees_note(collab, acces="moi"))
        note = Note.objects.get(collaborateur=collab)
        assert note.utilisateur is not None
        assert note in directeur_client.get(reverse("collaborateur_resume", args=[collab.pk])).context["notes"]
        assert note not in autre_client.get(reverse("collaborateur_resume", args=[collab.pk])).context["notes"]

    @pytest.mark.xfail(strict=True, raises=KeyError,
                       reason="BUG: Formulaire.clean() lit cleaned_data['structure'], absent quand le champ obligatoire est vide : "
                              "erreur 500 au lieu du message d'erreur du formulaire.")
    def test_note_structure_sans_structure_refusee(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_notes_ajouter", args=[collab.pk]),
                                         donnees_note(collab, acces="structure"))
        assert response.status_code == 200
        assert not Note.objects.exists()

    def test_note_sans_texte_refusee(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_notes_ajouter", args=[collab.pk]), donnees_note(collab, texte=""))
        assert response.status_code == 200
        assert "texte" in response.context["form"].errors

    def test_note_reservee_a_une_structure(self, directeur_client, collab, structure):
        response = directeur_client.post(reverse("collaborateur_notes_ajouter", args=[collab.pk]),
                                         donnees_note(collab, structure))
        assert response.status_code == 302
        assert Note.objects.get(collaborateur=collab).structure == structure
