"""Outils > Editeur d'emails (envoi groupé) and the list of emails of the director.

Business rules under test:
- the draft is saved with its sender, and each "ajouter des destinataires" button leads to the matching selector;
- recipients can be picked from the families (only those inscribed on the director's activities are
  offered), the individuals, or typed freely; unchecking removes them;
- sending delivers one email per recipient (merge fields replaced, sender = chosen address), stores the
  result on each recipient and writes the history; a second send only reaches those not yet served;
- sending is refused without recipient / sender / subject / text, and in demo mode;
- the list only shows the director's own emails; the family can unsubscribe from group emails.
Emails go through Django's locmem outbox (the sending code opens its own connection, rerouted here).
"""

import json

import pytest
from core.models import Destinataire, Historique, Mail, ModeleEmail, SignatureEmail
from django.core import mail as djangomail
from django.urls import reverse
from outils.utils import utils_email
from tests.bureau.conftest import AJAX
from tests.unit.factories import AdresseMailFactory, FamilleFactory, InscriptionFactory, StructureFactory, UtilisateurFactory, ActiviteFactory

LOCMEM = "django.core.mail.backends.locmem.EmailBackend"


@pytest.fixture
def outbox(monkeypatch):
    real = djangomail.get_connection
    monkeypatch.setattr(utils_email.djangomail, "get_connection", lambda *a, **k: real(LOCMEM))
    djangomail.outbox = []
    return djangomail.outbox


@pytest.fixture
def expediteur(directeur):
    adresse = AdresseMailFactory(adresse="asso@sacadoc.test", moteur="console")
    directeur.adresse_exp = adresse
    directeur.save()
    return adresse


def _brouillon(directeur, expediteur, destinataires=("a@test.org",), **kwargs):
    kwargs.setdefault("objet", "Bonjour {ORGANISATEUR_NOM}")
    kwargs.setdefault("html", "<p>Message de {UTILISATEUR_NOM_COMPLET}</p>")
    mail = Mail.objects.create(categorie="saisie_libre", adresse_exp=expediteur, utilisateur=directeur, **kwargs)
    for adresse in destinataires:
        mail.destinataires.add(Destinataire.objects.create(categorie="saisie_libre", adresse=adresse))
    return mail


def _formulaire(expediteur, **overrides):
    data = {"objet": "Objet", "html": "<p>Texte</p>", "adresse_exp": expediteur.pk, "selection": "NON_ENVOYE", "action": ""}
    data.update(overrides)
    return data


