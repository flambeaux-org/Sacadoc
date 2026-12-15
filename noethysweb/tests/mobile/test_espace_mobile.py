# -*- coding: utf-8 -*-
"""Espace mobile : mêmes possibilités que le bureau, autre mise en page.

Le point sensible est la parité des champs : les formulaires mobiles héritent de ceux
du bureau, et un garde-fou doit faire réapparaître tout champ ajouté plus tard.
"""

import datetime
import decimal

from django.core.files.uploadedfile import SimpleUploadedFile
from django.test import TestCase
from django.urls import reverse

from core.models import Album, Article, ComptaOperation, Photo
from tests.comptabilite.test_verification_compta import ComptaFictiveMixin

D = decimal.Decimal


PERMISSIONS_MOBILE = ["mobile_accueil", "mobile_justificatifs", "mobile_operation_ajouter",
                      "mobile_article_ajouter", "mobile_album_ajouter", "mobile_individus", "mobile_presence"]


def photo_factice(nom="ticket.jpg"):
    # En-tête JPEG minimal : suffit aux contrôles d'extension et de taille
    return SimpleUploadedFile(nom, b"\xff\xd8\xff\xe0" + b"0" * 64, content_type="image/jpeg")


def accorder_permissions_mobile(utilisateur):
    """ Les tests tournent avec --nomigrations : aucune Permission n'existe en base """
    from django.contrib.auth.models import Permission
    from django.contrib.contenttypes.models import ContentType
    from core.models import Utilisateur

    content_type = ContentType.objects.get_for_model(Utilisateur)
    for codename in PERMISSIONS_MOBILE:
        permission, _ = Permission.objects.get_or_create(
            codename=codename, content_type=content_type, defaults={"name": codename})
        utilisateur.user_permissions.add(permission)


class TestPariteDesChamps(ComptaFictiveMixin, TestCase):
    """ Aucun réglage du bureau ne doit disparaître sur le téléphone """

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()

    class RequeteFactice:
        def __init__(self, utilisateur):
            self.user = utilisateur

    def test_l_article_mobile_garde_tous_les_champs_du_bureau(self):
        from parametrage.forms.articles import Formulaire as Bureau
        from mobile.forms.article import Formulaire as Mobile
        requete = self.RequeteFactice(self.comptable)

        self.assertEqual(set(Mobile(request=requete).fields), set(Bureau(request=requete).fields))

    def test_l_album_mobile_garde_tous_les_champs_du_bureau(self):
        from parametrage.forms.albums import Formulaire_album as Bureau
        from mobile.forms.album import Formulaire as Mobile
        requete = self.RequeteFactice(self.comptable)

        manquants = set(Bureau(request=requete).fields) - set(Mobile(request=requete).fields)
        self.assertEqual(manquants, set())

    def test_tout_ce_que_le_bureau_affiche_est_affiche_sur_le_mobile(self):
        from parametrage.forms.articles import Formulaire as Bureau
        from mobile.forms.article import Formulaire as Mobile
        from mobile.forms.base import Champs_du_layout
        requete = self.RequeteFactice(self.comptable)

        bureau = Champs_du_layout(Bureau(request=requete).helper.layout)
        mobile = Champs_du_layout(Mobile(request=requete).helper.layout)

        self.assertEqual(bureau - mobile, set())

    def test_les_champs_masques_par_le_bureau_le_restent(self):
        """
        present_debut et present_fin sont pilotés par le champ « période » : les faire
        réapparaître au téléphone serait une régression, pas un garde-fou.
        """
        from mobile.forms.article import Formulaire
        from mobile.forms.base import Champs_du_layout
        formulaire = Formulaire(request=self.RequeteFactice(self.comptable))

        places = Champs_du_layout(formulaire.helper.layout)

        self.assertNotIn("present_debut", places)
        self.assertNotIn("present_fin", places)

    def test_un_champ_ajoute_au_bureau_reapparait_sur_le_mobile(self):
        """ Garde-fou : le bloc « Autres paramètres » rattrape les oublis """
        from crispy_forms.layout import Layout
        from crispy_forms.bootstrap import Field
        from mobile.forms.base import Champs_oublies

        class FormulaireFactice:
            fields = {"titre": None, "nouveau_reglage": None, "interne": None}

        layout_mobile = Layout(Field("titre"))
        layout_bureau = Layout(Field("titre"), Field("nouveau_reglage"))

        oublies = Champs_oublies(FormulaireFactice(), layout_mobile, layout_bureau)

        # Le champ affiché par le bureau est rattrapé, le champ masqué reste masqué
        self.assertEqual([champ.fields[0] for champ in oublies], ["nouveau_reglage"])


