# -*- coding: utf-8 -*-
"""
Création express d'une prestation depuis l'écran de saisie d'un règlement, pour
pouvoir y ventiler le règlement en cours (un don supplémentaire, par exemple).
"""

import datetime

import pytest
from django.test import RequestFactory
from django.urls import reverse

from core.models import Prestation
from fiche_famille.forms.famille_prestations import Formulaire_rapide
from fiche_famille.views.famille_prestations import Prestation_rapide
from fiche_famille.views.famille_reglements import Get_ventilation
from tests.unit.factories import (ActiviteFactory, FamilleFactory, InscriptionFactory,
                                  RattachementFactory, StructureFactory, UtilisateurFactory)


def requete(utilisateur, donnees):
    request = RequestFactory().post("/", donnees)
    request.user = utilisateur
    return request


@pytest.fixture
def contexte(db):
    structure = StructureFactory()
    utilisateur = UtilisateurFactory()
    utilisateur.structures.add(structure)
    famille = FamilleFactory()
    rattachement = RattachementFactory(famille=famille)
    return {"structure": structure, "utilisateur": utilisateur, "famille": famille,
            "individu": rattachement.individu}


@pytest.mark.django_db
def test_creation_avec_les_valeurs_implicites(contexte):
    """ Date du jour, catégorie "autre", aucune déduction """
    reponse = Prestation_rapide(requete(contexte["utilisateur"], {
        "idfamille": contexte["famille"].pk, "label": "Don supplementaire",
        "individu": contexte["individu"].pk, "montant": "25.00"}))
    assert reponse.status_code == 200

    prestation = Prestation.objects.get(label="Don supplementaire")
    assert prestation.date == datetime.date.today()
    assert prestation.categorie == "autre"
    assert prestation.famille_id == contexte["famille"].pk
    assert prestation.individu_id == contexte["individu"].pk
    assert prestation.montant == prestation.montant_initial == 25
    assert prestation.deduction_set.count() == 0


@pytest.mark.django_db
def test_formulaire_limite_aux_champs_utiles(contexte):
    """ Ni date, ni déduction, ni tarification : la saisie doit rester express """
    formulaire = Formulaire_rapide(request=requete(contexte["utilisateur"], {}),
                                   idfamille=contexte["famille"].pk)
    assert set(formulaire.fields) <= {"label", "individu", "activite", "montant"}
    assert "date" not in formulaire.fields
    assert "deductions" not in formulaire.fields


@pytest.mark.django_db
def test_champ_activite_masque_si_aucune_inscription(contexte):
    """ Inutile d'encombrer la saisie d'un don quand la famille n'est inscrite nulle part """
    formulaire = Formulaire_rapide(request=requete(contexte["utilisateur"], {}),
                                   idfamille=contexte["famille"].pk)
    assert "activite" not in formulaire.fields


@pytest.mark.django_db
def test_activites_limitees_aux_inscriptions_de_la_famille(contexte):
    """ Seules les activités où la famille est inscrite sont proposées """
    activite_inscrite = ActiviteFactory(structure=contexte["structure"])
    ActiviteFactory(structure=contexte["structure"])   # non inscrite : ne doit pas sortir
    InscriptionFactory(famille=contexte["famille"], individu=contexte["individu"],
                       activite=activite_inscrite)

    formulaire = Formulaire_rapide(request=requete(contexte["utilisateur"], {}),
                                   idfamille=contexte["famille"].pk)
    assert list(formulaire.fields["activite"].queryset) == [activite_inscrite]


@pytest.mark.django_db
def test_activite_d_une_autre_structure_non_proposee(contexte):
    """ Sinon on créerait une prestation que la table de ventilation n'affiche pas,
        donc impossible à ventiler. """
    activite_etrangere = ActiviteFactory(structure=StructureFactory())
    InscriptionFactory(famille=contexte["famille"], individu=contexte["individu"],
                       activite=activite_etrangere)

    formulaire = Formulaire_rapide(request=requete(contexte["utilisateur"], {}),
                                   idfamille=contexte["famille"].pk)
    assert "activite" not in formulaire.fields


@pytest.mark.django_db
def test_label_et_montant_obligatoires(contexte):
    reponse = Prestation_rapide(requete(contexte["utilisateur"], {
        "idfamille": contexte["famille"].pk, "label": "", "montant": ""}))
    assert reponse.status_code == 401
    assert not Prestation.objects.exists()


@pytest.mark.django_db
def test_prestation_sans_activite_est_ventilable(contexte):
    """ Régression : le filtre sur les activités autorisées masquait les dons, qui
        n'ont pas d'activité — ils étaient donc impossibles à ventiler. """
    Prestation.objects.create(
        famille=contexte["famille"], individu=contexte["individu"], activite=None,
        categorie="autre", label="Don sans activite", date=datetime.date.today(),
        date_valeur=datetime.date.today(), montant=25, montant_initial=25)

    reponse = Get_ventilation(requete(contexte["utilisateur"], {
        "regroupement": "date", "idfamille": contexte["famille"].pk, "idreglement": 0}))
    assert "Don sans activite" in reponse.content.decode("utf-8")


@pytest.mark.django_db
def test_prestation_d_une_autre_structure_reste_masquee(contexte):
    """ Le cloisonnement par structure doit continuer de s'appliquer """
    activite_etrangere = ActiviteFactory(structure=StructureFactory())
    Prestation.objects.create(
        famille=contexte["famille"], activite=activite_etrangere,
        categorie="autre", label="Prestation hors perimetre", date=datetime.date.today(),
        date_valeur=datetime.date.today(), montant=25, montant_initial=25)

    reponse = Get_ventilation(requete(contexte["utilisateur"], {
        "regroupement": "date", "idfamille": contexte["famille"].pk, "idreglement": 0}))
    assert "Prestation hors perimetre" not in reponse.content.decode("utf-8")


@pytest.mark.django_db
def test_famille_absente_refusee(contexte):
    reponse = Prestation_rapide(requete(contexte["utilisateur"], {
        "label": "Sans famille", "montant": "10.00"}))
    assert reponse.status_code == 400
