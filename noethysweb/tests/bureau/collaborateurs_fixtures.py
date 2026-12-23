"""Fixtures et helpers partagés par les tests bureau des apps collaborateurs et locations.

Un collaborateur n'a pas de structure : il est visible d'un utilisateur s'il appartient à un groupe dont
il est superviseur, ou à un groupe sans superviseur (ou à aucun groupe... voir test_collaborateurs_scoping).
"""

import datetime

import pytest
from core.models import (
    Collaborateur,
    ContratCollaborateur,
    GroupeCollaborateurs,
    TypeEvenementCollaborateur,
    TypePosteCollaborateur,
)
from tests.unit.factories import StructureFactory, UtilisateurFactory

AJAX = {"HTTP_X_REQUESTED_WITH": "XMLHttpRequest"}


def datatable_params(colonnes, ordre=1):
    """Paramètres de la requête AJAX DataTables (la liste est servie en JSON)."""
    params = {"draw": "1", "start": "0", "length": "100", "search[value]": "", "search[regex]": "false",
              "order[0][column]": str(ordre), "order[0][dir]": "asc"}
    for index, nom in enumerate(colonnes):
        params.update({
            f"columns[{index}][data]": str(index), f"columns[{index}][name]": nom,
            f"columns[{index}][searchable]": "true", f"columns[{index}][orderable]": "true",
            f"columns[{index}][search][value]": "", f"columns[{index}][search][regex]": "false",
        })
    return params


def lignes_liste(client, url, colonnes, ordre=1):
    """Contenu d'une liste datatable : liste de dicts {nom_colonne: valeur}, dans l'ordre servi."""
    response = client.get(url, datatable_params(colonnes, ordre), **AJAX)
    assert response.status_code == 200
    return [{nom: ligne[str(i)] for i, nom in enumerate(colonnes)} for ligne in response.json()["data"]]


def dans(valeur):
    """Date relative à aujourd'hui (jours), pour éviter les dates qui expirent."""
    return datetime.date.today() + datetime.timedelta(days=valeur)


@pytest.fixture
def poste(db):
    return TypePosteCollaborateur.objects.create(nom="Animateur")


@pytest.fixture
def type_evenement(db):
    return TypeEvenementCollaborateur.objects.create(nom="Présence", type="ADDITION", couleur="#ff0000")


@pytest.fixture
def collab(db):
    """Collaborateur sans groupe : visible de tous les utilisateurs."""
    return Collaborateur.objects.create(nom="Martin", prenom="Alice", civilite="MME")


@pytest.fixture
def autre_directeur(db, organisateur):
    """Un autre directeur, rattaché à une autre structure."""
    user = UtilisateurFactory(username="autre_directeur")
    user.structures.add(StructureFactory(nom="Autre structure"))
    return user


@pytest.fixture
def autre_client(autre_directeur):
    from django.test import Client

    client = Client()
    client.force_login(autre_directeur)
    return client


@pytest.fixture
def groupe_prive(db, autre_directeur):
    """Groupe supervisé uniquement par l'autre directeur."""
    groupe = GroupeCollaborateurs.objects.create(nom="Groupe privé")
    groupe.superviseurs.add(autre_directeur)
    return groupe


@pytest.fixture
def collab_prive(db, groupe_prive):
    """Collaborateur invisible pour `directeur` (groupe supervisé par un autre)."""
    collab = Collaborateur.objects.create(nom="Secret", prenom="Bob")
    collab.groupes.add(groupe_prive)
    return collab


@pytest.fixture
def contrat(db, collab, poste):
    return ContratCollaborateur.objects.create(
        collaborateur=collab, type_poste=poste, date_debut=dans(-30), date_fin=dans(300)
    )