@pytest.mark.django_db
class TestBrouillon:
    def test_page_vierge(self, directeur_client, expediteur):
        response = directeur_client.get(reverse("editeur_emails"))
        assert response.status_code == 200
        assert response.context["form"].fields["adresse_exp"].initial == expediteur
        assert response.context["intro_envoi"] == "Aucun envoi"

    def test_adresses_d_expedition_proposees(self, directeur_client, directeur, expediteur):
        autre = AdresseMailFactory(adresse="autre@test.org")
        inactive = AdresseMailFactory(adresse="inactive@test.org", actif=False)
        structure = directeur.structures.first()
        structure.adresse_exp = inactive
        structure.save()
        queryset = directeur_client.get(reverse("editeur_emails")).context["form"].fields["adresse_exp"].queryset
        assert list(queryset) == [expediteur]  # neither another address nor an inactive one
        assert autre not in queryset

    def test_enregistrer_le_brouillon(self, directeur_client, directeur, expediteur):
        response = directeur_client.post(reverse("editeur_emails"), _formulaire(expediteur, objet="Réunion", html="<p>Venez</p>"))
        mail = Mail.objects.get()
        assert response.status_code == 302 and response.url == reverse("editeur_emails", args=[mail.pk])
        assert (mail.objet, mail.html, mail.categorie) == ("Réunion", "<p>Venez</p>", "saisie_libre")
        assert (mail.utilisateur, mail.adresse_exp) == (directeur, expediteur)
        assert not mail.destinataires.exists()
        assert not djangomail.outbox

    def test_modifier_le_brouillon(self, directeur_client, directeur, expediteur):
        mail = _brouillon(directeur, expediteur)
        response = directeur_client.post(reverse("editeur_emails", args=[mail.pk]), _formulaire(expediteur, objet="Nouveau"))
        assert response.status_code == 302
        mail.refresh_from_db()
        assert mail.objet == "Nouveau"
        assert Mail.objects.count() == 1

    @pytest.mark.xfail(strict=True, raises=AttributeError,
                       reason="BUG: outils/views/editeur_emails.py:Page.post rend le formulaire invalide via get_context_data "
                              "sans self.object (Ajouter) : erreur 500 au lieu d'afficher l'erreur")
    def test_adresse_d_expedition_non_autorisee(self, directeur_client, expediteur):
        autre = AdresseMailFactory(adresse="interdite@test.org")
        response = directeur_client.post(reverse("editeur_emails"), _formulaire(expediteur, adresse_exp=autre.pk))
        assert response.status_code == 200
        assert "adresse_exp" in response.context["form"].errors
        assert not Mail.objects.exists()

    @pytest.mark.parametrize("action, url_name", [
        ("ajouter_familles", "editeur_emails_familles"), ("ajouter_individus", "editeur_emails_individus"),
        ("ajouter_collaborateurs", "editeur_emails_collaborateurs"), ("ajouter_contacts", "editeur_emails_contacts"),
        ("ajouter_diffusion", "editeur_emails_listes_diffusion"), ("ajouter_saisie_libre", "editeur_emails_saisie_libre")])
    def test_boutons_destinataires(self, directeur_client, expediteur, action, url_name):
        response = directeur_client.post(reverse("editeur_emails"), _formulaire(expediteur, action=action))
        mail = Mail.objects.get()
        assert response.url == reverse(url_name, kwargs={"idmail": mail.pk})
        assert directeur_client.get(response.url).status_code == 200

    def test_modeles_et_signatures_ajax(self, directeur_client, expediteur):
        modele = ModeleEmail.objects.create(categorie="saisie_libre", nom="Rentrée", objet="Rentrée 2026", html="<p>Bienvenue</p>")
        signature = SignatureEmail.objects.create(nom="Direction", html="<p>La direction</p>")
        reponse = directeur_client.post(reverse("ajax_get_modele_email"), {"idmodele": modele.pk}, **AJAX)
        assert reponse.json() == {"objet": "Rentrée 2026", "html": "<p>Bienvenue</p>"}
        reponse = directeur_client.post(reverse("ajax_get_signature_email"), {"idsignature": signature.pk}, **AJAX)
        assert reponse.json() == {"html": "<p>La direction</p>"}
        page = directeur_client.get(reverse("editeur_emails"))
        assert list(page.context["modeles"]) == [modele] and list(page.context["signatures"]) == [signature]
        assert directeur_client.post(reverse("ajax_get_modele_email"), {"idmodele": modele.pk}).status_code == 400  # not AJAX

    def test_piece_jointe_ajoutee_et_retiree(self, directeur_client, expediteur, settings, tmp_path):
        from django.core.files.uploadedfile import SimpleUploadedFile

        settings.MEDIA_ROOT = str(tmp_path)
        response = directeur_client.post(reverse("editeur_emails"), dict(_formulaire(expediteur), pieces_jointes=SimpleUploadedFile("note.txt", b"contenu")))
        mail = Mail.objects.get()
        assert response.status_code == 302
        piece = mail.pieces_jointes.get()
        assert piece.nom == "note.txt"
        directeur_client.post(reverse("editeur_emails", args=[mail.pk]), dict(_formulaire(expediteur), suppr_piece_jointe=piece.pk))
        assert not mail.pieces_jointes.exists()


