import datetime
import io
import json
import os
import pickle
import sqlite3
import zipfile
from decimal import Decimal

import pytest
from PIL import Image
from django.contrib.auth.hashers import check_password
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.db import connection, models
from django.urls import reverse
from django_cryptography.fields import EncryptedMixin

from core.models import Famille, Individu
from outils.utils import utils_anonymisation as ua
from tests.unit.factories import PieceFactory, UtilisateurFactory, create_famille_complete

CANARI = "CANARI"
CANARI_CONSERVE = "0612345678 canari@secret.fr"


def _exporter(tmp_path):
    """Lance l'export et renvoie (connexion à la base exportée, archive)."""
    ua.Exporter(str(tmp_path / "export.zip"))
    archive = zipfile.ZipFile(tmp_path / "export.zip")
    archive.extract("db.sqlite3", tmp_path)
    return sqlite3.connect(tmp_path / "db.sqlite3"), archive


def _valeur(champ):
    """Valeur identifiable pour le champ, ou valeur neutre pour les types sans texte."""
    if isinstance(champ, models.FileField):
        return "CANARI.pdf"
    if (ua.Get_nom_modele(champ.model), champ.name) == ("ModeleDocument", "objets"):
        return json.dumps([{"text": "CANARI {FAMILLE_NOM}", "nom": "CANARI", "src": "data:CANARI", "champ": "x"}])
    if (ua.Get_nom_modele(champ.model), champ.name) == ("ModeleImpression", "options"):
        return json.dumps({"texte_titre": "CANARI", "afficher_titre": True})
    if champ.is_relation or isinstance(champ, (models.AutoField, models.IntegerField)):
        return 1
    if isinstance(champ, models.BooleanField):
        return True
    if isinstance(champ, models.DecimalField):
        return Decimal("12345.67") if isinstance(champ, EncryptedMixin) else Decimal(1)
    if isinstance(champ, models.FloatField):
        return 1.0
    if isinstance(champ, models.DurationField):
        return datetime.timedelta(1)
    if isinstance(champ, models.DateTimeField):
        return datetime.datetime(2020, 1, 1)
    if isinstance(champ, models.DateField):
        return datetime.date(2020, 1, 1)
    if isinstance(champ, models.TimeField):
        return datetime.time(1)
    if champ.choices and not isinstance(champ, EncryptedMixin):
        return "bloc_texte" if champ.name == "controle" else str(champ.flatchoices[0][0])
    if isinstance(champ, models.GenericIPAddressField):
        return "1.2.3.4"
    return (CANARI_CONSERVE if ua.Is_conserve(champ) else CANARI)[:champ.max_length]


@pytest.mark.django_db(transaction=True)
def test_aucun_champ_texte_ne_survit(tmp_path):
    """Remplit tous les champs de tous les modèles et vérifie que rien d'identifiable ne sort."""
    with connection.constraint_checks_disabled(), connection.cursor() as curseur:
        for modele in ua.Get_modeles():
            if modele._meta.app_label in ("contenttypes", "auth"):
                continue
            champs = modele._meta.local_fields
            curseur.execute(
                "INSERT INTO %s (%s) VALUES (%s)" % (ua.Q(modele._meta.db_table), ", ".join(ua.Q(c.column) for c in champs), ", ".join(["%s"] * len(champs))),
                [c.get_db_prep_save(_valeur(c), connection) for c in champs],
            )
        curseur.execute("CREATE TABLE ancien_plugin (nom TEXT)")
        curseur.execute("INSERT INTO ancien_plugin VALUES ('CANARI')")
    try:
        base, archive = _exporter(tmp_path)
    finally:
        with connection.cursor() as curseur:
            curseur.execute("DROP TABLE ancien_plugin")

    # Octets bruts : couvre aussi les pages libérées et les index
    contenu = (tmp_path / "db.sqlite3").read_bytes()
    for secret in (b"CANARI", b"0612345678", b"canari@secret.fr", b"1.2.3.4"):
        assert secret not in contenu, secret
    assert not [nom for nom in archive.namelist() if "CANARI" in nom]

    # Champs chiffrés : stockés en clair dans l'export, aucun n'a gardé sa valeur
    nbre = 0
    for modele in ua.Get_modeles():
        for champ in modele._meta.local_fields:
            if isinstance(champ, EncryptedMixin):
                for (valeur,) in base.execute("SELECT %s FROM %s WHERE %s IS NOT NULL" % (ua.Q(champ.column), ua.Q(modele._meta.db_table), ua.Q(champ.column))):
                    clair = pickle.loads(valeur)
                    assert "CANARI" not in str(clair) and "12345.67" not in str(clair), champ
                    nbre += 1
    assert nbre > 30

    # La base source est intacte et de nouveau utilisée, avec sa propre clé
    assert Individu.objects.get().ville_resid == CANARI


