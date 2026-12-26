"""Écrans du module « individus » : recherche avancée, détachés, doublons, listes de diffusion, effacement RGPD."""

import datetime
import json

import pytest
from core.models import Individu, ListeDiffusion, Note, Prestation, Rattachement
from django.urls import reverse
from tests.bureau.conftest import AJAX
from tests.unit.factories import FamilleFactory, IndividuFactory, RattachementFactory


def noms_resultats(response):
    return sorted(r.individu.nom for r in response.context["rattachements"])


@pytest.mark.django_db
class TestRechercheAvancee:
    URL = "individus_recherche_avancee"

    @pytest.fixture
    def individus(self):
        fam = FamilleFactory()
        for nom, prenom, naiss in [
            ("DUPONT", "Jean", datetime.date(1980, 5, 17)),
            ("DUPOND", "Jeanne", datetime.date(1990, 1, 1)),
            ("ZZZZZZ", "Qqqq", datetime.date(2000, 2, 2)),
        ]:
            RattachementFactory(famille=fam, individu=IndividuFactory(nom=nom, prenom=prenom, date_naiss=naiss), categorie=1)

    def rechercher(self, client, **champs):
        return client.post(reverse(self.URL), {"type_recherche": "TEXTE", **champs})

    def test_formulaire_affiche(self, directeur_client):
        assert directeur_client.get(reverse(self.URL)).status_code == 200

    def test_sans_critere_message_erreur(self, directeur_client, individus):
        r = self.rechercher(directeur_client)
        assert r.status_code == 200
        assert "au moins un critère" in "".join(str(m) for m in r.context["messages"])
        assert "rattachements" not in r.context

    def test_recherche_textuelle_classe_par_score(self, directeur_client, individus):
        r = self.rechercher(directeur_client, nom="DUPONT")
        resultats = [x.individu.nom for x in r.context["rattachements"]]
        assert resultats[0] == "DUPONT"  # correspondance exacte en tête
        assert "DUPOND" in resultats and "ZZZZZZ" not in resultats

    def test_recherche_phonetique(self, directeur_client, individus):
        r = directeur_client.post(reverse(self.URL), {"type_recherche": "PHONETIQUE", "nom": "Dupant"})
        # soundex(Dupant) == soundex(DUPONT) == soundex(DUPOND)
        assert noms_resultats(r) == ["DUPOND", "DUPONT"]

    def test_recherche_par_date_exacte(self, directeur_client, individus):
        r = self.rechercher(directeur_client, date_naiss="17/05/1980")
        assert noms_resultats(r) == ["DUPONT"]

    def test_resultats_limites_a_50(self, directeur_client):
        fam = FamilleFactory()
        for i in range(55):
            RattachementFactory(famille=fam, individu=IndividuFactory(nom="MARTIN", prenom=f"P{i}"), categorie=2)
        r = self.rechercher(directeur_client, nom="MARTIN")
        assert len(r.context["rattachements"]) == 50

    def test_anonyme_redirige(self, client):
        assert client.post(reverse(self.URL), {"nom": "X"}).status_code in (301, 302)


@pytest.mark.django_db
class TestIndividusDetaches:
    def test_liste_ne_contient_que_les_detaches(self, directeur_client, famille_bureau):
        libre = IndividuFactory(nom="LIBRE")
        r = directeur_client.get(reverse("individus_detaches_liste"))
        pks = [i.pk for i in r.context["object_list"]]
        assert pks == [libre.pk]

    def test_suppression(self, directeur_client, famille_bureau):
        libre = IndividuFactory(nom="LIBRE")
        _f, _t, enfant = famille_bureau
        r = directeur_client.post(reverse("individus_detaches_supprimer", args=[libre.pk]))
        assert r.status_code in (302, 303)
        assert not Individu.objects.filter(pk=libre.pk).exists()
        assert Individu.objects.filter(pk=enfant.pk).exists()


