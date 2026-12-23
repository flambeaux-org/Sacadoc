"""Onglets Pièces, Contrats et Evènements de la fiche collaborateur : CRUD, validations, listes et cloisonnement."""

import datetime

import pytest
from core.models import (
    ContratCollaborateur,
    EvenementCollaborateur,
    Ferie,
    PieceCollaborateur,
    TypePieceCollaborateur,
    Vacance,
)
from django.urls import reverse
from tests.bureau.collaborateurs_fixtures import *  # noqa: F401,F403
from tests.bureau.collaborateurs_fixtures import dans, lignes_liste


def fr(date):
    return date.strftime("%d/%m/%Y")


def lundi_2999(semaine=0):
    """Un lundi de mars 2999 (loin de tout jour férié fixe ou vacance existant)."""
    debut = datetime.date(2999, 3, 1)
    return debut + datetime.timedelta(days=(7 - debut.weekday()) % 7 + 7 * semaine)


# ----------------------------------------------------------------------------------------------- Pièces

COL_PIECES = ["check", "idpiece", "date_debut", "date_fin", "nom"]


@pytest.fixture
def type_piece(db):
    return TypePieceCollaborateur.objects.create(nom="Casier judiciaire", obligatoire="OUI")


def donnees_piece(collab, **extra):
    data = {"collaborateur": collab.pk, "mode_piece": "AUTRE", "titre": "Diplôme", "date_debut": fr(dans(0)),
            "validite_type": "ILLIMITEE", "pieces_fournir": "", "pieces_toutes": ""}
    data.update(extra)
    return data


