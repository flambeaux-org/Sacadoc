"""Règles métier des collaborateurs : génération des évènements depuis un modèle de planning,
évènement compris dans un contrat, pièces à fournir."""

import datetime

import pytest
from collaborateurs.utils.utils_evenements import Generation_evenements, Is_evenement_in_contrat
from collaborateurs.utils.utils_pieces_manquantes import Get_pieces_manquantes
from core.models import (
    Collaborateur,
    ContratCollaborateur,
    EvenementCollaborateur,
    Ferie,
    LigneModelePlanningCollaborateur,
    ModelePlanningCollaborateur,
    PieceCollaborateur,
    TypePieceCollaborateur,
    TypePosteCollaborateur,
    TypeQualificationCollaborateur,
    Vacance,
)
from django.urls import reverse
from tests.bureau.collaborateurs_fixtures import *  # noqa: F401,F403
from tests.bureau.collaborateurs_fixtures import dans

JOUR = datetime.timedelta(days=1)
H = datetime.time


def lundi(semaine=0):
    """Un lundi de mars 2999 (loin des jours fériés fixes et des vacances)."""
    debut = datetime.date(2999, 3, 1)
    return debut + datetime.timedelta(days=(7 - debut.weekday()) % 7 + 7 * semaine)


def dt(date, heure, minute=0):
    return datetime.datetime.combine(date, H(heure, minute))


def evenement(debut, fin):
    return EvenementCollaborateur(date_debut=debut, date_fin=fin)


def contrat_de(debut, fin=None):
    return ContratCollaborateur(date_debut=debut, date_fin=fin)


@pytest.fixture
def modele(db, type_evenement):
    """Modèle « lundi 9h-12h, toutes périodes »."""
    modele = ModelePlanningCollaborateur.objects.create(nom="Lundi matin")
    LigneModelePlanningCollaborateur.objects.create(modele=modele, jour=0, periode="TOUTES", heure_debut=H(9), heure_fin=H(12),
                                                    type_evenement=type_evenement, titre="Accueil")
    return modele


@pytest.fixture
def contrat_ouvert(collab, poste):
    """CDI commencé avant la période de test."""
    return ContratCollaborateur.objects.create(collaborateur=collab, type_poste=poste, date_debut=lundi() - 10 * JOUR)


def generer(collab, modeles, debut, fin):
    return Generation_evenements(idcollaborateur=collab.pk, modeles=modeles, date_debut=debut, date_fin=fin)


def debuts(collab):
    return sorted(e.date_debut.date() for e in EvenementCollaborateur.objects.filter(collaborateur=collab))


class TestIsEvenementInContrat:
    def test_sans_contrat(self):
        assert Is_evenement_in_contrat(evenement=evenement(dt(lundi(), 9), dt(lundi(), 10)), contrats=[]) is False

    def test_contrat_sans_fin_apres_le_debut(self):
        assert Is_evenement_in_contrat(evenement=evenement(dt(lundi(), 9), dt(lundi(), 10)), contrats=[contrat_de(lundi())])

    def test_contrat_sans_fin_avant_le_debut(self):
        assert not Is_evenement_in_contrat(evenement=evenement(dt(lundi(), 9), dt(lundi(), 10)), contrats=[contrat_de(lundi() + JOUR)])

    def test_contrat_borne_evenement_dedans(self):
        c = contrat_de(lundi(), lundi() + 2 * JOUR)
        assert Is_evenement_in_contrat(evenement=evenement(dt(lundi(), 9), dt(lundi() + 2 * JOUR, 18)), contrats=[c])

    def test_contrat_borne_evenement_depasse_la_fin(self):
        c = contrat_de(lundi(), lundi() + JOUR)
        assert not Is_evenement_in_contrat(evenement=evenement(dt(lundi(), 9), dt(lundi() + 2 * JOUR, 10)), contrats=[c])

    def test_contrat_borne_evenement_avant_le_debut(self):
        c = contrat_de(lundi(), lundi() + 5 * JOUR)
        assert not Is_evenement_in_contrat(evenement=evenement(dt(lundi() - JOUR, 9), dt(lundi() - JOUR, 10)), contrats=[c])

    def test_un_seul_contrat_suffit(self):
        contrats = [contrat_de(lundi() - 20 * JOUR, lundi() - 10 * JOUR), contrat_de(lundi() - JOUR)]
        assert Is_evenement_in_contrat(evenement=evenement(dt(lundi(), 9), dt(lundi(), 10)), contrats=contrats)

    def test_evenement_a_cheval_sur_deux_contrats_refuse(self):
        contrats = [contrat_de(lundi() - 5 * JOUR, lundi()), contrat_de(lundi() + JOUR, lundi() + 9 * JOUR)]
        assert not Is_evenement_in_contrat(evenement=evenement(dt(lundi(), 20), dt(lundi() + JOUR, 8)), contrats=contrats)