@pytest.mark.droits("individus_doublons_liste")
@pytest.mark.django_db
class TestDoublons:
    def test_detecte_les_doublons_nom_prenom(self, directeur_client):
        IndividuFactory(nom="TWIN", prenom="Paul")
        IndividuFactory(nom="TWIN", prenom="Paul")
        IndividuFactory(nom="UNIQUE", prenom="Paul")
        r = directeur_client.get(reverse("individus_doublons_liste"))
        assert r.status_code == 200
        lignes = r.context["datatable"].lignes
        assert [tuple(x) for x in lignes] == [("TWIN Paul", 2)]


@pytest.mark.django_db
class TestListesDiffusion:
    @pytest.fixture
    def liste(self):
        return ListeDiffusion.objects.create(nom="Newsletter")

    def test_ajouter_abonnes_sans_doublon(self, directeur_client, liste):
        a, b = IndividuFactory(), IndividuFactory()
        url = reverse("abonnes_listes_diffusion_ajouter", args=[liste.pk])
        for _ in range(2):  # deux fois : idempotent
            r = directeur_client.post(url, {"selections": json.dumps([a.pk, b.pk])})
            assert r.status_code == 302
            assert r["Location"] == reverse("abonnes_listes_diffusion_liste", args=[liste.pk])
        assert set(Individu.objects.filter(listes_diffusion=liste).values_list("pk", flat=True)) == {a.pk, b.pk}
        assert a.listes_diffusion.count() == 1

    def test_liste_des_abonnes_filtree(self, directeur_client, liste):
        abonne = IndividuFactory()
        IndividuFactory()  # non abonné
        abonne.listes_diffusion.add(liste)
        r = directeur_client.get(reverse("abonnes_listes_diffusion_liste", args=[liste.pk]))
        assert [i.pk for i in r.context["object_list"]] == [abonne.pk]

    def test_desabonner_un_individu_conserve_l_individu(self, directeur_client, liste):
        a, b = IndividuFactory(), IndividuFactory()
        a.listes_diffusion.add(liste)
        b.listes_diffusion.add(liste)
        r = directeur_client.post(reverse("abonnes_listes_diffusion_supprimer", args=[liste.pk, a.pk]))
        assert r.status_code == 302
        assert list(Individu.objects.filter(listes_diffusion=liste).values_list("pk", flat=True)) == [b.pk]
        assert Individu.objects.filter(pk=a.pk).exists()

    def test_desabonner_plusieurs(self, directeur_client, liste):
        a, b, c = IndividuFactory(), IndividuFactory(), IndividuFactory()
        for i in (a, b, c):
            i.listes_diffusion.add(liste)
        r = directeur_client.post(reverse("abonnes_listes_diffusion_supprimer_plusieurs", args=[liste.pk, f"{a.pk};{b.pk}"]))
        assert r.status_code == 302
        assert list(Individu.objects.filter(listes_diffusion=liste).values_list("pk", flat=True)) == [c.pk]


# Droit absent des groupes de directeurs
@pytest.mark.droits("effacer_familles")
@pytest.mark.django_db
class TestEffacerFamilles:
    URL = "ajax_effacer_familles"

    def effacer(self, client, coches):
        return client.post(reverse(self.URL), {"coches": json.dumps(coches)}, **AJAX)

    def test_aucune_famille_cochee(self, directeur_client):
        r = self.effacer(directeur_client, [])
        assert r.status_code == 401 and "au moins une famille" in r.json()["erreur"]

    def test_anonymise_famille_et_individus(self, directeur_client, famille_bureau):
        famille, titulaire, enfant = famille_bureau
        Note.objects.create(famille=famille, texte="secret", date_parution=datetime.date.today())
        r = self.effacer(directeur_client, [famille.pk])
        assert r.status_code == 200, r.content
        famille.refresh_from_db()
        enfant.refresh_from_db()
        assert famille.nom == "Famille effacée" and famille.internet_actif is False
        assert enfant.nom == "Individu effacé" and enfant.prenom is None and enfant.date_naiss is None
        assert not Note.objects.filter(famille=famille).exists()
        # les rattachements sont conservés (statistiques)
        assert Rattachement.objects.filter(famille=famille).count() == 2

    def test_refuse_si_prestation_recente(self, directeur_client, famille_bureau):
        famille, _t, enfant = famille_bureau
        Prestation.objects.create(famille=famille, individu=enfant, date=datetime.date.today(), categorie="consommation", label="x", montant=10, activite=None)
        r = self.effacer(directeur_client, [famille.pk])
        assert r.status_code == 401 and famille.nom in r.json()["erreur"]
        famille.refresh_from_db()
        assert famille.nom != "Famille effacée"

    def test_liste_page(self, directeur_client, famille_bureau):
        assert directeur_client.get(reverse("effacer_familles")).status_code == 200