@pytest.mark.django_db
class TestPieces:
    def test_ajout_piece_libre_illimitee(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_pieces_ajouter", args=[collab.pk]), donnees_piece(collab))
        assert response.status_code == 302, response.context["form"].errors if response.context else ""
        assert response.url == reverse("collaborateur_pieces_liste", args=[collab.pk])
        piece = PieceCollaborateur.objects.get(collaborateur=collab)
        assert (piece.titre, piece.type_piece, piece.date_fin) == ("Diplôme", None, datetime.date(2999, 1, 1))
        assert piece.Get_nom() == "Diplôme"

    def test_ajout_piece_libre_sans_titre_refusee(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_pieces_ajouter", args=[collab.pk]), donnees_piece(collab, titre=""))
        assert response.status_code == 200
        assert "titre" in response.context["form"].errors
        assert not PieceCollaborateur.objects.exists()

    def test_ajout_piece_predefinie(self, directeur_client, collab, type_piece):
        response = directeur_client.post(reverse("collaborateur_pieces_ajouter", args=[collab.pk]),
                                         donnees_piece(collab, mode_piece="TOUTES", pieces_toutes="0", titre=""))
        assert response.status_code == 302
        piece = PieceCollaborateur.objects.get(collaborateur=collab)
        assert piece.type_piece == type_piece
        assert piece.Get_nom() == "Casier judiciaire"

    def test_ajout_piece_a_fournir(self, directeur_client, collab, type_piece):
        response = directeur_client.post(reverse("collaborateur_pieces_ajouter", args=[collab.pk]),
                                         donnees_piece(collab, mode_piece="AFOURNIR", pieces_fournir="0", titre=""))
        assert response.status_code == 302
        assert PieceCollaborateur.objects.get(collaborateur=collab).type_piece == type_piece

    def test_ajout_piece_a_fournir_sans_choix_refusee(self, directeur_client, collab, type_piece):
        response = directeur_client.post(reverse("collaborateur_pieces_ajouter", args=[collab.pk]),
                                         donnees_piece(collab, mode_piece="AFOURNIR", titre=""))
        assert response.status_code == 200
        assert "pieces_fournir" in response.context["form"].errors

    def test_validite_limitee(self, directeur_client, collab):
        fin = dans(60)
        directeur_client.post(reverse("collaborateur_pieces_ajouter", args=[collab.pk]),
                              donnees_piece(collab, validite_type="LIMITEE", date_fin=fr(fin)))
        assert PieceCollaborateur.objects.get(collaborateur=collab).date_fin == fin

    def test_validite_limitee_sans_date_fin_refusee(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_pieces_ajouter", args=[collab.pk]),
                                         donnees_piece(collab, validite_type="LIMITEE"))
        assert response.status_code == 200
        assert "date_fin" in response.context["form"].errors

    def test_validite_fin_avant_debut_refusee(self, directeur_client, collab):
        response = directeur_client.post(reverse("collaborateur_pieces_ajouter", args=[collab.pk]),
                                         donnees_piece(collab, validite_type="LIMITEE", date_fin=fr(dans(-10))))
        assert response.status_code == 200
        assert "date_debut" in response.context["form"].errors
        assert not PieceCollaborateur.objects.exists()

    def test_modification(self, directeur_client, collab):
        piece = PieceCollaborateur.objects.create(collaborateur=collab, titre="Ancien", date_debut=dans(-5), date_fin=dans(5))
        url = reverse("collaborateur_pieces_modifier", args=[collab.pk, piece.pk])
        assert directeur_client.get(url).status_code == 200
        response = directeur_client.post(url, donnees_piece(collab, titre="Nouveau", observations="ok"))
        assert response.status_code == 302
        piece.refresh_from_db()
        assert (piece.titre, piece.observations, piece.date_fin) == ("Nouveau", "ok", datetime.date(2999, 1, 1))

    def test_suppression_et_suppression_multiple(self, directeur_client, collab):
        pieces = [PieceCollaborateur.objects.create(collaborateur=collab, titre=f"P{i}", date_debut=dans(0), date_fin=dans(9)) for i in range(3)]
        response = directeur_client.post(reverse("collaborateur_pieces_supprimer", args=[collab.pk, pieces[0].pk]))
        assert response.status_code == 302
        listepk = ";".join(str(p.pk) for p in pieces[1:])
        url = reverse("collaborateur_pieces_supprimer_plusieurs", args=[collab.pk, listepk])
        assert directeur_client.get(url).status_code == 200
        assert directeur_client.post(url).status_code == 302
        assert not PieceCollaborateur.objects.exists()

    def test_liste(self, directeur_client, collab, type_piece):
        autre = Collaborateur_autre()
        PieceCollaborateur.objects.create(collaborateur=collab, titre="Diplôme", date_debut=dans(-1), date_fin=datetime.date(2999, 1, 1))
        PieceCollaborateur.objects.create(collaborateur=collab, type_piece=type_piece, date_debut=dans(-2), date_fin=dans(10))
        PieceCollaborateur.objects.create(collaborateur=autre, titre="Pas la mienne", date_debut=dans(-3), date_fin=dans(10))
        lignes = lignes_liste(directeur_client, reverse("collaborateur_pieces_liste", args=[collab.pk]), COL_PIECES, ordre=2)
        assert [(ligne["nom"], ligne["date_fin"]) for ligne in lignes] == [
            ("Casier judiciaire", fr(dans(10))), ("Diplôme", "Illimitée")]

    def test_saisie_rapide_cree_la_piece_et_revient(self, directeur_client, collab, type_piece):
        url = reverse("collaborateur_pieces_saisie_rapide", args=[collab.pk, type_piece.pk])
        response = directeur_client.get(url, HTTP_REFERER=reverse("collaborateur_resume", args=[collab.pk]))
        assert response.status_code == 302
        assert response.url == reverse("collaborateur_resume", args=[collab.pk])
        piece = PieceCollaborateur.objects.get(collaborateur=collab)
        assert (piece.type_piece, piece.date_debut, piece.date_fin) == (type_piece, dans(0), datetime.date(2999, 1, 1))

    def test_saisie_rapide_duree_de_validite_relative(self, directeur_client, collab):
        type_piece = TypePieceCollaborateur.objects.create(nom="Visite médicale", obligatoire="OUI", duree_validite="j0-m6-a0")
        directeur_client.get(reverse("collaborateur_pieces_saisie_rapide", args=[collab.pk, type_piece.pk]), HTTP_REFERER="/")
        fin = PieceCollaborateur.objects.get(collaborateur=collab).date_fin
        assert fin > dans(170) and fin < dans(190)

    def test_ajout_hors_perimetre_refuse(self, directeur_client, collab_prive):
        response = directeur_client.post(reverse("collaborateur_pieces_ajouter", args=[collab_prive.pk]), donnees_piece(collab_prive))
        assert response.status_code == 403
        assert not PieceCollaborateur.objects.exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/collaborateur_pieces.py : Modifier/Supprimer retrouvent la pièce par pk seul, "
                              "sans vérifier qu'elle appartient au collaborateur de l'URL (donc au périmètre de l'utilisateur).")
    def test_modification_piece_d_un_collaborateur_hors_perimetre(self, directeur_client, collab, collab_prive):
        piece = PieceCollaborateur.objects.create(collaborateur=collab_prive, titre="Secrète", date_debut=dans(0), date_fin=dans(9))
        response = directeur_client.post(reverse("collaborateur_pieces_modifier", args=[collab.pk, piece.pk]),
                                         donnees_piece(collab, titre="Piratée"))
        piece.refresh_from_db()
        assert piece.titre == "Secrète"
        assert response.status_code in (403, 404)

    def test_saisie_rapide_hors_perimetre(self, directeur_client, collab_prive, type_piece):
        response = directeur_client.get(reverse("collaborateur_pieces_saisie_rapide", args=[collab_prive.pk, type_piece.pk]), HTTP_REFERER="/")
        assert response.status_code == 403
        assert not PieceCollaborateur.objects.exists()


def Collaborateur_autre():
    from core.models import Collaborateur

    return Collaborateur.objects.create(nom="Autre", prenom="Z")


# ----------------------------------------------------------------------------------------------- Contrats

COL_CONTRATS = ["idcontrat", "date_debut", "date_fin", "nom_type_poste", "actions"]


def donnees_contrat(collab, poste, **extra):
    data = {"collaborateur": collab.pk, "type_poste": poste.pk, "date_debut": fr(dans(0)), "date_fin": fr(dans(90)),
            "observations": "CDD"}
    data.update(extra)
    return data


@pytest.mark.django_db
class TestContrats:
    def test_ajout(self, directeur_client, collab, poste):
        response = directeur_client.post(reverse("collaborateur_contrats_ajouter", args=[collab.pk]), donnees_contrat(collab, poste))
        assert response.status_code == 302, response.context["form"].errors if response.context else ""
        assert response.url == reverse("collaborateur_contrats_liste", args=[collab.pk])
        contrat = ContratCollaborateur.objects.get()
        assert (contrat.collaborateur, contrat.type_poste, contrat.date_debut, contrat.date_fin) == (collab, poste, dans(0), dans(90))

    def test_ajout_cdi_sans_date_fin(self, directeur_client, collab, poste):
        directeur_client.post(reverse("collaborateur_contrats_ajouter", args=[collab.pk]), donnees_contrat(collab, poste, date_fin=""))
        assert ContratCollaborateur.objects.get().date_fin is None

    def test_ajout_et_nouveau_redirige_vers_le_formulaire(self, directeur_client, collab, poste):
        response = directeur_client.post(reverse("collaborateur_contrats_ajouter", args=[collab.pk]),
                                         donnees_contrat(collab, poste, SaveAndNew="1"))
        assert response.url == reverse("collaborateur_contrats_ajouter", args=[collab.pk])

    def test_fin_avant_debut_refusee(self, directeur_client, collab, poste):
        response = directeur_client.post(reverse("collaborateur_contrats_ajouter", args=[collab.pk]),
                                         donnees_contrat(collab, poste, date_fin=fr(dans(-5))))
        assert response.status_code == 200
        assert "date_fin" in response.context["form"].errors
        assert not ContratCollaborateur.objects.exists()

    def test_poste_obligatoire(self, directeur_client, collab, poste):
        response = directeur_client.post(reverse("collaborateur_contrats_ajouter", args=[collab.pk]),
                                         donnees_contrat(collab, poste, type_poste=""))
        assert response.status_code == 200
        assert "type_poste" in response.context["form"].errors

    @pytest.mark.xfail(strict=True, raises=KeyError,
                       reason="BUG: collaborateurs/forms/collaborateur_contrats.py:clean lit cleaned_data['date_debut'] "
                              "même quand ce champ est invalide : KeyError (HTTP 500) au lieu d'une erreur de formulaire.")
    def test_date_debut_invalide_ne_plante_pas(self, directeur_client, collab, poste):
        response = directeur_client.post(reverse("collaborateur_contrats_ajouter", args=[collab.pk]),
                                         donnees_contrat(collab, poste, date_debut="pas une date"))
        assert response.status_code == 200
        assert "date_debut" in response.context["form"].errors

    def test_modification(self, directeur_client, contrat, poste):
        collab = contrat.collaborateur
        url = reverse("collaborateur_contrats_modifier", args=[collab.pk, contrat.pk])
        assert directeur_client.get(url).status_code == 200
        response = directeur_client.post(url, donnees_contrat(collab, poste, date_fin="", observations="CDI"))
        assert response.status_code == 302
        contrat.refresh_from_db()
        assert (contrat.date_fin, contrat.observations) == (None, "CDI")

    def test_suppression(self, directeur_client, contrat):
        url = reverse("collaborateur_contrats_supprimer", args=[contrat.collaborateur_id, contrat.pk])
        assert directeur_client.get(url).status_code == 200
        assert directeur_client.post(url).status_code == 302
        assert not ContratCollaborateur.objects.exists()

    def test_liste_limitee_au_collaborateur(self, directeur_client, contrat, poste):
        ContratCollaborateur.objects.create(collaborateur=Collaborateur_autre(), type_poste=poste, date_debut=dans(0))
        lignes = lignes_liste(directeur_client, reverse("collaborateur_contrats_liste", args=[contrat.collaborateur_id]), COL_CONTRATS)
        assert [(ligne["idcontrat"], ligne["nom_type_poste"], ligne["date_fin"]) for ligne in lignes] == [
            (str(contrat.pk), "Animateur", fr(contrat.date_fin))]

    def test_ajout_hors_perimetre_refuse(self, directeur_client, collab_prive, poste):
        response = directeur_client.post(reverse("collaborateur_contrats_ajouter", args=[collab_prive.pk]), donnees_contrat(collab_prive, poste))
        assert response.status_code == 403
        assert not ContratCollaborateur.objects.exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/collaborateur_contrats.py : Supprimer retrouve le contrat par pk seul, "
                              "sans vérifier qu'il appartient au collaborateur de l'URL (donc au périmètre de l'utilisateur).")
    def test_suppression_contrat_d_un_collaborateur_hors_perimetre(self, directeur_client, collab, collab_prive, poste):
        contrat = ContratCollaborateur.objects.create(collaborateur=collab_prive, type_poste=poste, date_debut=dans(0))
        directeur_client.post(reverse("collaborateur_contrats_supprimer", args=[collab.pk, contrat.pk]))
        assert ContratCollaborateur.objects.filter(pk=contrat.pk).exists()