@pytest.mark.django_db
class TestGenerationEvenements:
    def test_genere_un_evenement_par_semaine(self, collab, modele, contrat_ouvert, type_evenement):
        resultat = generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        assert resultat["resultat"] == "ok"
        assert len(resultat["evenements_valides"]) == 2 and resultat["evenements_refus"] == []
        assert debuts(collab) == [lundi(), lundi(1)]
        evenement = EvenementCollaborateur.objects.get(date_debut__date=lundi())
        assert (evenement.date_debut, evenement.date_fin) == (dt(lundi(), 9), dt(lundi(), 12))
        assert (evenement.titre, evenement.type_evenement, evenement.collaborateur) == ("Accueil", type_evenement, collab)

    def test_aucune_ligne_dans_la_periode(self, collab, modele, contrat_ouvert):
        resultat = generer(collab, [modele], lundi() + JOUR, lundi() + 6 * JOUR)
        assert resultat["resultat"] == "erreur"
        assert "aucun évènement" in resultat["message_erreur"]
        assert not EvenementCollaborateur.objects.exists()

    def test_modele_sans_ligne(self, collab, contrat_ouvert):
        vide = ModelePlanningCollaborateur.objects.create(nom="Vide")
        assert generer(collab, [vide], lundi(), lundi() + 13 * JOUR)["resultat"] == "erreur"

    def test_hors_contrat_refuse(self, collab, modele, poste):
        ContratCollaborateur.objects.create(collaborateur=collab, type_poste=poste, date_debut=lundi() + JOUR)
        resultat = generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        # le contrat démarre mardi : seul le lundi de la semaine 2 est couvert
        assert len(resultat["evenements_refus"]) == 1 and len(resultat["evenements_valides"]) == 1
        assert debuts(collab) == [lundi(1)]

    def test_sans_aucun_contrat_tout_est_refuse(self, collab, modele):
        resultat = generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        assert resultat["resultat"] == "ok" and resultat["evenements_valides"] == []
        assert len(resultat["evenements_refus"]) == 2
        assert not EvenementCollaborateur.objects.exists()

    def test_contrat_termine_avant_la_fin_de_la_periode(self, collab, modele, poste):
        ContratCollaborateur.objects.create(collaborateur=collab, type_poste=poste, date_debut=lundi() - JOUR, date_fin=lundi() + 3 * JOUR)
        resultat = generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        assert debuts(collab) == [lundi()] and len(resultat["evenements_refus"]) == 1

    def test_contrat_d_un_autre_collaborateur_ignore(self, collab, modele, poste):
        autre = Collaborateur.objects.create(nom="Autre", prenom="A")
        ContratCollaborateur.objects.create(collaborateur=autre, type_poste=poste, date_debut=lundi() - JOUR)
        assert generer(collab, [modele], lundi(), lundi() + 6 * JOUR)["evenements_valides"] == []

    def test_conflit_avec_un_evenement_existant(self, collab, modele, contrat_ouvert, type_evenement):
        EvenementCollaborateur.objects.create(collaborateur=collab, type_evenement=type_evenement, date_debut=dt(lundi(), 11), date_fin=dt(lundi(), 13))
        EvenementCollaborateur.objects.create(collaborateur=collab, type_evenement=type_evenement, date_debut=dt(lundi(1), 14), date_fin=dt(lundi(1), 15))
        resultat = generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        assert [e.date_debut.date() for e in resultat["evenements_refus"]] == [lundi()]
        assert [e.date_debut.date() for e in resultat["evenements_valides"]] == [lundi(1)]
        assert EvenementCollaborateur.objects.filter(collaborateur=collab).count() == 3

    def test_evenement_d_un_autre_collaborateur_sans_conflit(self, collab, modele, contrat_ouvert, type_evenement):
        autre = Collaborateur.objects.create(nom="Autre", prenom="A")
        EvenementCollaborateur.objects.create(collaborateur=autre, type_evenement=type_evenement, date_debut=dt(lundi(), 9), date_fin=dt(lundi(), 12))
        assert len(generer(collab, [modele], lundi(), lundi() + 6 * JOUR)["evenements_valides"]) == 1

    def test_deuxieme_application_ne_cree_rien(self, collab, modele, contrat_ouvert):
        generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        resultat = generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        assert resultat["evenements_valides"] == [] and len(resultat["evenements_refus"]) == 2
        assert EvenementCollaborateur.objects.count() == 2

    def test_deux_modeles_qui_se_chevauchent(self, collab, modele, contrat_ouvert, type_evenement):
        autre = ModelePlanningCollaborateur.objects.create(nom="Fin de matinée")
        LigneModelePlanningCollaborateur.objects.create(modele=autre, jour=0, heure_debut=H(11), heure_fin=H(13), type_evenement=type_evenement)
        resultat = generer(collab, [modele, autre], lundi(), lundi() + 6 * JOUR)
        assert len(resultat["evenements_valides"]) == 1 and len(resultat["evenements_refus"]) == 1
        assert EvenementCollaborateur.objects.get().date_debut.hour == 9

    def test_deux_modeles_complementaires(self, collab, modele, contrat_ouvert, type_evenement):
        apres_midi = ModelePlanningCollaborateur.objects.create(nom="Après-midi")
        LigneModelePlanningCollaborateur.objects.create(modele=apres_midi, jour=0, heure_debut=H(14), heure_fin=H(17), type_evenement=type_evenement)
        resultat = generer(collab, [modele, apres_midi], lundi(), lundi() + 6 * JOUR)
        assert len(resultat["evenements_valides"]) == 2

    def test_jours_feries_exclus_par_defaut(self, collab, modele, contrat_ouvert):
        Ferie.objects.create(type="variable", nom="Férié test", jour=lundi(1).day, mois=lundi(1).month, annee=2999)
        generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        assert debuts(collab) == [lundi()]

    def test_ferie_fixe_exclu_chaque_annee(self, collab, modele, contrat_ouvert):
        Ferie.objects.create(type="fixe", nom="Férié fixe", jour=lundi().day, mois=lundi().month)
        generer(collab, [modele], lundi(), lundi() + 6 * JOUR)
        assert not EvenementCollaborateur.objects.exists()

    def test_jours_feries_inclus_si_le_modele_le_demande(self, collab, modele, contrat_ouvert):
        modele.inclure_feries = True
        modele.save()
        Ferie.objects.create(type="variable", nom="Férié test", jour=lundi(1).day, mois=lundi(1).month, annee=2999)
        generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        assert debuts(collab) == [lundi(), lundi(1)]

    @pytest.mark.parametrize("periode, attendu", [("TOUTES", [0, 1]), ("SCOLAIRES", [0]), ("VACANCES", [1])])
    def test_periodes_scolaires_et_vacances(self, collab, modele, contrat_ouvert, periode, attendu):
        Vacance.objects.create(nom="Vacances de Pâques", annee=2999, date_debut=lundi(1), date_fin=lundi(1) + 4 * JOUR)
        LigneModelePlanningCollaborateur.objects.filter(modele=modele).update(periode=periode)
        generer(collab, [modele], lundi(), lundi() + 13 * JOUR)
        assert debuts(collab) == [lundi(i) for i in attendu]

    def test_plusieurs_jours_dans_un_modele(self, collab, modele, contrat_ouvert, type_evenement):
        LigneModelePlanningCollaborateur.objects.create(modele=modele, jour=4, heure_debut=H(14), heure_fin=H(18), type_evenement=type_evenement)
        generer(collab, [modele], lundi(), lundi() + 6 * JOUR)
        assert debuts(collab) == [lundi(), lundi() + 4 * JOUR]

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/utils/utils_evenements.py:Generation_evenements ignore "
                              "TypeEvenementCollaborateur.chevauchement_possible : un type d'évènement qui autorise le "
                              "chevauchement est quand même refusé en cas de conflit.")
    def test_type_avec_chevauchement_possible(self, collab, modele, contrat_ouvert, type_evenement):
        type_evenement.chevauchement_possible = True
        type_evenement.save()
        EvenementCollaborateur.objects.create(collaborateur=collab, type_evenement=type_evenement, date_debut=dt(lundi(), 10), date_fin=dt(lundi(), 11))
        resultat = generer(collab, [modele], lundi(), lundi() + 6 * JOUR)
        assert len(resultat["evenements_valides"]) == 1