@pytest.mark.django_db
class TestEnvoi:
    def _envoyer(self, client, mail, expediteur, **overrides):
        data = _formulaire(expediteur, objet=mail.objet or "", html=mail.html or "", action="envoyer", selection=mail.selection)
        data.update(overrides)
        return client.post(reverse("editeur_emails", args=[mail.pk]), data)

    def test_envoi_a_chaque_destinataire(self, directeur_client, directeur, expediteur, organisateur, outbox):
        mail = _brouillon(directeur, expediteur, destinataires=("a@test.org", "b@test.org"))
        response = self._envoyer(directeur_client, mail, expediteur)
        assert response.status_code == 302
        assert sorted(m.to[0] for m in outbox) == ["a@test.org", "b@test.org"]
        message = outbox[0]
        assert message.from_email == "asso@sacadoc.test"
        assert message.subject == "Bonjour %s" % organisateur.nom  # merge fields
        assert directeur.get_full_name() in message.alternatives[0][0]
        assert "{" not in message.subject and "{" not in message.alternatives[0][0]
        assert {d.resultat_envoi for d in mail.destinataires.all()} == {"ok"}
        assert all(d.date_envoi for d in mail.destinataires.all())
        assert Historique.objects.filter(titre="Envoi d'un email", utilisateur=directeur).count() == 2

    def test_deuxieme_envoi_ne_touche_que_les_non_servis(self, directeur_client, directeur, expediteur, organisateur, outbox):
        mail = _brouillon(directeur, expediteur, destinataires=("a@test.org",))
        self._envoyer(directeur_client, mail, expediteur)
        mail.destinataires.add(Destinataire.objects.create(categorie="saisie_libre", adresse="c@test.org"))
        self._envoyer(directeur_client, mail, expediteur)
        assert [m.to[0] for m in outbox] == ["a@test.org", "c@test.org"]

    def test_selection_tous_renvoie_a_tout_le_monde(self, directeur_client, directeur, expediteur, organisateur, outbox):
        mail = _brouillon(directeur, expediteur, destinataires=("a@test.org",), selection="TOUS")
        self._envoyer(directeur_client, mail, expediteur)
        self._envoyer(directeur_client, mail, expediteur)
        assert len(outbox) == 2

    def test_selection_limitee_aux_n_premiers(self, directeur_client, directeur, expediteur, organisateur, outbox):
        mail = _brouillon(directeur, expediteur, destinataires=["%d@test.org" % i for i in range(12)], selection="NON_ENVOYE_10")
        self._envoyer(directeur_client, mail, expediteur)
        assert len(outbox) == 10
        assert mail.destinataires.filter(resultat_envoi="ok").count() == 10
        self._envoyer(directeur_client, mail, expediteur)
        assert len(outbox) == 12

    def test_valeurs_de_fusion_du_destinataire(self, directeur_client, directeur, expediteur, organisateur, outbox):
        mail = _brouillon(directeur, expediteur, destinataires=(), html="<p>Facture de {FAMILLE_NOM}</p>")
        mail.destinataires.add(Destinataire.objects.create(categorie="saisie_libre", adresse="a@test.org", valeurs=json.dumps({"{FAMILLE_NOM}": "DUPONT"})))
        self._envoyer(directeur_client, mail, expediteur)
        assert "Facture de DUPONT" in outbox[0].alternatives[0][0]

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/editeur_emails.py:Page.post teste `not mail.destinataires` (un manager, toujours vrai) "
                              "au lieu de `.exists()` : le message 'au moins un destinataire' n'apparait jamais")
    def test_sans_destinataire(self, directeur_client, directeur, expediteur, outbox):
        mail = _brouillon(directeur, expediteur, destinataires=())
        response = directeur_client.get(self._envoyer(directeur_client, mail, expediteur).url)
        assert "Vous devez sélectionner au moins un destinataire" in [str(m) for m in response.context["messages"]]
        assert not outbox

    def test_sans_objet(self, directeur_client, directeur, expediteur, outbox):
        mail = _brouillon(directeur, expediteur)
        response = directeur_client.get(self._envoyer(directeur_client, mail, expediteur, objet="").url)
        assert "Vous devez saisir un objet" in [str(m) for m in response.context["messages"]]
        assert not outbox

    def test_sans_texte(self, directeur_client, directeur, expediteur, outbox):
        mail = _brouillon(directeur, expediteur)
        response = directeur_client.get(self._envoyer(directeur_client, mail, expediteur, html="").url)
        assert "Vous devez saisir un texte" in [str(m) for m in response.context["messages"]]
        assert not outbox

    def test_sans_adresse_d_expedition(self, directeur_client, directeur, expediteur, outbox):
        mail = _brouillon(directeur, expediteur)
        response = directeur_client.get(self._envoyer(directeur_client, mail, expediteur, adresse_exp="").url)
        assert "Vous devez sélectionner une adresse d'expédition dans la liste" in [str(m) for m in response.context["messages"]]
        assert not outbox

    def test_mode_demo(self, directeur_client, directeur, expediteur, outbox, settings):
        settings.MODE_DEMO = True
        mail = _brouillon(directeur, expediteur)
        response = directeur_client.get(self._envoyer(directeur_client, mail, expediteur).url)
        assert "mode démo" in " ".join(str(m) for m in response.context["messages"])
        assert not outbox

    def test_echec_d_envoi_memorise_sur_le_destinataire(self, directeur_client, directeur, expediteur, organisateur, outbox, monkeypatch):
        from django.core.mail import EmailMultiAlternatives

        def echec(self, *a, **k):
            raise OSError("boîte pleine")

        monkeypatch.setattr(EmailMultiAlternatives, "send", echec)
        mail = _brouillon(directeur, expediteur)
        self._envoyer(directeur_client, mail, expediteur)
        destinataire = mail.destinataires.get()
        assert "boîte pleine" in destinataire.resultat_envoi
        assert not Historique.objects.filter(titre="Envoi d'un email").exists()
        page = directeur_client.get(reverse("editeur_emails", args=[mail.pk]))
        assert page.context["nbre_envois_echec"] == 1 and "1 envoi en échec" in page.context["intro_envoi"]

    def test_compteurs_de_la_page(self, directeur_client, directeur, expediteur, organisateur, outbox):
        mail = _brouillon(directeur, expediteur, destinataires=("a@test.org",))
        self._envoyer(directeur_client, mail, expediteur)
        mail.destinataires.add(Destinataire.objects.create(categorie="saisie_libre", adresse="b@test.org"))
        context = directeur_client.get(reverse("editeur_emails", args=[mail.pk])).context
        assert (context["nbre_envois_reussis"], context["nbre_envois_attente"], context["nbre_envois_echec"]) == (1, 1, 0)
        assert context["intro_envoi"] == "1 envoi réussi et 1 envoi en attente"

    def test_lien_de_desinscription_ajoute_si_active(self, directeur_client, directeur, expediteur, organisateur, outbox):
        famille = FamilleFactory(nom="Martin")
        expediteur.lien_desinscription = True
        expediteur.save()
        mail = _brouillon(directeur, expediteur, destinataires=())
        for adresse in ("m1@test.org", "m2@test.org"):
            mail.destinataires.add(Destinataire.objects.create(categorie="famille", famille=famille, adresse=adresse))
        self._envoyer(directeur_client, mail, expediteur)
        assert all("/desinscription/" in m.alternatives[0][0] for m in outbox)


