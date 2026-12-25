import json
import os
from unittest import mock

import pytest
import requests
from django.core.cache import cache
from django.urls import reverse

from noethysweb import version
from outils.utils import utils_update
from tests.unit.factories import UtilisateurFactory


def _release(tag, body="- modif", draft=False, prerelease=False):
    return {
        "tag_name": tag,
        "body": body,
        "html_url": f"https://github.com/flambeaux-org/Sacadoc/releases/tag/{tag}",
        "published_at": "2027-01-15T10:00:00Z",
        "draft": draft,
        "prerelease": prerelease,
    }


@pytest.fixture(autouse=True)
def _vide_cache():
    cache.delete(utils_update.CACHE_KEY_RELEASES)
    yield
    cache.delete(utils_update.CACHE_KEY_RELEASES)


@pytest.fixture
def github():
    """Simule l'API GitHub des releases."""
    with mock.patch.object(utils_update.requests, "get") as get:
        def repondre(releases):
            get.return_value.json.return_value = releases
            get.return_value.raise_for_status.return_value = None
            return get
        yield repondre


@pytest.fixture
def control_dir(tmp_path, settings):
    settings.SACADOC_UPDATE_CONTROL_DIR = str(tmp_path)
    return tmp_path


class TestVersion:
    @pytest.mark.parametrize("texte, attendu", [
        ("1.3.5.7.8", (1, 3, 5, 7, 8)),
        ("2027.01.15", (2027, 1, 15)),
        ("2027.01.15-2", (2027, 1, 15, 2)),
        ("0.0.0", (0, 0, 0)),
    ])
    def test_formats_valides(self, texte, attendu):
        assert version.GetVersionTuple(texte) == attendu

    @pytest.mark.parametrize("texte", ["", None, "main", "v1.2.3", "1", "2027.01.15-rc1", "refs/heads/main", "1.2.3.4.5.6"])
    def test_formats_invalides(self, texte):
        assert version.GetVersionTuple(texte) is None

    def test_calendaire_apres_historique(self):
        assert version.GetVersionTuple("2027.01.15") > version.GetVersionTuple("1.3.5.7.8")

    def test_suffixe_apres_version_simple(self):
        assert version.GetVersionTuple("2027.01.15") < version.GetVersionTuple("2027.01.15-1") < version.GetVersionTuple("2027.01.15-2")
        assert version.GetVersionTuple("2027.01.15-9") < version.GetVersionTuple("2027.01.16")

    @pytest.mark.parametrize("texte, attendu", [("0.0.0", True), ("main", True), ("1.3.5.7.8", False), ("2027.01.15", False)])
    def test_version_de_dev(self, texte, attendu):
        assert version.IsDevVersion(texte) is attendu


class TestRechercheUpdate:
    def test_version_de_dev_ne_cherche_pas(self, github):
        get = github([_release("2027.01.15")])
        with mock.patch.object(version, "VERSION", "0.0.0"):
            assert utils_update.search_update() is None
        get.assert_not_called()

    def test_plus_recente_choisie(self, github):
        github([_release("1.3.5.7.9"), _release("2027.01.15"), _release("2027.01.15-1"), _release("1.3.5.7.7")])
        with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
            assert utils_update.search_update() == "2027.01.15-1"

    def test_ignore_brouillons_et_prereleases(self, github):
        github([_release("2027.02.01", prerelease=True), _release("2027.03.01", draft=True), _release("2027.01.15")])
        with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
            assert utils_update.search_update() == "2027.01.15"

    def test_ignore_tags_invalides(self, github):
        github([_release("test"), _release("1.3.5.7.8")])
        with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
            assert utils_update.search_update() is None

    def test_github_injoignable(self):
        with mock.patch.object(utils_update.requests, "get", side_effect=requests.exceptions.ConnectionError):
            with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
                assert utils_update.search_update() is None
                version_dispo, changelog = utils_update.get_changelog()
        assert version_dispo is None
        assert "pas pu être récupéré" in changelog

    def test_resultat_mis_en_cache(self, github):
        get = github([_release("2027.01.15")])
        with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
            utils_update.search_update()
            utils_update.get_changelog()
        assert get.call_count == 1