@pytest.mark.django_db(transaction=True)
def test_export_utilisable(tmp_path):
    user, famille, rattachements = create_famille_complete(username="famille999")
    # Identifiant déjà pris par un autre compte : ne doit pas heurter la contrainte d'unicité
    autre = UtilisateurFactory(username="famille%d" % famille.pk)
    famille.internet_identifiant = "famille999"
    famille.save()
    titulaire, enfant = [rattachement.individu for rattachement in rattachements]
    titulaire.photo = "individus/portrait.jpg"
    titulaire.mail = "vrai@mail.fr"
    titulaire.save()
    piece = PieceFactory(famille=famille, individu=enfant, document="pieces/certificat.pdf", type_piece__nom="Certificat medical",
                         date_debut="2024-01-01", date_fin="2030-01-01")

    base, archive = _exporter(tmp_path)
    individus = dict((ligne[0], ligne[1:]) for ligne in base.execute("SELECT IDindividu, nom, mail, photo FROM individus"))
    assert individus[titulaire.pk][0] == individus[enfant.pk][0] != "Titulaire"
    assert individus[titulaire.pk][1] == "individu%d@example.org" % titulaire.pk
    assert individus[titulaire.pk][2] in [nom[len("media/"):] for nom in archive.namelist()]
    assert individus[enfant.pk][1] == ""
    pdf = archive.read("media/%s" % base.execute("SELECT document FROM pieces WHERE IDpiece = ?", [piece.pk]).fetchone()[0])
    assert b"Certificat medical" in pdf and individus[enfant.pk][0].encode() in pdf
    assert b"Enfant" not in pdf
    Image.open(io.BytesIO(archive.read("media/%s" % individus[titulaire.pk][2]))).verify()

    comptes = dict((ligne[0], ligne[1:]) for ligne in base.execute("SELECT id, username, password FROM core_utilisateur"))
    assert comptes[user.pk][0] == "famille%d" % famille.pk
    assert comptes[autre.pk][0] == "utilisateur%d" % autre.pk
    assert check_password(ua.MOT_DE_PASSE, comptes[user.pk][1])
    nom, identifiant = base.execute("SELECT nom, internet_identifiant FROM familles").fetchone()
    assert nom.startswith(individus[titulaire.pk][0])
    assert comptes[user.pk][0].encode() in identifiant
    assert base.execute("PRAGMA foreign_key_check").fetchall() == []

    assert Famille.objects.get().nom == famille.nom
    assert os.listdir(tmp_path).count("export.zip.travail") == 0


@pytest.mark.django_db(transaction=True)
def test_echec_ne_laisse_rien(tmp_path, monkeypatch):
    def Echouer(self):
        raise ValueError
    monkeypatch.setattr(ua.Anonymiseur, "Executer", Echouer)
    source = connection.settings_dict["NAME"]
    with pytest.raises(ValueError):
        ua.Exporter(str(tmp_path / "export.zip"))
    assert os.listdir(tmp_path) == []
    assert connection.settings_dict["NAME"] == source