@pytest.mark.django_db
class TestPiecesManquantes:
    def test_aucun_type_de_piece(self, collab):
        assert Get_pieces_manquantes(collaborateur=collab) == []

    def test_piece_obligatoire_manquante_puis_fournie(self, collab):
        type_piece = TypePieceCollaborateur.objects.create(nom="Casier", obligatoire="OUI")
        [resultat] = Get_pieces_manquantes(collaborateur=collab)
        assert (resultat["label"], resultat["valide"], resultat["type_piece"]) == ("Casier", False, type_piece)
        assert resultat["href"] == reverse("collaborateur_pieces_saisie_rapide", args=[collab.pk, type_piece.pk])

        PieceCollaborateur.objects.create(collaborateur=collab, type_piece=type_piece, date_debut=dans(-5), date_fin=dans(5))
        [resultat] = Get_pieces_manquantes(collaborateur=collab)
        assert resultat["valide"] is True and resultat["href"] is None
        assert Get_pieces_manquantes(collaborateur=collab, only_invalides=True) == []

    def test_piece_expiree_est_invalide(self, collab):
        type_piece = TypePieceCollaborateur.objects.create(nom="Casier", obligatoire="OUI")
        PieceCollaborateur.objects.create(collaborateur=collab, type_piece=type_piece, date_debut=dans(-50), date_fin=dans(-1))
        assert [r["valide"] for r in Get_pieces_manquantes(collaborateur=collab)] == [False]

    def test_date_de_reference(self, collab):
        type_piece = TypePieceCollaborateur.objects.create(nom="Casier", obligatoire="OUI")
        PieceCollaborateur.objects.create(collaborateur=collab, type_piece=type_piece, date_debut=dans(-5), date_fin=dans(20))
        assert Get_pieces_manquantes(collaborateur=collab, date_reference=dans(10), only_invalides=True) == []
        assert len(Get_pieces_manquantes(collaborateur=collab, date_reference=dans(30), only_invalides=True)) == 1

    def test_piece_d_un_autre_collaborateur_ne_compte_pas(self, collab):
        type_piece = TypePieceCollaborateur.objects.create(nom="Casier", obligatoire="OUI")
        autre = Collaborateur.objects.create(nom="Autre", prenom="A")
        PieceCollaborateur.objects.create(collaborateur=autre, type_piece=type_piece, date_debut=dans(-5), date_fin=dans(5))
        assert len(Get_pieces_manquantes(collaborateur=collab, only_invalides=True)) == 1

    def test_piece_non_obligatoire_jamais_demandee(self, collab):
        TypePieceCollaborateur.objects.create(nom="Facultative", obligatoire="NON")
        assert Get_pieces_manquantes(collaborateur=collab) == []

    def test_piece_liee_a_une_qualification(self, collab):
        bafa = TypeQualificationCollaborateur.objects.create(nom="BAFA")
        type_piece = TypePieceCollaborateur.objects.create(nom="Diplôme BAFA", obligatoire="QUALIFICATIONS")
        type_piece.qualifications.add(bafa)
        assert Get_pieces_manquantes(collaborateur=collab) == []
        collab.qualifications.add(bafa)
        assert [r["label"] for r in Get_pieces_manquantes(collaborateur=collab)] == ["Diplôme BAFA"]

    def test_piece_liee_a_une_autre_qualification(self, collab):
        bafa = TypeQualificationCollaborateur.objects.create(nom="BAFA")
        bafd = TypeQualificationCollaborateur.objects.create(nom="BAFD")
        type_piece = TypePieceCollaborateur.objects.create(nom="Diplôme BAFD", obligatoire="QUALIFICATIONS")
        type_piece.qualifications.add(bafd)
        collab.qualifications.add(bafa)
        assert Get_pieces_manquantes(collaborateur=collab) == []

    def test_piece_liee_a_un_poste(self, collab, poste):
        type_piece = TypePieceCollaborateur.objects.create(nom="Permis", obligatoire="POSTES")
        type_piece.postes.add(poste)
        assert Get_pieces_manquantes(collaborateur=collab) == []
        ContratCollaborateur.objects.create(collaborateur=collab, type_poste=poste, date_debut=dans(-10))
        assert [r["label"] for r in Get_pieces_manquantes(collaborateur=collab)] == ["Permis"]

    def test_poste_d_un_contrat_termine_ignore(self, collab, poste):
        type_piece = TypePieceCollaborateur.objects.create(nom="Permis", obligatoire="POSTES")
        type_piece.postes.add(poste)
        ContratCollaborateur.objects.create(collaborateur=collab, type_poste=poste, date_debut=dans(-100), date_fin=dans(-1))
        assert Get_pieces_manquantes(collaborateur=collab) == []

    def test_poste_different_ignore(self, collab, poste):
        autre_poste = TypePosteCollaborateur.objects.create(nom="Directeur")
        type_piece = TypePieceCollaborateur.objects.create(nom="Permis", obligatoire="POSTES")
        type_piece.postes.add(autre_poste)
        ContratCollaborateur.objects.create(collaborateur=collab, type_poste=poste, date_debut=dans(-10))
        assert Get_pieces_manquantes(collaborateur=collab) == []

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: collaborateurs/utils/utils_pieces_manquantes.py:Get_pieces_manquantes cherche les contrats "
                              "actifs avec datetime.date.today() au lieu de date_reference (les pièces, elles, utilisent date_reference).")
    def test_contrat_evalue_a_la_date_de_reference(self, collab, poste):
        type_piece = TypePieceCollaborateur.objects.create(nom="Permis", obligatoire="POSTES")
        type_piece.postes.add(poste)
        ContratCollaborateur.objects.create(collaborateur=collab, type_poste=poste, date_debut=dans(-10), date_fin=dans(30))
        # à J+60 le contrat est terminé : le permis n'est plus exigé
        assert Get_pieces_manquantes(collaborateur=collab, date_reference=dans(60)) == []