class TestEcransMobiles(ComptaFictiveMixin, TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()

    def setUp(self):
        accorder_permissions_mobile(self.comptable)
        self.client.force_login(self.comptable)

    def test_tous_les_ecrans_s_affichent(self):
        for nom, kwargs in [("mobile_accueil", {}), ("mobile_justificatifs", {}),
                            ("mobile_operation_ajouter", {"type": "debit"}),
                            ("mobile_operation_ajouter", {"type": "credit"}),
                            ("mobile_article_ajouter", {}), ("mobile_album_ajouter", {}),
                            ("mobile_individus", {})]:
            reponse = self.client.get(reverse(nom, kwargs=kwargs))
            self.assertEqual(reponse.status_code, 200, nom)

    def test_l_onglet_du_menu_mene_dans_l_espace_mobile(self):
        reponse = self.client.get(reverse("mobile_toc"))

        self.assertRedirects(reponse, reverse("mobile_accueil"))

    def test_les_ecrans_utilisent_le_gabarit_mobile(self):
        """ Pas la barre latérale du bureau : un habillage dédié au téléphone """
        reponse = self.client.get(reverse("mobile_accueil"))

        self.assertTemplateUsed(reponse, "mobile/base.html")
        self.assertContains(reponse, "width=device-width")
        self.assertNotContains(reponse, "main-sidebar")

    def test_un_visiteur_non_connecte_est_renvoye_vers_la_connexion(self):
        self.client.logout()

        reponse = self.client.get(reverse("mobile_accueil"))

        self.assertEqual(reponse.status_code, 302)
        self.assertNotIn("mobile", reponse["Location"].split("?")[0])


class TestEcranCompta(ComptaFictiveMixin, TestCase):
    """ Régressions signalées à l'usage sur l'écran de saisie d'une opération """

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()

    def setUp(self):
        accorder_permissions_mobile(self.comptable)
        self.client.force_login(self.comptable)

    def page(self, type_operation="debit"):
        reponse = self.client.get(reverse("mobile_operation_ajouter", kwargs={"type": type_operation}))
        self.assertEqual(reponse.status_code, 200)
        return reponse.content.decode("utf-8")

    def corps(self, type_operation="debit"):
        """ Seul le <body> : la feuille de style du <head> cite les classes sans les utiliser """
        html = self.page(type_operation)
        return html[html.index("<body"):]

    def test_le_type_d_operation_n_est_pas_redemande(self):
        """ Il vient du bouton du menu : il doit rester caché, pas réapparaître en liste """
        import re
        html = re.sub(r"\s+", " ", self.corps())

        self.assertIn('<input type="hidden" name="type" value="debit"', html)
        self.assertNotIn('<select name="type"', html)

    def test_le_compte_n_est_pas_redemande_dans_le_formulaire(self):
        html = self.page()

        self.assertNotIn('<select name="compte"', html)

    def test_plusieurs_categories_peuvent_etre_ajoutees(self):
        """ Le plugin d'ajout de ligne du bureau doit être actif """
        html = self.page()

        self.assertIn("jquery.formset.js", html)
        self.assertIn("Ajouter une ligne", html)
        self.assertIn("formset_row-comptaventilation_set", html)

    def test_jquery_est_charge_avant_le_widget_de_ventilation(self):
        """
        Le widget exécute son script en ligne au milieu de la page : jQuery chargé en bas
        le laissait planter, d'où la case à cocher DELETE restée visible et l'absence du
        bouton d'ajout.
        """
        html = self.page()

        self.assertLess(html.index("jquery.min.js"), html.index("jquery.formset.js"))
        self.assertLess(html.index("jquery.min.js"), html.index("formset_row-comptaventilation_set"))

    def test_aucun_champ_n_est_relegue_dans_un_repli(self):
        """ « Tout est important » : pas de bloc Divers sur l'écran de compta """
        corps = self.corps()

        self.assertNotIn('class="m-repli"', corps)
        self.assertNotIn(">Divers<", corps)
        self.assertIn("Ventilation", corps)

    def test_le_compte_est_le_premier_bloc_de_l_ecran(self):
        """ Il détermine le numéro de pièce et le périmètre : il se choisit avant tout """
        corps = self.corps()
        position_compte = corps.index(">Compte<")

        for suivant in (">L'essentiel<", ">Ventilation<", ">Complément<"):
            self.assertLess(position_compte, corps.index(suivant), suivant)

    def test_les_champs_du_bureau_sont_tous_presents(self):
        html = self.page()

        for champ in ("document", "montant", "libelle", "date", "mode", "num_piece", "observation"):
            self.assertIn('name="%s"' % champ, html, champ)

    def test_la_recette_propose_les_deductions_comme_sur_le_bureau(self):
        html = self.page("credit")

        self.assertIn('name="deductions"', html)
        self.assertNotIn('name="num_piece"', html)


class TestStyleMobile(ComptaFictiveMixin, TestCase):
    """ L'espace mobile reprend l'habillage du site """

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()

    def setUp(self):
        accorder_permissions_mobile(self.comptable)
        self.client.force_login(self.comptable)

    def test_les_feuilles_de_style_du_site_sont_reprises(self):
        html = self.client.get(reverse("mobile_accueil")).content.decode("utf-8")

        self.assertIn("adminlte.min.css", html)
        self.assertIn("font-awesome.min.css", html)

    def test_le_bandeau_reprend_le_brun_du_site(self):
        """ #3E2F28 est la couleur de l'en-tête du bureau ; l'orange reste aux badges """
        import re
        html = self.client.get(reverse("mobile_accueil")).content.decode("utf-8")
        regles = {m.group(1): m.group(2) for m in
                  re.finditer(r"\.(m-entete|m-badge)\s*\{([^}]*)\}", html)}

        self.assertIn("--brun: #3E2F28", html)
        self.assertIn("var(--brun)", regles["m-entete"])
        self.assertNotIn("var(--orange)", regles["m-entete"])
        # Seul le badge garde l'orange, cerclé de brun comme .navbar-badge
        self.assertIn("var(--orange)", regles["m-badge"])

    def test_aucun_commentaire_de_gabarit_ne_s_affiche(self):
        """ {# ... #} sur deux lignes n'est pas reconnu par Django et sort tel quel """
        for nom, kwargs in [("mobile_accueil", {}), ("mobile_justificatifs", {}),
                            ("mobile_operation_ajouter", {"type": "debit"}),
                            ("mobile_article_ajouter", {}), ("mobile_album_ajouter", {}),
                            ("mobile_individus", {})]:
            html = self.client.get(reverse(nom, kwargs=kwargs)).content.decode("utf-8")
            self.assertNotIn("{#", html, nom)
            self.assertNotIn("#}", html, nom)

    def test_les_pages_restent_pensees_pour_le_telephone(self):
        html = self.client.get(reverse("mobile_article_ajouter")).content.decode("utf-8")

        self.assertIn("width=device-width", html)
        self.assertIn("m-actions", html)
        self.assertNotIn("main-sidebar", html)


class TestJustificatifsExpress(ComptaFictiveMixin, TestCase):
    """ Le flux éclair : une photo attachée à une dépense, sans formulaire """

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()

    def setUp(self):
        accorder_permissions_mobile(self.comptable)
        self.client.force_login(self.comptable)

    def depense_sans_piece(self, libelle="Courses"):
        return ComptaOperation.objects.create(
            compte=self.compte, type="debit", date=datetime.date(2026, 5, 1),
            montant=D("12.50"), libelle=libelle, mode=self.mode)

    def envoyer(self, operation, fichier=None):
        return self.client.post(reverse("mobile_justificatif_envoyer"), {
            "idoperation": operation.pk, "document": fichier or photo_factice(),
        }, HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    def test_la_photo_est_attachee_a_la_depense(self):
        operation = self.depense_sans_piece()

        reponse = self.envoyer(operation)

        self.assertEqual(reponse.status_code, 200)
        operation.refresh_from_db()
        self.assertTrue(operation.document)

    def test_la_depense_disparait_de_la_liste_une_fois_photographiee(self):
        operation = self.depense_sans_piece("Boulangerie")
        self.assertContains(self.client.get(reverse("mobile_justificatifs")), "Boulangerie")

        self.envoyer(operation)

        self.assertNotContains(self.client.get(reverse("mobile_justificatifs")), "Boulangerie")

    def test_une_depense_deja_justifiee_n_est_pas_ecrasee(self):
        operation = self.depense_sans_piece()
        self.envoyer(operation)
        operation.refresh_from_db()
        premier = operation.document.name

        reponse = self.envoyer(operation, photo_factice("autre.jpg"))

        self.assertEqual(reponse.status_code, 409)
        operation.refresh_from_db()
        self.assertEqual(operation.document.name, premier)

    def test_un_format_refuse_est_rejete(self):
        operation = self.depense_sans_piece()

        reponse = self.envoyer(operation, SimpleUploadedFile("virus.exe", b"MZ", content_type="application/exe"))

        self.assertEqual(reponse.status_code, 400)
        operation.refresh_from_db()
        self.assertFalse(operation.document)

    def test_une_operation_d_un_compte_inaccessible_est_refusee(self):
        from core.models import CompteBancaire, Structure
        autre = Structure.objects.create(nom="Autre groupe", actif=True)
        compte_etranger = CompteBancaire.objects.create(nom="Compte voisin", structure=autre)
        operation = ComptaOperation.objects.create(
            compte=compte_etranger, type="debit", date=datetime.date(2026, 5, 1),
            montant=D("9.00"), libelle="Hors périmètre", mode=self.mode)

        reponse = self.envoyer(operation)

        self.assertEqual(reponse.status_code, 404)

    def test_les_recettes_et_virements_ne_sont_pas_reclames(self):
        """ Seules les dépenses ont besoin d'un justificatif """
        ComptaOperation.objects.create(compte=self.compte, type="credit", date=datetime.date(2026, 5, 1),
                                       montant=D("50.00"), libelle="Une recette", mode=self.mode)

        page = self.client.get(reverse("mobile_justificatifs"))

        self.assertNotContains(page, "Une recette")

    def test_le_compteur_de_l_accueil_suit_le_reste_a_faire(self):
        operation = self.depense_sans_piece()
        avant = self.client.get(reverse("mobile_accueil")).context["nbre_sans_justificatif"]

        self.envoyer(operation)

        apres = self.client.get(reverse("mobile_accueil")).context["nbre_sans_justificatif"]
        self.assertEqual(apres, avant - 1)


class TestPublicationMobile(ComptaFictiveMixin, TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()

    def setUp(self):
        accorder_permissions_mobile(self.comptable)
        self.client.force_login(self.comptable)

    def test_un_album_enregistre_toutes_ses_photos(self):
        reponse = self.client.post(reverse("mobile_album_ajouter"), {
            "titre": "Journée du mardi", "description": "", "auteur": self.comptable.pk,
            "photos": [photo_factice("a.jpg"), photo_factice("b.jpg")],
        })

        self.assertEqual(reponse.status_code, 302)
        album = Album.objects.get(titre="Journée du mardi")
        self.assertEqual(Photo.objects.filter(album=album).count(), 2)

    def test_l_album_ne_publie_aucun_article(self):
        """ La diffusion aux familles se décide dans l'article, avec son propre public """
        self.client.post(reverse("mobile_album_ajouter"), {
            "titre": "Album discret", "description": "", "auteur": self.comptable.pk,
            "photos": [photo_factice()],
        })

        album = Album.objects.get(titre="Album discret")
        self.assertFalse(Article.objects.filter(album=album).exists())

    def test_l_ecran_album_ne_propose_pas_de_prevenir_les_familles(self):
        html = self.client.get(reverse("mobile_album_ajouter")).content.decode("utf-8")

        self.assertNotIn("creer_article", html)
        self.assertNotIn("Prévenir les familles", html)

    def test_une_depense_saisie_au_telephone_est_ventilee(self):
        reponse = self.client.post(reverse("mobile_operation_ajouter", kwargs={"type": "debit"}), {
            "compte": self.compte.pk, "type": "debit", "date": "01/05/2026",
            "libelle": "Pain", "montant": "8.40", "mode": self.mode.pk,
            "document": photo_factice(),
            "comptaventilation_set-TOTAL_FORMS": "1", "comptaventilation_set-INITIAL_FORMS": "0",
            "comptaventilation_set-MIN_NUM_FORMS": "0", "comptaventilation_set-MAX_NUM_FORMS": "1000",
            "comptaventilation_set-0-categorie": self.cat_dep.pk,
            "comptaventilation_set-0-montant": "8.40",
        })

        self.assertEqual(reponse.status_code, 302, getattr(reponse, "context", None) and reponse.context["form"].errors)
        operation = ComptaOperation.objects.get(libelle="Pain")
        self.assertEqual(operation.montant, D("8.40"))
        self.assertTrue(operation.document)
        self.assertEqual(operation.comptaventilation_set.count(), 1)


class TerrainMixin(ComptaFictiveMixin):
    """ Une activité avec un inscrit, pour les écrans de terrain """

    @classmethod
    def creer_terrain(cls):
        from core.models import Activite, Famille, Groupe, Individu, Inscription, Rattachement
        cls.activite = Activite.objects.create(nom="Camp 2026", structure=cls.structure,
                                               date_debut=datetime.date(2026, 7, 1),
                                               date_fin=datetime.date(2026, 7, 5))
        cls.groupe = Groupe.objects.create(activite=cls.activite, nom="Les Loups", ordre=1)
        cls.famille_terrain = Famille.objects.create(nom="MARTIN")
        cls.enfant = Individu.objects.create(nom="MARTIN", prenom="Lea",
                                             date_naiss=datetime.date(2015, 4, 2))
        Rattachement.objects.create(individu=cls.enfant, famille=cls.famille_terrain, categorie=2)
        cls.inscription = Inscription.objects.create(
            famille=cls.famille_terrain, individu=cls.enfant, activite=cls.activite,
            groupe=cls.groupe, date_debut=datetime.date(2026, 1, 1))


class TestFichesDesInscrits(TerrainMixin, TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()
        cls.creer_terrain()

    def setUp(self):
        accorder_permissions_mobile(self.comptable)
        self.client.force_login(self.comptable)

    def test_la_liste_montre_les_inscrits_de_l_activite(self):
        reponse = self.client.get(reverse("mobile_individus"))

        self.assertEqual(reponse.status_code, 200)
        self.assertContains(reponse, "MARTIN")
        self.assertContains(reponse, "Les Loups")

    def test_la_recherche_filtre_la_liste(self):
        self.assertContains(self.client.get(reverse("mobile_individus"), {"recherche": "mar"}), "MARTIN")
        self.assertNotContains(self.client.get(reverse("mobile_individus"), {"recherche": "zzz"}), "Les Loups")

    def test_la_fiche_s_affiche_en_html_et_non_en_pdf(self):
        """ Une page légère, pas un PDF : c'est consulté en 4G sur le terrain """
        reponse = self.client.get(reverse("mobile_individu_fiche", kwargs={"idindividu": self.enfant.pk}))

        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse["Content-Type"].split(";")[0], "text/html")
        self.assertContains(reponse, "Lea")
        self.assertLess(len(reponse.content), 60000)

    def test_la_fiche_montre_les_informations_medicales(self):
        from core.models import CategorieInformation, Information
        categorie = CategorieInformation.objects.create(nom="PAI")
        Information.objects.create(individu=self.enfant, categorie=categorie, intitule="Asthme",
                                   description="Ventoline si besoin", traitement_medical=True)

        reponse = self.client.get(reverse("mobile_individu_fiche", kwargs={"idindividu": self.enfant.pk}))

        self.assertContains(reponse, "Asthme")
        self.assertContains(reponse, "Ventoline")
        self.assertContains(reponse, "Traitement médical")

    def test_un_individu_hors_perimetre_est_refuse(self):
        from core.models import Individu
        etranger = Individu.objects.create(nom="VOISIN", prenom="Paul")

        reponse = self.client.get(reverse("mobile_individu_fiche", kwargs={"idindividu": etranger.pk}))

        self.assertEqual(reponse.status_code, 302)
        self.assertIn(reverse("mobile_individus"), reponse["Location"])


class TestRegistrePresence(TerrainMixin, TestCase):

    @classmethod
    def setUpTestData(cls):
        from core.models import Registre
        cls.creer_compta()
        cls.creer_utilisateurs()
        cls.creer_terrain()
        cls.registre = Registre.objects.create(
            nom="Camp juillet", activite=cls.activite, structure=cls.structure, type_date="ACT")

    def setUp(self):
        accorder_permissions_mobile(self.comptable)
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType
        from core.models import Utilisateur
        ct = ContentType.objects.get_for_model(Utilisateur)
        permission, _ = Permission.objects.get_or_create(
            codename="registre_presence", content_type=ct, defaults={"name": "registre_presence"})
        self.comptable.user_permissions.add(permission)
        self.client.force_login(self.comptable)

    def test_l_ecran_liste_les_dates_et_les_inscrits(self):
        reponse = self.client.get(reverse("mobile_presence"))

        self.assertEqual(reponse.status_code, 200)
        self.assertContains(reponse, "MARTIN")
        self.assertIn("01/07/2026", reponse.context["dates"])

    def test_aucun_ecran_de_creation_de_registre(self):
        """ On complète un registre existant, on n'en crée pas depuis le téléphone """
        corps = self.client.get(reverse("mobile_presence")).content.decode("utf-8")

        self.assertNotIn("config_registre", corps)
        self.assertNotIn("Nouveau registre", corps)

    def test_le_pointage_est_enregistre(self):
        from core.models import Pointage
        reponse = self.client.post(reverse("registre_presence_sauvegarder"), {
            "id_registre": self.registre.pk, "date": "01/07/2026",
            "id_individu": self.enfant.pk, "etat": "true"},
            HTTP_X_REQUESTED_WITH="XMLHttpRequest")

        self.assertEqual(reponse.status_code, 200)
        self.assertTrue(Pointage.objects.filter(registre=self.registre, individu=self.enfant).exists())

    def test_la_page_montre_les_presences_deja_pointees(self):
        from core.models import Pointage
        Pointage.objects.create(registre=self.registre, individu=self.enfant,
                                date_presence=datetime.date(2026, 7, 1))

        reponse = self.client.get(reverse("mobile_presence"), {"date": "01/07/2026"})

        self.assertEqual(reponse.context["nbre_presents"], 1)
        self.assertContains(reponse, "m-present")

    def test_une_seance_qui_n_est_pas_une_date_est_ignoree(self):
        """ Avant la validation du format, date_seance pouvait contenir du texte libre.

        L'écran du bureau affiche ces libellés en colonne sans broncher ; le mobile les
        passait à strptime, d'où une ValueError et une erreur 500 sur /mobile/presence.
        """
        self.registre.type_date = "LST"
        self.registre.date_seance = "06, 07/07/2026"
        self.registre.save()

        reponse = self.client.get(reverse("mobile_presence"))

        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.context["dates"], ["07/07/2026"])
        self.assertEqual(reponse.context["date"], "07/07/2026")
        self.assertIn("06", [str(m) for m in reponse.context["messages"]][0])

    def test_un_registre_dont_aucune_seance_n_est_une_date(self):
        self.registre.type_date = "LST"
        self.registre.date_seance = "06, 07"
        self.registre.save()

        reponse = self.client.get(reverse("mobile_presence"))

        self.assertEqual(reponse.status_code, 200)
        self.assertEqual(reponse.context["dates"], [])
        self.assertIsNone(reponse.context["date"])

    def test_sans_registre_l_ecran_renvoie_a_l_accueil(self):
        from core.models import Registre
        Registre.objects.all().delete()

        reponse = self.client.get(reverse("mobile_presence"))

        self.assertEqual(reponse.status_code, 302)
        self.assertIn(reverse("mobile_accueil"), reponse["Location"])


class TestRetourDepuisUneFiche(TerrainMixin, TestCase):
    """ Revenir d'une fiche doit ramener à la liste telle qu'on l'a quittée """

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()
        cls.creer_terrain()

    def setUp(self):
        accorder_permissions_mobile(self.comptable)
        self.client.force_login(self.comptable)

    def test_le_lien_vers_la_fiche_emporte_l_activite_et_la_recherche(self):
        reponse = self.client.get(reverse("mobile_individus", kwargs={"idactivite": self.activite.pk}),
                                  {"recherche": "mar"})

        url_fiche = reponse.context["inscrits"][0]["url_fiche"]

        self.assertIn("activite=%s" % self.activite.pk, url_fiche)
        self.assertIn("recherche=mar", url_fiche)

    def test_le_retour_ramene_sur_l_activite_consultee(self):
        reponse = self.client.get(reverse("mobile_individu_fiche", kwargs={"idindividu": self.enfant.pk}),
                                  {"activite": self.activite.pk, "recherche": "mar"})

        attendu = reverse("mobile_individus", kwargs={"idactivite": self.activite.pk})
        self.assertTrue(reponse.context["url_retour"].startswith(attendu), reponse.context["url_retour"])
        self.assertIn("recherche=mar", reponse.context["url_retour"])

    def test_sans_contexte_le_retour_reste_la_liste_par_defaut(self):
        reponse = self.client.get(reverse("mobile_individu_fiche", kwargs={"idindividu": self.enfant.pk}))

        self.assertEqual(reponse.context["url_retour"], reverse("mobile_individus"))

    def test_une_fiche_refusee_renvoie_aussi_sur_la_bonne_activite(self):
        from core.models import Individu
        etranger = Individu.objects.create(nom="VOISIN", prenom="Paul")

        reponse = self.client.get(reverse("mobile_individu_fiche", kwargs={"idindividu": etranger.pk}),
                                  {"activite": self.activite.pk})

        self.assertEqual(reponse.status_code, 302)
        self.assertEqual(reponse["Location"],
                         reverse("mobile_individus", kwargs={"idactivite": self.activite.pk}))


class TestDocumentsDeLIndividu(TerrainMixin, TestCase):
    """ Recueil PDF des pièces fournies et des documents médicaux """

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()
        cls.creer_terrain()

    def setUp(self):
        accorder_permissions_mobile(self.comptable)
        self.client.force_login(self.comptable)

    def pdf_factice(self, nom="scan.pdf"):
        # PDF minimal valide, suffisant pour être lu par pypdf
        from reportlab.pdfgen import canvas
        import io as _io
        tampon = _io.BytesIO()
        page = canvas.Canvas(tampon)
        page.drawString(100, 700, "Document")
        page.save()
        return SimpleUploadedFile(nom, tampon.getvalue(), content_type="application/pdf")

    def url(self):
        return reverse("mobile_individu_documents", kwargs={"idindividu": self.enfant.pk})

    def test_sans_piece_jointe_le_pdf_contient_quand_meme_la_fiche(self):
        """ Même contenu que le bureau : la fiche de renseignements est toujours en tête """
        reponse = self.client.get(self.url(), {"activite": self.activite.pk})

        self.assertEqual(reponse.status_code, 302)
        self.assertIn(".pdf", reponse["Location"])

    def test_le_compteur_ne_porte_que_sur_les_pieces_jointes(self):
        from core.models import CategorieInformation, Information, Piece, TypePiece
        avant = self.client.get(reverse("mobile_individus")).context["inscrits"][0]["nbre_documents"]
        type_piece = TypePiece.objects.create(nom="Attestation", public="individu")
        Piece.objects.create(individu=self.enfant, famille=self.famille_terrain,
                             type_piece=type_piece, document=self.pdf_factice())

        apres = self.client.get(reverse("mobile_individus")).context["inscrits"][0]["nbre_documents"]

        self.assertEqual((avant, apres), (0, 1))

    def test_les_pieces_et_les_documents_medicaux_sont_assembles(self):
        from core.models import CategorieInformation, Information, Piece, TypePiece
        type_piece = TypePiece.objects.create(nom="Attestation", public="individu")
        Piece.objects.create(individu=self.enfant, famille=self.famille_terrain,
                             type_piece=type_piece, document=self.pdf_factice("attestation.pdf"))
        categorie = CategorieInformation.objects.create(nom="PAI")
        Information.objects.create(individu=self.enfant, categorie=categorie, intitule="Asthme",
                                   document=self.pdf_factice("ordonnance.pdf"))

        reponse = self.client.get(self.url())

        self.assertEqual(reponse.status_code, 302)
        self.assertIn(".pdf", reponse["Location"])

    def test_un_individu_hors_perimetre_est_refuse(self):
        from core.models import Individu
        etranger = Individu.objects.create(nom="VOISIN", prenom="Paul")

        reponse = self.client.get(reverse("mobile_individu_documents",
                                          kwargs={"idindividu": etranger.pk}))

        self.assertEqual(reponse.status_code, 302)
        self.assertIn(reverse("mobile_individus"), reponse["Location"])

    def test_la_liste_propose_toujours_le_bouton_pdf(self):
        """ Le recueil contient au minimum la fiche : il y a toujours quelque chose à ouvrir """
        html = self.client.get(reverse("mobile_individus")).content.decode("utf-8")

        self.assertIn(reverse("mobile_individu_documents", kwargs={"idindividu": self.enfant.pk}), html)

    def test_le_pdf_contient_la_fiche_puis_les_pieces(self):
        from core.models import CategorieInformation, Information, Piece, TypePiece
        from django.core.files.storage import default_storage
        from pypdf import PdfReader
        type_piece = TypePiece.objects.create(nom="Attestation", public="individu")
        Piece.objects.create(individu=self.enfant, famille=self.famille_terrain,
                             type_piece=type_piece, document=self.pdf_factice("attestation.pdf"))
        categorie = CategorieInformation.objects.create(nom="PAI")
        Information.objects.create(individu=self.enfant, categorie=categorie, intitule="Asthme",
                                   document=self.pdf_factice("ordonnance.pdf"))
        sans_piece = self.client.get(self.url())

        # Un recueil avec deux pièces compte forcément plus de pages que la fiche seule
        chemin = sans_piece["Location"].replace(default_storage.base_url, "")
        with default_storage.open(chemin, "rb") as fichier:
            pages = len(PdfReader(fichier).pages)
        self.assertGreaterEqual(pages, 3)


class TestPermissionDeLEcranIndividus(TerrainMixin, TestCase):

    @classmethod
    def setUpTestData(cls):
        cls.creer_compta()
        cls.creer_utilisateurs()
        cls.creer_terrain()

    def test_sans_la_permission_mobile_l_ecran_est_refuse(self):
        """ C'est l'origine du 403 : la permission mobile_individus n'est pas accordée """
        self.client.force_login(self.comptable)

        reponse = self.client.get(reverse("mobile_individus"))

        self.assertEqual(reponse.status_code, 403)


class TestPermissionsAlignees(TestCase):
    """
    Comme au bureau : une permission par écran, dont le code est celui de l'entrée de menu
    et le menu_code de la vue. Sans ça, l'écran des droits accorde une permission que la
    vue ne regarde pas.
    """

    def test_chaque_vue_mobile_controle_une_permission_declaree(self):
        from core.models import Utilisateur
        from mobile.views import accueil, album, article, individus, justificatifs, operation, presence
        declarees = {code for code, _label in Utilisateur._meta.permissions}
        vues = [accueil.View, album.Ajouter, article.Ajouter, individus.Liste, individus.Fiche,
                individus.Documents, justificatifs.View, operation.Ajouter, presence.Liste]

        for vue in vues:
            self.assertIn(vue.menu_code, declarees, vue.__module__)

    def test_la_migration_accorde_les_permissions_declarees(self):
        import importlib
        from core.models import Utilisateur
        declarees = {code for code, _label in Utilisateur._meta.permissions}
        for nom in ("0270_affecter_permissions_mobile", "0272_affecter_permissions_mobile_terrain"):
            migration = importlib.import_module("core.migrations.%s" % nom)
            for ligne in migration.PERMISSIONS:
                self.assertIn(ligne[0], declarees, nom)


class TestAccesMobile(TerrainMixin, TestCase):

    @classmethod
    def setUpTestData(cls):
        from core.models import Registre
        cls.creer_compta()
        cls.creer_utilisateurs()
        cls.creer_terrain()
        cls.registre = Registre.objects.create(
            nom="Camp juillet", activite=cls.activite, structure=cls.structure, type_date="ACT")

    def accorder(self, *codes):
        from django.contrib.auth.models import Permission
        from django.contrib.contenttypes.models import ContentType
        from core.models import Utilisateur
        ct = ContentType.objects.get_for_model(Utilisateur)
        for codename in codes:
            permission, _ = Permission.objects.get_or_create(
                codename=codename, content_type=ct, defaults={"name": codename})
            self.intrus.user_permissions.add(permission)

    def test_un_visiteur_non_connecte_sur_la_saisie_est_renvoye_vers_la_connexion(self):
        """ Le compte était cherché avant le contrôle de connexion : erreur 500 """
        reponse = self.client.get(reverse("mobile_operation_ajouter", kwargs={"type": "debit"}))

        self.assertEqual(reponse.status_code, 302)

    def test_un_type_d_operation_inconnu_est_refuse(self):
        accorder_permissions_mobile(self.comptable)
        self.client.force_login(self.comptable)

        for type_operation in ("remb", "debit_avance", "nimporte"):
            reponse = self.client.get(reverse("mobile_operation_ajouter", kwargs={"type": type_operation}))
            self.assertEqual(reponse.status_code, 404, type_operation)

    def test_l_accueil_ne_montre_que_les_ecrans_autorises(self):
        self.accorder("mobile_accueil", "mobile_presence")
        self.client.force_login(self.intrus)

        reponse = self.client.get(reverse("mobile_accueil"))

        self.assertContains(reponse, reverse("mobile_presence"))
        for nom, kwargs in [("mobile_justificatifs", {}), ("mobile_individus", {}),
                            ("mobile_operation_ajouter", {"type": "debit"}),
                            ("mobile_album_ajouter", {}), ("mobile_article_ajouter", {})]:
            self.assertNotContains(reponse, 'href="%s"' % reverse(nom, kwargs=kwargs))
        self.assertNotContains(reponse, "Comptabilité")
        self.assertNotContains(reponse, "Pour les familles")

    def test_l_onglet_mobile_est_masque_sans_permission_mobile(self):
        from core.views.menu import GetMenuPrincipal
        codes = [rubrique.code for rubrique in GetMenuPrincipal(user=self.intrus).GetChildren()]

        self.assertNotIn("mobile_toc", codes)

    def test_presence_sans_la_permission_du_bureau_reste_en_lecture(self):
        """ Le pointage passe par l'écran du bureau : sans sa permission, on prévient """
        self.accorder("mobile_accueil", "mobile_presence")
        self.client.force_login(self.intrus)

        reponse = self.client.get(reverse("mobile_presence"), {"date": "01/07/2026"})

        self.assertContains(reponse, "alerte_pointage")
        self.assertContains(reponse, "disabled")
        self.assertNotContains(reponse, 'id="tout_pointer"')

    def test_presence_avec_la_permission_du_bureau_sans_alerte(self):
        self.accorder("mobile_accueil", "mobile_presence", "registre_presence")
        self.client.force_login(self.intrus)

        reponse = self.client.get(reverse("mobile_presence"), {"date": "01/07/2026"})

        self.assertNotContains(reponse, "alerte_pointage")
        self.assertContains(reponse, 'id="tout_pointer"')