@pytest.mark.django_db
class TestDestinataires:
    @pytest.fixture
    def familles(self, famille_bureau, structure):
        """The director's family (inscribed on his activity) and a family of another structure."""
        mienne, titulaire, enfant = famille_bureau
        mienne.mail = "mienne@test.org"
        mienne.save()
        voisine = FamilleFactory(nom="Voisine", mail="voisine@test.org")
        InscriptionFactory(famille=voisine, activite=ActiviteFactory(structure=StructureFactory()))
        return mienne, voisine

    def test_familles_proposees_de_ma_structure(self, directeur_client, directeur, expediteur, familles):
        mienne, voisine = familles
        mail = _brouillon(directeur, expediteur)
        response = directeur_client.get(reverse("editeur_emails_familles", kwargs={"idmail": mail.pk}), {"draw": 1, "start": 0, "length": 50}, **AJAX)
        assert {row["DT_RowId"] for row in response.json()["data"]} == {mienne.pk}

    def test_ajouter_et_retirer_des_familles(self, directeur_client, directeur, expediteur, familles):
        mienne, _v = familles
        mail = _brouillon(directeur, expediteur, destinataires=())
        url = reverse("editeur_emails_familles", kwargs={"idmail": mail.pk})
        response = directeur_client.post(url, {"selections": json.dumps([mienne.pk])})
        assert response.url == reverse("editeur_emails", args=[mail.pk])
        destinataire = mail.destinataires.get()
        assert (destinataire.famille, destinataire.adresse, destinataire.categorie) == (mienne, "mienne@test.org", "famille")
        assert directeur_client.get(url).context["liste_coches"] == [mienne.pk]
        # posting the same selection again does not duplicate
        directeur_client.post(url, {"selections": json.dumps([mienne.pk])})
        assert mail.destinataires.count() == 1
        directeur_client.post(url, {"selections": json.dumps([])})
        assert not mail.destinataires.exists()

    def test_famille_qui_refuse_les_mails_groupes_ignoree(self, directeur_client, directeur, expediteur, familles):
        mienne, _v = familles
        mienne.email_blocage = True
        mienne.save()
        mail = _brouillon(directeur, expediteur, destinataires=())
        directeur_client.post(reverse("editeur_emails_familles", kwargs={"idmail": mail.pk}), {"selections": json.dumps([mienne.pk])})
        assert not mail.destinataires.exists()

    def test_famille_sans_adresse_ignoree(self, directeur_client, directeur, expediteur, familles):
        mienne, _v = familles
        mienne.mail = None
        mienne.save()
        mail = _brouillon(directeur, expediteur, destinataires=())
        directeur_client.post(reverse("editeur_emails_familles", kwargs={"idmail": mail.pk}), {"selections": json.dumps([mienne.pk])})
        assert not mail.destinataires.exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/editeur_emails.py:Page_destinataires.post accepte n'importe quelle famille postée, "
                              "même d'une autre structure (le sélecteur ne les propose pas)")
    def test_famille_d_une_autre_structure_refusee(self, directeur_client, directeur, expediteur, familles):
        _m, voisine = familles
        mail = _brouillon(directeur, expediteur, destinataires=())
        directeur_client.post(reverse("editeur_emails_familles", kwargs={"idmail": mail.pk}), {"selections": json.dumps([voisine.pk])})
        assert not mail.destinataires.exists()

    def test_individus_utilisent_le_mail_de_la_famille(self, directeur_client, directeur, expediteur, famille_bureau):
        famille, titulaire, enfant = famille_bureau
        famille.mail = "parents@test.org"
        famille.save()
        mail = _brouillon(directeur, expediteur, destinataires=())
        directeur_client.post(reverse("editeur_emails_individus", kwargs={"idmail": mail.pk}), {"selections": json.dumps([enfant.pk])})
        destinataire = mail.destinataires.get()
        assert (destinataire.individu, destinataire.adresse, destinataire.categorie) == (enfant, "parents@test.org", "individu")

    def test_saisie_libre(self, directeur_client, directeur, expediteur):
        mail = _brouillon(directeur, expediteur, destinataires=())
        url = reverse("editeur_emails_saisie_libre", kwargs={"idmail": mail.pk})
        response = directeur_client.post(url, {"adresses": "un@test.org;deux@test.org"})
        assert response.url == reverse("editeur_emails", args=[mail.pk])
        assert sorted(d.adresse for d in mail.destinataires.all()) == ["deux@test.org", "un@test.org"]
        assert sorted(directeur_client.get(url).context["adresses"].split(";")) == ["deux@test.org", "un@test.org"]

    def test_saisie_libre_adresse_invalide_signalee_et_ignoree(self, directeur_client, directeur, expediteur):
        mail = _brouillon(directeur, expediteur, destinataires=())
        response = directeur_client.post(reverse("editeur_emails_saisie_libre", kwargs={"idmail": mail.pk}), {"adresses": "bon@test.org;pas-une-adresse"}, follow=True)
        assert [d.adresse for d in mail.destinataires.all()] == ["bon@test.org"]
        assert "pas-une-adresse" in " ".join(str(m) for m in response.context["messages"])

    def test_saisie_libre_retire_les_adresses_supprimees(self, directeur_client, directeur, expediteur):
        mail = _brouillon(directeur, expediteur, destinataires=("a@test.org", "b@test.org"))
        directeur_client.post(reverse("editeur_emails_saisie_libre", kwargs={"idmail": mail.pk}), {"adresses": "b@test.org"})
        assert [d.adresse for d in mail.destinataires.all()] == ["b@test.org"]