@pytest.mark.django_db
class TestBoutonActualiser:
    def test_affiche_la_nouvelle_version(self, client, control_dir, github):
        client.force_login(UtilisateurFactory())
        with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
            github([_release("1.3.5.7.8")])
            assert 'name="actualiser"' in client.get(reverse("update")).content.decode()
            github([_release("2027.01.15")])
            assert client.get(reverse("update")).context["version_disponible"] is None
            response = client.post(reverse("update"), {"actualiser": "1"}, follow=True)
        assert response.context["version_disponible"] == "2027.01.15"
        # Actualiser ne doit pas lancer la mise à jour
        assert not (control_dir / utils_update.REQUEST_FILE).exists()

    def test_github_injoignable(self, client):
        client.force_login(UtilisateurFactory())
        with mock.patch.object(utils_update.requests, "get", side_effect=requests.exceptions.ConnectionError):
            response = client.post(reverse("update"), {"actualiser": "1"}, follow=True)
        assert [m.level_tag for m in response.context["messages"]] == ["error"]


class TestChangelog:
    def test_contenu_echappe(self, github):
        github([_release("2027.01.15", body="- correction <script>alert(1)</script>")])
        with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
            version_dispo, changelog = utils_update.get_changelog()
        assert version_dispo == "2027.01.15"
        assert "Version 2027.01.15</a> - 2027-01-15" in changelog
        assert "<script>" not in changelog
        assert "&lt;script&gt;" in changelog


class TestDemandeUpdate:
    def test_sans_repertoire_de_controle(self, settings):
        settings.SACADOC_UPDATE_CONTROL_DIR = None
        succes, message = utils_update.Update()
        assert succes is False
        assert "pas disponible" in message

    def test_aucune_nouvelle_version(self, control_dir, github):
        github([_release("1.3.5.7.8")])
        with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
            succes, _ = utils_update.Update()
        assert succes is False
        assert not (control_dir / utils_update.REQUEST_FILE).exists()

    def test_depose_la_demande(self, control_dir, github):
        github([_release("2027.01.15")])
        with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
            succes, message = utils_update.Update(utilisateur="admin")
        assert succes is True
        assert "2027.01.15" in message
        demande = json.loads((control_dir / utils_update.REQUEST_FILE).read_text())
        assert demande["version"] == "2027.01.15"
        assert demande["requested_by"] == "admin"
        # Pas de fichier temporaire laissé derrière
        assert os.listdir(control_dir) == [utils_update.REQUEST_FILE]
        assert utils_update.get_update_status() == {"state": "pending"}

    def test_refuse_si_deja_en_cours(self, control_dir, github):
        github([_release("2027.01.15")])
        (control_dir / utils_update.STATUS_FILE).write_text(json.dumps({"state": "running", "version": "2027.01.15"}))
        with mock.patch.object(version, "VERSION", "1.3.5.7.8"):
            succes, message = utils_update.Update()
        assert succes is False
        assert "déjà en cours" in message


class TestStatut:
    def test_sans_statut(self, control_dir):
        assert utils_update.get_update_status() is None
        assert utils_update.is_update_in_progress() is False

    def test_statut_de_l_agent(self, control_dir):
        statut = {"state": "rolled_back", "version": "2027.01.15", "message": "health check", "finished_at": "2027-01-15 10:00"}
        (control_dir / utils_update.STATUS_FILE).write_text(json.dumps(statut))
        assert utils_update.get_update_status() == statut
        assert utils_update.is_update_in_progress() is False

    def test_statut_illisible(self, control_dir):
        (control_dir / utils_update.STATUS_FILE).write_text("{pas du json")
        assert utils_update.get_update_status() is None
