"""Tests du fil d'actualités commun (core/inc_articles.html).

Le gabarit remplace l'ancien `card-columns`, un masonry CSS qui remplissait les
colonnes de haut en bas : l'ordre de lecture à l'écran ne suivait donc pas
l'ordre chronologique des articles.
"""

import datetime
import re

import pytest
from core.models import Album, Article
from django.template.loader import render_to_string
from django.urls import reverse
from tests.unit.factories import SondageFactory, StructureFactory

GABARIT = "core/inc_articles.html"


def article(structure, titre, jours, **kw):
    kw.setdefault("texte", "Texte")
    kw.setdefault("public", "toutes")
    kw.setdefault("statut", "publie")
    return Article.objects.create(
        structure=structure,
        titre=titre,
        date_debut=datetime.datetime.now() - datetime.timedelta(days=jours),
        **kw,
    )


@pytest.fixture
def struct(db):
    return StructureFactory()


def rendu(articles):
    return render_to_string(GABARIT, {"articles": articles})


@pytest.mark.django_db
class TestChronologie:
    def test_ordre_affiche_suit_ordre_fourni(self, struct):
        articles = [
            article(struct, "Le plus recent", 1),
            article(struct, "Intermediaire", 40),
            article(struct, "Le plus ancien", 400),
        ]
        html = rendu(articles)
        positions = [html.index(a.titre) for a in articles]
        assert positions == sorted(positions)

    def test_plus_de_masonry_card_columns(self, struct):
        html = rendu([article(struct, "Titre", 1)])
        assert "card-columns" not in html

    def test_separateur_par_mois(self, struct):
        articles = [article(struct, "Recent", 0), article(struct, "Vieux", 400)]
        html = rendu(articles)
        mois = re.findall(r'actu-mois"><span>([^<]+)', html)
        assert len(mois) == 2 and mois[0] != mois[1]

    def test_articles_du_meme_mois_regroupes(self, struct):
        articles = [article(struct, "A", 0), article(struct, "B", 1)]
        html = rendu(articles)
        assert len(re.findall(r'actu-mois"><span>', html)) == 1

    def test_premier_article_a_la_une_sur_toute_la_largeur(self, struct):
        articles = [article(struct, "A la une", 0), article(struct, "Suivant", 1)]
        html = rendu(articles)
        colonnes = re.findall(r'class="(col-12 d-flex[^"]*|col-lg-6[^"]*)"', html)
        assert colonnes[0].endswith("actu-une")
        assert all(c.startswith("col-lg-6") for c in colonnes[1:])


@pytest.mark.django_db
class TestContenu:
    def test_badge_nouveau_seulement_sur_les_articles_recents(self, struct):
        html = rendu([article(struct, "Recent", 0), article(struct, "Vieux", 400)])
        assert html.count(">Nouveau<") == 1

    def test_texte_html_non_echappe(self, struct):
        html = rendu([article(struct, "Titre", 0, texte="<p>Bonjour <b>tous</b></p>")])
        assert "<b>tous</b>" in html

    def test_lien_vers_album_et_sondage(self, struct):
        a = article(struct, "Titre", 0, album=Album.objects.create(titre="Sortie"), sondage=SondageFactory())
        html = rendu([a])
        assert reverse("portail_album", kwargs={"code": a.album.code}) in html
        assert reverse("portail_sondage", kwargs={"code": a.sondage.code}) in html

    def test_pas_de_bloc_liens_sans_piece_jointe(self, struct):
        html = rendu([article(struct, "Titre", 0)])
        assert 'class="actu-liens"' not in html

    def test_couleur_de_fond_conservee(self, struct):
        html = rendu([article(struct, "Titre", 0, couleur_fond="success")])
        assert "bg-success" in html

    def test_pas_d_ancre_imbriquee(self, struct):
        """Un lien dans un lien est du HTML invalide : l'ancien gabarit du portail
        enveloppait toute la carte dans le lien de l'album tout en y plaçant les
        liens du document et du sondage."""
        a = article(struct, "Titre", 0, album=Album.objects.create(titre="Sortie"), sondage=SondageFactory())
        html = rendu([a])
        profondeur = 0
        for balise in re.findall(r"</?a[\s>]", html):
            profondeur += -1 if balise.startswith("</") else 1
            assert profondeur <= 1


@pytest.mark.django_db
class TestIntegrationPages:
    def test_accueil_portail_utilise_le_gabarit(self, logged_client, famille_user, struct):
        article(struct, "Mon actualite", 0)
        response = logged_client.get(reverse("portail_accueil"))
        assert response.status_code == 200
        assert GABARIT in [t.name for t in response.templates]
        assert "card-columns" not in response.content.decode()