@pytest.mark.django_db
class TestListeDesEmails:
    def _rows(self, client):
        return client.get(reverse("emails_liste"), {"draw": 1, "start": 0, "length": 50}, **AJAX).json()["data"]

    def test_seulement_mes_emails(self, directeur_client, directeur, expediteur):
        mien = _brouillon(directeur, expediteur, objet="Mon mail", destinataires=("a@test.org", "b@test.org"))
        _brouillon(UtilisateurFactory(username="collegue"), expediteur, objet="Mail du collègue")
        rows = self._rows(directeur_client)
        assert [row["DT_RowId"] for row in rows] == [mien.pk]
        assert "Mon mail" in rows[0]["3"] and rows[0]["4"] == "2"

    def test_supprimer_un_email_supprime_ses_destinataires(self, directeur_client, directeur, expediteur):
        mail = _brouillon(directeur, expediteur)
        response = directeur_client.post(reverse("emails_supprimer", args=[mail.pk]))
        assert response.status_code == 302
        assert not Mail.objects.exists() and not Destinataire.objects.exists()

    def test_supprimer_plusieurs_emails(self, directeur_client, directeur, expediteur):
        m1, m2 = _brouillon(directeur, expediteur), _brouillon(directeur, expediteur)
        garde = _brouillon(directeur, expediteur)
        assert directeur_client.get(reverse("emails_supprimer_plusieurs", args=["%d;%d" % (m1.pk, m2.pk)])).status_code == 200
        directeur_client.post(reverse("emails_supprimer_plusieurs", args=["%d;%d" % (m1.pk, m2.pk)]))
        assert list(Mail.objects.all()) == [garde]

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/editeur_emails.py:Modifier ne vérifie pas le propriétaire, "
                              "le brouillon (destinataires inclus) d'un autre utilisateur est ouvert par son id")
    def test_brouillon_d_un_autre_utilisateur_inaccessible(self, directeur_client, expediteur):
        autre = UtilisateurFactory(username="collegue")
        mail = _brouillon(autre, expediteur, objet="Confidentiel")
        response = directeur_client.get(reverse("editeur_emails", args=[mail.pk]))
        assert response.status_code in (302, 403, 404)


