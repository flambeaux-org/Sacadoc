"""Outils > Editeur de SMS (envoi groupé et envoi express) and the list of SMS.

The SMS gateway (Mailjet / OVH / Brevo) is replaced by a fake `requests`: nothing leaves the machine.
Business rules under test: the draft keeps its configuration, recipients are picked per category
(familles inscribed on the director's activities, individus, free input), a send posts one request per
recipient (number converted to +33, merge fields replaced), stores the result on the recipient, the
history and decrements the prepaid balance; a second send only reaches those not yet served.
"""

import json

import pytest
from django.core.exceptions import FieldError
from core.models import ConfigurationSMS, DestinataireSMS, Historique, SMS
from django.urls import reverse
from outils.utils import utils_sms
from tests.bureau.conftest import AJAX
from tests.unit.factories import ActiviteFactory, FamilleFactory, InscriptionFactory, StructureFactory, UtilisateurFactory

# Droits absents des groupes de directeurs : ces pages ne s'ouvrent en production que pour un superutilisateur
pytestmark = pytest.mark.droits("editeur_sms")


class FauxRequests:
    """Records the calls of utils_sms to the gateway and answers with a canned response."""

    def __init__(self):
        self.appels = []
        self.statut, self.corps = 200, {}

    def post(self, url, headers=None, json=None, **kwargs):
        self.appels.append({"url": url, "headers": headers, "json": json})
        corps, statut = self.corps, self.statut

        class Reponse:
            ok = statut < 300
            status_code = statut
            text = __import__("json").dumps(corps)

            def json(self):
                return corps

        return Reponse()


@pytest.fixture
def passerelle(monkeypatch):
    faux = FauxRequests()
    monkeypatch.setattr(utils_sms, "requests", faux)
    return faux


@pytest.fixture
def configuration(directeur):
    config = ConfigurationSMS.objects.create(moteur="mailjet", token="jeton", nom_exp="ASSO", solde=100)
    structure = directeur.structures.first()
    structure.configuration_sms = config
    structure.save()
    return config


def _brouillon(directeur, configuration, mobiles=("0612345678",), **kwargs):
    kwargs.setdefault("objet", "Rappel")
    kwargs.setdefault("texte", "Bonjour {UTILISATEUR_NOM_COMPLET}")
    sms = SMS.objects.create(configuration_sms=configuration, utilisateur=directeur, **kwargs)
    for mobile in mobiles:
        sms.destinataires.add(DestinataireSMS.objects.create(categorie="saisie_libre", mobile=mobile))
    return sms


def _formulaire(configuration, **overrides):
    data = {"objet": "Rappel", "texte": "Rendez-vous demain", "configuration_sms": configuration.pk, "selection": "NON_ENVOYE", "action": ""}
    data.update(overrides)
    return data


@pytest.mark.django_db
class TestBrouillonSMS:
    def test_page_vierge_propose_la_configuration_de_ma_structure(self, directeur_client, configuration):
        ConfigurationSMS.objects.create(moteur="ovh", nom_exp="AUTRE")
        form = directeur_client.get(reverse("editeur_sms")).context["form"]
        assert list(form.fields["configuration_sms"].queryset) == [configuration]
        assert form.fields["configuration_sms"].initial == configuration

    def test_enregistrer_le_brouillon(self, directeur_client, directeur, configuration):
        response = directeur_client.post(reverse("editeur_sms"), _formulaire(configuration))
        sms = SMS.objects.get()
        assert response.status_code == 302 and response.url == reverse("editeur_sms", args=[sms.pk])
        assert (sms.objet, sms.texte, sms.utilisateur, sms.configuration_sms) == ("Rappel", "Rendez-vous demain", directeur, configuration)

    @pytest.mark.xfail(strict=True, raises=AttributeError,
                       reason="BUG: outils/views/editeur_sms.py:Page.post rend le formulaire invalide via get_context_data "
                              "sans self.object (Ajouter) : erreur 500 au lieu d'afficher l'erreur")
    def test_configuration_d_une_autre_structure_refusee(self, directeur_client, configuration):
        autre = ConfigurationSMS.objects.create(moteur="ovh", nom_exp="AUTRE")
        response = directeur_client.post(reverse("editeur_sms"), _formulaire(configuration, configuration_sms=autre.pk))
        assert response.status_code == 200
        assert "configuration_sms" in response.context["form"].errors
        assert not SMS.objects.exists()

    @pytest.mark.parametrize("action, url_name", [("ajouter_familles", "editeur_sms_familles"), ("ajouter_individus", "editeur_sms_individus"),
                                                  ("ajouter_collaborateurs", "editeur_sms_collaborateurs"), ("ajouter_saisie_libre", "editeur_sms_saisie_libre")])
    def test_boutons_destinataires(self, directeur_client, configuration, action, url_name):
        response = directeur_client.post(reverse("editeur_sms"), _formulaire(configuration, action=action))
        sms = SMS.objects.get()
        assert response.url == reverse(url_name, kwargs={"idsms": sms.pk})
        assert directeur_client.get(response.url).status_code == 200

    def test_modele_ajax(self, directeur_client, configuration):
        from core.models import ModeleSMS

        modele = ModeleSMS.objects.create(categorie="saisie_libre", nom="Rentrée", objet="Rentrée", texte="C'est la rentrée")
        response = directeur_client.post(reverse("ajax_get_modele_sms"), {"idmodele": modele.pk}, **AJAX)
        assert response.json() == {"objet": "Rentrée", "texte": "C'est la rentrée"}