# --------------------------------------------------------------------------------------------- Evènements

COL_EVENEMENTS = ["check", "idevenement", "date_debut", "date_fin", "duree", "nom_type_evenement", "titre", "actions"]


def donnees_evenement(collab, te, **extra):
    data = {"collaborateur": collab.pk, "type_evenement": te.pk, "titre": "Accueil",
            "date_debut": "%s 09:00" % fr(dans(1)), "date_fin": "%s 11:30" % fr(dans(1)), "selection_periode": "UNIQUE"}
    data.update(extra)
    return data


def donnees_recurrence(collab, te, debut, fin, **extra):
    data = donnees_evenement(collab, te, selection_periode="RECURRENCE", **{
        "recurrence_date_debut": fr(debut), "recurrence_date_fin": fr(fin),
        "recurrence_heure_debut": "08:00", "recurrence_heure_fin": "10:00",
        "recurrence_jours_scolaires": [0], "recurrence_jours_vacances": [0], "recurrence_frequence_type": "1"})
    data.update(extra)
    return data


def debuts(collab):
    return sorted(e.date_debut.date() for e in EvenementCollaborateur.objects.filter(collaborateur=collab))


@pytest.mark.django_db
class TestEvenements:
    def test_ajout_unique(self, directeur_client, collab, type_evenement):
        response = directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]), donnees_evenement(collab, type_evenement))
        assert response.status_code == 302, response.context["form"].errors if response.context else ""
        assert response.url == reverse("collaborateur_evenements_liste", args=[collab.pk])
        evenement = EvenementCollaborateur.objects.get()
        assert evenement.collaborateur == collab and evenement.type_evenement == type_evenement
        assert evenement.date_debut == datetime.datetime.combine(dans(1), datetime.time(9, 0))
        assert evenement.date_fin == datetime.datetime.combine(dans(1), datetime.time(11, 30))

    def test_ajout_sans_categorie_refuse(self, directeur_client, collab, type_evenement):
        response = directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]),
                                         donnees_evenement(collab, type_evenement, type_evenement=""))
        assert response.status_code == 200
        assert "type_evenement" in response.context["form"].errors

    @pytest.mark.xfail(strict=True, raises=KeyError,
                       reason="BUG: collaborateurs/forms/collaborateur_evenements.py:clean lit cleaned_data['date_debut'] "
                              "même quand ce champ est vide/invalide : KeyError (HTTP 500) au lieu d'une erreur de formulaire.")
    def test_ajout_sans_dates_refuse(self, directeur_client, collab, type_evenement):
        response = directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]),
                                         donnees_evenement(collab, type_evenement, date_debut="", date_fin=""))
        assert response.status_code == 200
        assert {"date_debut", "date_fin"} <= set(response.context["form"].errors)

    def test_ajout_recurrence_hebdomadaire(self, directeur_client, collab, type_evenement):
        debut = lundi_2999()
        response = directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]),
                                         donnees_recurrence(collab, type_evenement, debut, debut + datetime.timedelta(days=21)))
        assert response.status_code == 302
        assert debuts(collab) == [debut + datetime.timedelta(days=7 * i) for i in range(4)]
        evenement = EvenementCollaborateur.objects.filter(collaborateur=collab).first()
        assert (evenement.date_debut.time(), evenement.date_fin.time()) == (datetime.time(8, 0), datetime.time(10, 0))

    def test_recurrence_jours_scolaires_et_vacances(self, directeur_client, collab, type_evenement):
        debut = lundi_2999()
        Vacance.objects.create(nom="Vacances de Pâques", annee=2999, date_debut=debut + datetime.timedelta(days=7), date_fin=debut + datetime.timedelta(days=13))
        directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]), donnees_recurrence(
            collab, type_evenement, debut, debut + datetime.timedelta(days=13),
            recurrence_jours_scolaires=[0], recurrence_jours_vacances=[1]))
        # semaine 1 (scolaire) : lundi ; semaine 2 (vacances) : mardi
        assert debuts(collab) == [debut, debut + datetime.timedelta(days=8)]

    def test_recurrence_sans_heure_refusee(self, directeur_client, collab, type_evenement):
        debut = lundi_2999()
        response = directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]),
                                         donnees_recurrence(collab, type_evenement, debut, debut, recurrence_heure_debut=""))
        assert response.status_code == 200
        assert "recurrence_heure_debut" in response.context["form"].errors

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/collaborateur_evenements.py:Calcule_occurences compare "
                              "recurrence_frequence_type (str, TypedChoiceField sans coerce) à des entiers : "
                              "« une semaine sur deux » est ignoré et toutes les semaines sont générées.")
    def test_recurrence_une_semaine_sur_deux(self, directeur_client, collab, type_evenement):
        debut = lundi_2999()
        directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]), donnees_recurrence(
            collab, type_evenement, debut, debut + datetime.timedelta(days=27), recurrence_frequence_type="2"))
        assert len(debuts(collab)) == 2

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/collaborateur_evenements.py:Calcule_occurences : même cause (str vs int), "
                              "les options « semaines paires / impaires » sont ignorées.")
    def test_recurrence_semaines_paires(self, directeur_client, collab, type_evenement):
        debut = lundi_2999()
        directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]), donnees_recurrence(
            collab, type_evenement, debut, debut + datetime.timedelta(days=27), recurrence_frequence_type="5"))
        assert all(d.isocalendar()[1] % 2 == 0 for d in debuts(collab)) and len(debuts(collab)) == 2

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/collaborateur_evenements.py:Calcule_occurences : la case « Inclure les "
                              "fériés » est inversée (cochée = jour férié exclu, décochée = jour férié inclus).")
    def test_recurrence_exclut_les_feries_par_defaut(self, directeur_client, collab, type_evenement):
        debut = lundi_2999()
        semaine_suivante = debut + datetime.timedelta(days=7)
        Ferie.objects.create(type="variable", nom="Férié test", jour=semaine_suivante.day, mois=semaine_suivante.month, annee=2999)
        directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]), donnees_recurrence(
            collab, type_evenement, debut, debut + datetime.timedelta(days=13)))
        assert debuts(collab) == [debut]

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/views/collaborateur_evenements.py:Calcule_occurences : la case « Inclure les "
                              "fériés » cochée devrait garder le jour férié ; elle l'exclut.")
    def test_recurrence_inclut_les_feries_si_coche(self, directeur_client, collab, type_evenement):
        debut = lundi_2999()
        semaine_suivante = debut + datetime.timedelta(days=7)
        Ferie.objects.create(type="variable", nom="Férié test", jour=semaine_suivante.day, mois=semaine_suivante.month, annee=2999)
        directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab.pk]), donnees_recurrence(
            collab, type_evenement, debut, debut + datetime.timedelta(days=13), recurrence_feries="on"))
        assert debuts(collab) == [debut, semaine_suivante]

    def test_modification(self, directeur_client, collab, type_evenement):
        evenement = EvenementCollaborateur.objects.create(
            collaborateur=collab, type_evenement=type_evenement, titre="Avant",
            date_debut=datetime.datetime(2999, 3, 5, 9), date_fin=datetime.datetime(2999, 3, 5, 10))
        url = reverse("collaborateur_evenements_modifier", args=[collab.pk, evenement.pk])
        assert directeur_client.get(url).status_code == 200
        response = directeur_client.post(url, donnees_evenement(collab, type_evenement, titre="Après"))
        assert response.status_code == 302
        evenement.refresh_from_db()
        assert evenement.titre == "Après" and evenement.date_debut.date() == dans(1)
        assert evenement.collaborateur == collab

    def test_suppression_unitaire_et_multiple(self, directeur_client, collab, type_evenement):
        evenements = [EvenementCollaborateur.objects.create(
            collaborateur=collab, type_evenement=type_evenement, date_debut=datetime.datetime(2999, 3, 5 + i, 9),
            date_fin=datetime.datetime(2999, 3, 5 + i, 10)) for i in range(3)]
        assert directeur_client.post(reverse("collaborateur_evenements_supprimer", args=[collab.pk, evenements[0].pk])).status_code == 302
        listepk = ";".join(str(e.pk) for e in evenements[1:])
        assert directeur_client.post(reverse("collaborateur_evenements_supprimer_plusieurs", args=[collab.pk, listepk])).status_code == 302
        assert not EvenementCollaborateur.objects.exists()

    def test_liste_avec_duree(self, directeur_client, collab, type_evenement):
        EvenementCollaborateur.objects.create(collaborateur=collab, type_evenement=type_evenement, titre="Accueil",
                                              date_debut=datetime.datetime(2999, 3, 5, 9, 0), date_fin=datetime.datetime(2999, 3, 5, 11, 30))
        EvenementCollaborateur.objects.create(collaborateur=Collaborateur_autre(), type_evenement=type_evenement, titre="Autre",
                                              date_debut=datetime.datetime(2999, 3, 5, 9, 0), date_fin=datetime.datetime(2999, 3, 5, 10, 0))
        lignes = lignes_liste(directeur_client, reverse("collaborateur_evenements_liste", args=[collab.pk]), COL_EVENEMENTS, ordre=2)
        assert len(lignes) == 1
        assert lignes[0]["duree"] == "2h30"
        assert lignes[0]["titre"] == "Accueil"
        assert lignes[0]["date_debut"] == "05/03/2999 09:00"
        assert "Présence" in lignes[0]["nom_type_evenement"]

    def test_ajout_hors_perimetre_refuse(self, directeur_client, collab_prive, type_evenement):
        response = directeur_client.post(reverse("collaborateur_evenements_ajouter", args=[collab_prive.pk]),
                                         donnees_evenement(collab_prive, type_evenement))
        assert response.status_code == 403
        assert not EvenementCollaborateur.objects.exists()