@pytest.mark.django_db
class TestDesinscription:
    def test_desinscription_par_lien_signe(self, client, db):
        famille = FamilleFactory(mail="parent@test.org")
        lien = utils_email.Generation_lien_desinscription(request=client.get("/").wsgi_request, idfamille=famille.pk, adresse="parent@test.org")
        assert lien.endswith(reverse("desinscription", args=[lien.rsplit("/", 1)[1]]))
        assert utils_email.Desinscription(valeur=lien.rsplit("/", 1)[1]) is True
        famille.refresh_from_db()
        assert famille.email_blocage

    def test_lien_pour_une_autre_adresse_refuse(self, db):
        from django.core import signing

        famille = FamilleFactory(mail="parent@test.org")
        valeur = signing.dumps({"pk": str(famille.pk), "mail": "ancienne@test.org"})
        assert utils_email.Desinscription(valeur=valeur) is False
        famille.refresh_from_db()
        assert not famille.email_blocage

    def test_lien_falsifie_refuse(self, db):
        assert utils_email.Desinscription(valeur="n-importe-quoi") is False


@pytest.mark.parametrize("adresse, valide", [("jean.dupont@exemple.fr", True), ("a-b_c@sous.domaine.org", True), ("sans-arobase.fr", False), ("", False), ("@x.fr", False)])
def test_validation_adresse(adresse, valide):
    assert bool(utils_email.Validation_adresse().Check(adresse=adresse)) is valide