@pytest.mark.django_db
class TestDestinatairesSMS:
    def test_saisie_libre(self, directeur_client, directeur, configuration):
        sms = _brouillon(directeur, configuration, mobiles=())
        url = reverse("editeur_sms_saisie_libre", kwargs={"idsms": sms.pk})
        response = directeur_client.post(url, {"numeros": "0611111111;0622222222"})
        assert response.url == reverse("editeur_sms", args=[sms.pk])
        assert sorted(d.mobile for d in sms.destinataires.all()) == ["0611111111", "0622222222"]
        assert sorted(directeur_client.get(url).context["numeros"].split(";")) == ["0611111111", "0622222222"]

    @pytest.mark.xfail(strict=True, raises=FieldError,
                       reason="BUG: outils/views/editeur_sms_saisie_libre.py:post filtre `mobile=numero` sur un champ chiffré "
                              "(lookup exact non supporté) : erreur 500 dès qu'on retire un numéro (corrigé côté emails)")
    def test_saisie_libre_retire_un_numero(self, directeur_client, directeur, configuration):
        sms = _brouillon(directeur, configuration, mobiles=("0611111111", "0622222222"))
        directeur_client.post(reverse("editeur_sms_saisie_libre", kwargs={"idsms": sms.pk}), {"numeros": "0622222222"})
        assert [d.mobile for d in sms.destinataires.all()] == ["0622222222"]

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/editeur_sms_familles.py:get_queryset (et _individus) ne filtre pas par structure, "
                              "contrairement à l'éditeur d'emails : toutes les familles sont proposées")
    def test_familles_proposees_limitees_a_ma_structure(self, directeur_client, directeur, configuration, famille_bureau):
        famille, _t, _e = famille_bureau
        voisine = FamilleFactory(nom="Voisine", mobile="0644444444")
        InscriptionFactory(famille=voisine, activite=ActiviteFactory(structure=StructureFactory()))
        sms = _brouillon(directeur, configuration, mobiles=())
        liste = directeur_client.get(reverse("editeur_sms_familles", kwargs={"idsms": sms.pk}), {"draw": 1, "start": 0, "length": 50}, **AJAX).json()["data"]
        assert {row["DT_RowId"] for row in liste} == {famille.pk}

    def test_familles_ajoutees(self, directeur_client, directeur, configuration, famille_bureau):
        famille, _t, _e = famille_bureau
        famille.mobile = "0633333333"
        famille.save()
        sms = _brouillon(directeur, configuration, mobiles=())
        assert directeur_client.get(reverse("editeur_sms_familles", kwargs={"idsms": sms.pk})).status_code == 200
        directeur_client.post(reverse("editeur_sms_familles", kwargs={"idsms": sms.pk}), {"selections": json.dumps([famille.pk])})
        destinataire = sms.destinataires.get()
        assert (destinataire.famille, destinataire.mobile, destinataire.categorie) == (famille, "0633333333", "famille")

    def test_famille_qui_refuse_les_sms_groupes_ignoree(self, directeur_client, directeur, configuration, famille_bureau):
        famille, _t, _e = famille_bureau
        famille.mobile, famille.mobile_blocage = "0633333333", True
        famille.save()
        sms = _brouillon(directeur, configuration, mobiles=())
        directeur_client.post(reverse("editeur_sms_familles", kwargs={"idsms": sms.pk}), {"selections": json.dumps([famille.pk])})
        assert not sms.destinataires.exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/editeur_sms.py:Page_destinataires.post accepte n'importe quelle famille / individu posté, "
                              "même d'une autre structure (le sélecteur ne les propose pas)")
    def test_famille_d_une_autre_structure_refusee(self, directeur_client, directeur, configuration):
        voisine = FamilleFactory(nom="Voisine", mobile="0644444444")
        InscriptionFactory(famille=voisine, activite=ActiviteFactory(structure=StructureFactory()))
        sms = _brouillon(directeur, configuration, mobiles=())
        directeur_client.post(reverse("editeur_sms_familles", kwargs={"idsms": sms.pk}), {"selections": json.dumps([voisine.pk])})
        assert not sms.destinataires.exists()