def png_bytes(taille=(200, 200)):
    import io

    from PIL import Image

    buf = io.BytesIO()
    Image.new("RGB", taille, (200, 100, 50)).save(buf, "PNG")
    return buf.getvalue()


# Droit absent des groupes de directeurs
@pytest.mark.droits("importation_photos")
@pytest.mark.django_db
class TestImportationPhotos:
    @pytest.fixture(autouse=True)
    def media(self, settings, tmp_path):
        settings.MEDIA_ROOT = str(tmp_path)
        return tmp_path

    def envoyer(self, client, monkeypatch, visages):
        """Envoie une image ; le détecteur OpenCV est simulé pour renvoyer `visages` (rectangles x, y, w, h)."""
        import cv2
        from django.core.files.uploadedfile import SimpleUploadedFile

        class FauxDetecteur:
            def __init__(self, *a, **k):
                pass

            def detectMultiScale(self, *a, **k):
                return visages

        monkeypatch.setattr(cv2, "CascadeClassifier", FauxDetecteur)
        fichier = SimpleUploadedFile("groupe.png", png_bytes(), content_type="image/png")
        return client.post(reverse("ajax_importer_photos_individus"), {"files": fichier}, **AJAX)

    def test_page_affichee(self, directeur_client):
        assert directeur_client.get(reverse("importation_photos")).status_code == 200

    def test_analyse_decoupe_un_portrait_par_visage(self, directeur_client, monkeypatch, media):
        r = self.envoyer(directeur_client, monkeypatch, [(50, 50, 100, 100), (10, 10, 80, 80)])
        assert r.status_code == 200 and r.json()["action"] == "redirect"
        uuid_lot = r.json()["url"].rsplit("/", 1)[-1]
        portraits = list((media / "temp" / uuid_lot).glob("*.jpg"))
        assert len(portraits) == 2
        # La page du lot affiche les portraits découpés
        page = directeur_client.get(r.json()["url"])
        assert page.status_code == 200 and len(page.context["liste_portraits"]) == 2

    def test_analyse_sans_visage_ne_cree_aucun_portrait(self, directeur_client, monkeypatch, media):
        r = self.envoyer(directeur_client, monkeypatch, [])
        assert r.json()["action"] == "redirect"
        assert list(media.glob("temp/*/*.jpg")) == []

    def test_validation_affecte_la_photo_a_l_individu(self, directeur_client, monkeypatch, media):
        r = self.envoyer(directeur_client, monkeypatch, [(50, 50, 100, 100)])
        url = r.json()["url"]
        uuid_lot = url.rsplit("/", 1)[-1]
        portrait = next((media / "temp" / uuid_lot).glob("*.jpg"))
        individu = IndividuFactory()
        data = json.dumps([{"url": f"temp/{uuid_lot}/{portrait.name}", "idindividu": individu.pk}])
        r = directeur_client.post(url, {"data": data})
        assert r.status_code == 302 and r["Location"] == reverse("individus_toc")
        individu.refresh_from_db()
        assert individu.photo.name.replace("//", "/") == f"individus/{portrait.name}"
        assert (media / "individus" / portrait.name).exists() and not portrait.exists()

    def test_get_individus_recherche_select2(self, directeur_client):
        IndividuFactory(nom="LEBLANC", prenom="Zoé")
        IndividuFactory(nom="AUTRE", prenom="Max")
        r = directeur_client.get(reverse("ajax_importation_photos_get_individus"), {"term": "leblan"}, **AJAX)
        assert [x["text"] for x in r.json()["results"]] == [Individu.objects.get(nom="LEBLANC").Get_nom()]