@pytest.mark.django_db(transaction=True)
def test_import_chiffre_avec_la_cle_locale(tmp_path, monkeypatch, settings):
    _, _, rattachements = create_famille_complete()
    individu = rattachements[0].individu
    individu.ville_resid, individu.photo = "Vraieville", "individus/portrait.jpg"
    individu.save()
    ua.Exporter(str(tmp_path / "export.zip"))

    # Une base existante (la prod, par exemple) n'est jamais écrasée
    with pytest.raises(ua.AnonymisationImpossible, match="existe déjà"):
        ua.Importer(str(tmp_path / "export.zip"))

    settings.MEDIA_ROOT = str(tmp_path / "media")
    connection.close()
    with monkeypatch.context() as contexte:
        contexte.setitem(connection.settings_dict, "NAME", str(tmp_path / "locale.sqlite3"))
        ua.Importer(str(tmp_path / "export.zip"))
        importe = Individu.objects.get(pk=individu.pk)
        connection.close()
    assert importe.ville_resid in [ville for _, ville in ua.VILLES]
    assert os.path.exists(importe.photo.path)
    assert importe.ville_resid.encode() not in (tmp_path / "locale.sqlite3").read_bytes()


def test_modeles_vides_non_references():
    """Vider un modèle encore référencé par un modèle conservé laisserait des clés étrangères orphelines."""
    vides = [modele for modele in ua.Get_modeles() if ua.Is_vide(modele)]
    tables_m2m = {m2m.m2m_db_table() for modele in vides for m2m in modele._meta.local_many_to_many}
    for modele in ua.Get_modeles():
        if modele not in vides and modele._meta.db_table not in tables_m2m:
            for champ in modele._meta.local_fields:
                assert champ.related_model not in vides, champ


def test_regles_correspondent_aux_modeles():
    noms = {ua.Get_nom_modele(modele): {champ.name for champ in modele._meta.local_fields} for modele in ua.Get_modeles()}
    assert set(ua.MODELES_VIDES) | set(ua.TABLES_REDISTRIBUEES) <= set(noms)
    for modele, champs in ua.CONSERVER.items():
        assert champs == "*" or set(champs) <= noms[modele], modele


@pytest.mark.django_db
class TestPage:
    @pytest.fixture(autouse=True)
    def chemins(self, tmp_path, monkeypatch):
        monkeypatch.setattr(ua, "REP_EXPORT", str(tmp_path))
        monkeypatch.setattr(ua, "CHEMIN_ARCHIVE", str(tmp_path / "export.zip"))
        monkeypatch.setattr(ua, "CHEMIN_JOURNAL", str(tmp_path / "export.log"))
        self.lancements = []
        monkeypatch.setattr(ua.subprocess, "Popen", lambda *args, **kwargs: self.lancements.append(args))

    @pytest.mark.parametrize("url", ["export_anonymise", "export_anonymise_telecharger"])
    def test_reserve_aux_superutilisateurs(self, client, tmp_path, url):
        """Même avec la permission, un compte staff est refusé."""
        (tmp_path / "export.zip").write_bytes(b"zip")
        utilisateur = UtilisateurFactory(is_superuser=False, is_staff=True)
        type_contenu = ContentType.objects.get_for_model(utilisateur)
        utilisateur.user_permissions.add(Permission.objects.get_or_create(codename="export_anonymise", content_type=type_contenu)[0])
        client.force_login(utilisateur)
        assert client.get(reverse(url)).status_code in (302, 403)
        client.post(reverse("export_anonymise"))
        assert self.lancements == []

    def test_cycle_complet(self, client, tmp_path):
        client.force_login(UtilisateurFactory())
        url, url_dl = reverse("export_anonymise"), reverse("export_anonymise_telecharger")
        assert client.get(url).context["etat"] == "absent"
        assert client.get(url_dl).status_code == 404
        client.post(url)
        client.post(url)  # Ignoré : déjà en cours
        assert len(self.lancements) == 1
        assert client.get(url).context["etat"] == "en_cours"
        (tmp_path / "export.log").write_text("CommandError: raison")
        assert "raison" in client.get(url).content.decode()
        (tmp_path / "export.zip").write_bytes(b"zip")
        assert client.get(url).context["etat"] == "pret"
        assert b"".join(client.get(url_dl).streaming_content) == b"zip"