@pytest.mark.django_db
class TestEnvoiSMS:
    def _envoyer(self, client, sms, configuration, **overrides):
        data = _formulaire(configuration, objet=sms.objet or "", texte=sms.texte or "", action="envoyer", selection=sms.selection)
        data.update(overrides)
        return client.post(reverse("editeur_sms", args=[sms.pk]), data)

    def test_envoi_mailjet(self, directeur_client, directeur, configuration, passerelle):
        sms = _brouillon(directeur, configuration, mobiles=("0612345678", "06.22.33.44.55"))
        assert self._envoyer(directeur_client, sms, configuration).status_code == 302
        assert sorted(a["json"]["To"] for a in passerelle.appels) == ["+33612345678", "+33622334455"]
        premier = passerelle.appels[0]
        assert premier["url"] == "https://api.mailjet.com/v4/sms-send"
        assert premier["headers"]["Authorization"] == "Bearer jeton"
        assert premier["json"]["From"] == "ASSO" and premier["json"]["Text"] == "Bonjour %s" % directeur.get_full_name()
        assert {d.resultat_envoi for d in sms.destinataires.all()} == {"ok"}
        assert Historique.objects.filter(titre="Envoi d'un SMS", utilisateur=directeur).count() == 2
        configuration.refresh_from_db()
        assert configuration.solde == 98

    def test_deuxieme_envoi_ne_touche_que_les_non_servis(self, directeur_client, directeur, configuration, passerelle):
        sms = _brouillon(directeur, configuration, mobiles=("0611111111",))
        self._envoyer(directeur_client, sms, configuration)
        sms.destinataires.add(DestinataireSMS.objects.create(categorie="saisie_libre", mobile="0622222222"))
        self._envoyer(directeur_client, sms, configuration)
        assert [a["json"]["To"] for a in passerelle.appels] == ["+33611111111", "+33622222222"]

    def test_echec_memorise_le_message_d_erreur(self, directeur_client, directeur, configuration, passerelle):
        passerelle.statut, passerelle.corps = 400, {"ErrorMessage": "Numéro invalide"}
        sms = _brouillon(directeur, configuration)
        self._envoyer(directeur_client, sms, configuration)
        assert sms.destinataires.get().resultat_envoi == "Numéro invalide"
        assert not Historique.objects.filter(titre="Envoi d'un SMS").exists()
        configuration.refresh_from_db()
        assert configuration.solde == 100  # nothing consumed
        assert directeur_client.get(reverse("editeur_sms", args=[sms.pk])).context["nbre_envois_echec"] == 1

    def test_token_errone_interrompt_l_envoi(self, directeur_client, directeur, configuration, passerelle):
        passerelle.statut, passerelle.corps = 401, {"ErrorMessage": "API key authentication/authorization failure"}
        sms = _brouillon(directeur, configuration, mobiles=("0611111111", "0622222222"))
        response = directeur_client.get(self._envoyer(directeur_client, sms, configuration).url)
        assert "Le token semble erroné" in " ".join(str(m) for m in response.context["messages"])
        assert len(passerelle.appels) == 1

    @pytest.mark.parametrize("champ, message", [("objet", "Vous devez saisir un objet"), ("texte", "Vous devez saisir un texte"),
                                                ("configuration_sms", "Vous devez sélectionner une configuration SMS dans la liste")])
    def test_champs_obligatoires_pour_envoyer(self, directeur_client, directeur, configuration, passerelle, champ, message):
        sms = _brouillon(directeur, configuration)
        response = directeur_client.get(self._envoyer(directeur_client, sms, configuration, **{champ: ""}).url)
        assert message in [str(m) for m in response.context["messages"]]
        assert not passerelle.appels

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/editeur_sms.py:Page.post teste `not sms.destinataires` (un manager, toujours vrai) "
                              "au lieu de `.exists()` : le message 'au moins un destinataire' n'apparait jamais")
    def test_sans_destinataire(self, directeur_client, directeur, configuration, passerelle):
        sms = _brouillon(directeur, configuration, mobiles=())
        response = directeur_client.get(self._envoyer(directeur_client, sms, configuration).url)
        assert "Vous devez sélectionner au moins un destinataire" in [str(m) for m in response.context["messages"]]

    def test_mode_demo(self, directeur_client, directeur, configuration, passerelle, settings):
        settings.MODE_DEMO = True
        sms = _brouillon(directeur, configuration)
        self._envoyer(directeur_client, sms, configuration)
        assert not passerelle.appels

    @pytest.mark.xfail(strict=True, raises=TypeError,
                       reason="BUG: outils/utils/utils_sms.py:Envoyer_model_sms décrémente configuration_sms.solde sans gérer solde=None "
                              "(champ facultatif) : TypeError après un envoi réussi")
    def test_envoi_avec_solde_non_renseigne(self, directeur_client, directeur, configuration, passerelle):
        configuration.solde = None
        configuration.save()
        sms = _brouillon(directeur, configuration)
        self._envoyer(directeur_client, sms, configuration)

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/sms.py:get_queryset ne filtre pas sur l'utilisateur, contrairement à la liste des emails : "
                              "les SMS de tous les utilisateurs sont listés")
    def test_liste_des_sms_de_l_utilisateur(self, directeur_client, directeur, configuration):
        mien = _brouillon(directeur, configuration, objet="Mon SMS")
        _brouillon(UtilisateurFactory(username="collegue"), configuration, objet="SMS du collègue")
        rows = directeur_client.get(reverse("sms_liste"), {"draw": 1, "start": 0, "length": 50}, **AJAX).json()["data"]
        assert {row["DT_RowId"] for row in rows} == {mien.pk}

    def test_liste_des_sms_et_suppression(self, directeur_client, directeur, configuration):
        mien = _brouillon(directeur, configuration, objet="Mon SMS", mobiles=("0611111111", "0622222222"))
        rows = directeur_client.get(reverse("sms_liste"), {"draw": 1, "start": 0, "length": 50}, **AJAX).json()["data"]
        assert [row["DT_RowId"] for row in rows] == [mien.pk] and rows[0]["4"] == "2"
        directeur_client.post(reverse("sms_supprimer", args=[mien.pk]))
        assert not SMS.objects.filter(pk=mien.pk).exists()


@pytest.mark.django_db
class TestSMSExpress:
    @pytest.fixture
    def sms(self, directeur, configuration, famille_bureau):
        famille, _t, _e = famille_bureau
        sms = SMS.objects.create(objet="Express", texte="Bonjour", configuration_sms=configuration, utilisateur=directeur, selection="NON_ENVOYE")
        sms.destinataires.add(DestinataireSMS.objects.create(categorie="famille", famille=famille, mobile="0611111111"))
        return sms

    def _post(self, client, sms, configuration, **overrides):
        data = {"idsms": sms.pk, "objet": "Express", "texte": "Bonjour", "configuration_sms": configuration.pk, "destinataire": "0699999999"}
        data.update(overrides)
        return client.post(reverse("ajax_envoyer_sms_express"), data, **AJAX)

    def test_envoi_reussi(self, directeur_client, sms, configuration, passerelle):
        response = self._post(directeur_client, sms, configuration)
        assert response.status_code == 200 and response.json() == {"message": "Le SMS a été envoyé avec succès"}

    @pytest.mark.parametrize("champ, message", [("objet", "Vous devez saisir un objet"), ("texte", "Vous devez saisir un texte"),
                                                ("configuration_sms", "Vous devez sélectionner une configuration SMS"),
                                                ("destinataire", "Vous devez sélectionner un destinataire")])
    def test_champs_obligatoires(self, directeur_client, sms, configuration, passerelle, champ, message):
        response = self._post(directeur_client, sms, configuration, **{champ: ""})
        assert response.status_code == 401 and response.json() == {"message": message}
        assert not passerelle.appels

    def test_echec_de_la_passerelle(self, directeur_client, sms, configuration, passerelle):
        passerelle.statut, passerelle.corps = 400, {"ErrorMessage": "Solde insuffisant"}
        response = self._post(directeur_client, sms, configuration)
        assert response.status_code == 401 and response.json() == {"message": "Le SMS n'a pas pu être envoyé"}

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/editeur_sms_express.py:Envoyer_sms modifie `sms.destinataires.first().mobile` puis "
                              "sauve un autre `.first()` : le numéro saisi n'est jamais utilisé, le SMS part au numéro de la fiche")
    def test_le_numero_saisi_est_utilise(self, directeur_client, sms, configuration, passerelle):
        self._post(directeur_client, sms, configuration)
        assert passerelle.appels[0]["json"]["To"] == "+33699999999"

    def test_editeur_express_dans_un_modal(self, directeur_client, configuration, famille_bureau):
        famille, _t, _e = famille_bureau
        famille.mobile = "0611111111"
        famille.save()
        response = directeur_client.post(reverse("ajax_get_view_editeur_sms"), {"donnees": json.dumps({"idfamille": famille.pk, "categorie": "saisie_libre", "champs": {}})}, **AJAX)
        assert response.status_code == 200
        sms = SMS.objects.get()
        assert sms.configuration_sms == configuration and sms.verrouillage_destinataires is False
        assert sms.destinataires.get().mobile == "0611111111"
