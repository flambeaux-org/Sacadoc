"""Director <-> family messaging (fiche famille > Messagerie) and the director's perimeter.

Product rules (confirmed):
- the "Messages" counter of the fiche famille shows the family's messages the staff
  has not read yet;
- a director only works within his own structures: he cannot open the fiche of a
  family that is only inscribed in other structures, nor read or post in another
  structure's conversation; the author and structure of a message are set server-side.
  A family with no inscription at all (e.g. just created) stays reachable.
"""

import datetime

import pytest
from core.models import (
    CompteBancaire,
    Facture,
    Mail,
    ModeleImpression,
    ModeReglement,
    Payeur,
    PortailMessage,
    Prestation,
    Reglement,
    Utilisateur,
    Ventilation,
)
from core.views.recherche import View
from django.test import Client, RequestFactory
from django.urls import reverse
from tests.unit.factories import (
    ActiviteFactory,
    IndividuFactory,
    InscriptionFactory,
    PortailMessageFactory,
    RattachementFactory,
    StructureFactory,
    UtilisateurFactory,
    create_famille_complete,
)


def _url_discussion(famille, structure):
    return reverse("famille_messagerie_portail", kwargs={"idfamille": famille.pk, "idstructure": structure.pk})


def _poster(client, famille, structure, texte="Bonjour", **overrides):
    data = {"famille": famille.pk, "structure": structure.pk,
            "utilisateur": client.session.get("_auth_user_id"), "texte": texte}
    data.update(overrides)
    return client.post(_url_discussion(famille, structure), data)


def _portail_client(famille):
    client = Client()
    client.force_login(Utilisateur.objects.get(pk=famille.utilisateur_id))
    return client


@pytest.fixture
def autre_structure(db):
    return StructureFactory(nom="Structure voisine")


@pytest.mark.django_db
class TestDiscussion:
    def test_seules_mes_structures_sont_proposees(self, directeur_client, famille_bureau, structure, autre_structure):
        famille, _t, _e = famille_bureau
        response = directeur_client.get(reverse("famille_messagerie_portail", args=[famille.pk]))
        assert list(response.context["liste_structures"]) == [structure]

    def test_envoyer_un_message_a_la_famille(self, directeur_client, directeur, famille_bureau, structure):
        famille, _t, _e = famille_bureau
        response = _poster(directeur_client, famille, structure, texte="Pensez au certificat médical")
        assert response.status_code == 302
        assert response["Location"] == _url_discussion(famille, structure)

        message = PortailMessage.objects.get(famille=famille)
        assert message.structure == structure
        assert message.utilisateur == directeur
        assert "certificat médical" in message.texte
        assert message.date_lecture is None

    def test_la_famille_lit_le_message_sur_le_portail(self, directeur_client, famille_bureau, structure):
        famille, _t, _e = famille_bureau
        _poster(directeur_client, famille, structure, texte="Réunion de rentrée samedi")

        response = _portail_client(famille).get(reverse("portail_messagerie", args=[structure.pk]))
        assert response.status_code == 200
        assert any("Réunion de rentrée" in m.texte for m in response.context["liste_messages"])
        # Opening the conversation marks the director's message as read
        assert PortailMessage.objects.get(famille=famille).date_lecture is not None

    def test_la_reponse_de_la_famille_apparait_dans_la_discussion(self, directeur_client, famille_bureau, structure):
        famille, _t, _e = famille_bureau
        reponse = PortailMessageFactory(famille=famille, structure=structure, texte="Bien reçu, merci")
        response = directeur_client.get(_url_discussion(famille, structure))
        assert reponse in response.context["liste_messages_discussion"]

    def test_pas_de_notification_email_si_desactivee(self, directeur_client, famille_bureau, structure):
        famille, _t, _e = famille_bureau
        _poster(directeur_client, famille, structure)
        assert not Mail.objects.filter(categorie="portail_notification_message").exists()

    def test_notification_sans_modele_signale_une_erreur(
        self, directeur_client, famille_bureau, structure, set_parametre_portail
    ):
        famille, _t, _e = famille_bureau
        set_parametre_portail("messagerie_envoyer_notification_famille", True)
        response = _poster(directeur_client, famille, structure, texte="Avec notification")
        messages = [str(m) for m in directeur_client.get(_url_discussion(famille, structure)).context["messages"]]
        assert response.status_code == 302
        assert any("Aucun modèle d'email" in m for m in messages)
        # The message itself is still delivered on the portal
        assert PortailMessage.objects.filter(famille=famille, texte__contains="Avec notification").exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: famille.Resume counts nbre_messages_non_lus with utilisateur__isnull=False, i.e. the "
        "staff's own messages the family has not read, instead of the family's messages the staff "
        "has not read (utilisateur__isnull=True), as the header notifications do."
    ))
    def test_compteur_messages_du_resume(self, directeur_client, directeur, famille_bureau, structure):
        famille, _t, _e = famille_bureau
        PortailMessageFactory(famille=famille, structure=structure, texte="Question 1")
        PortailMessageFactory(famille=famille, structure=structure, texte="Question 2")
        PortailMessageFactory(famille=famille, structure=structure, texte="Déjà lue",
                              date_lecture=datetime.datetime(2026, 1, 1))
        PortailMessageFactory(famille=famille, structure=structure, utilisateur=directeur, texte="Réponse")
        response = directeur_client.get(reverse("famille_resume", args=[famille.pk]))
        assert response.context["nbre_messages_non_lus"] == 2


@pytest.mark.django_db
class TestPerimetreMessagerie:
    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: famille_messagerie_portail lists the conversation of whatever idstructure is in the URL, "
        "including structures the director does not belong to."
    ))
    def test_lire_la_discussion_d_une_autre_structure_interdit(self, directeur_client, famille_bureau, autre_structure):
        famille, _t, _e = famille_bureau
        prive = PortailMessageFactory(famille=famille, structure=autre_structure, texte="Confidentiel")
        response = directeur_client.get(_url_discussion(famille, autre_structure))
        assert response.status_code in (403, 404) or prive not in response.context["liste_messages_discussion"]

    def test_poster_au_nom_d_une_autre_structure_interdit(self, directeur_client, famille_bureau, autre_structure):
        famille, _t, _e = famille_bureau
        _poster(directeur_client, famille, autre_structure, texte="Usurpation")
        assert not PortailMessage.objects.filter(structure=autre_structure).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: the author ('utilisateur') of a staff message comes from a hidden POST field, so a "
        "director can post a message attributed to another staff member."
    ))
    def test_l_auteur_du_message_est_toujours_le_directeur(self, directeur_client, directeur, famille_bureau, structure):
        famille, _t, _e = famille_bureau
        collegue = UtilisateurFactory(username="collegue")
        _poster(directeur_client, famille, structure, texte="Signé par un autre", utilisateur=collegue.pk)
        assert PortailMessage.objects.get(famille=famille).utilisateur == directeur


@pytest.fixture
def famille_autre_structure(db, organisateur, autre_structure):
    """A family whose only inscription is on another structure's activity."""
    _user, famille, ratt = create_famille_complete(username="famille_voisine")
    InscriptionFactory(famille=famille, individu=ratt[1].individu,
                       activite=ActiviteFactory(structure=autre_structure),
                       date_debut=datetime.date(2020, 1, 1))
    return famille, ratt[1].individu


@pytest.mark.django_db
class TestPerimetreFiches:
    def test_famille_sans_inscription_accessible(self, directeur_client, organisateur):
        """A freshly created family (no inscription yet) must stay reachable by the director."""
        _user, famille, ratt = create_famille_complete(username="nouvelle")
        assert directeur_client.get(reverse("famille_resume", args=[famille.pk])).status_code == 200
        assert directeur_client.get(
            reverse("individu_resume", args=[famille.pk, ratt[1].individu.pk])
        ).status_code == 200

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: fiche famille pages only check the user category, not the perimeter: any director "
        "can open a family inscribed solely in another structure by changing the id in the URL."
    ))
    def test_fiche_famille_hors_perimetre_interdite(self, directeur_client, famille_autre_structure):
        famille, _enfant = famille_autre_structure
        assert directeur_client.get(reverse("famille_resume", args=[famille.pk])).status_code in (403, 404)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: same as the fiche famille — the fiche individu of a family outside the director's "
        "structures (including medical data) is readable by URL."
    ))
    def test_fiche_individu_hors_perimetre_interdite(self, directeur_client, famille_autre_structure):
        famille, enfant = famille_autre_structure
        url = reverse("individu_medical_liste", args=[famille.pk, enfant.pk])
        assert directeur_client.get(url).status_code in (403, 404)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: the idfamille / idindividu pair is never checked: a fiche individu can be opened under "
        "any famille id, mixing one family's header with another family's member."
    ))
    def test_individu_d_une_autre_famille_refuse(self, directeur_client, famille_bureau, organisateur):
        famille, _t, _e = famille_bureau
        _user, autre, ratt = create_famille_complete(username="tierce")
        response = directeur_client.get(reverse("individu_resume", args=[famille.pk, ratt[1].individu.pk]))
        assert response.status_code in (403, 404)


@pytest.fixture
def famille_partagee(famille_bureau, autre_structure):
    """`famille_bureau`, whose second child is enrolled in another structure, with one record of each structure."""
    famille, titulaire, enfant = famille_bureau
    cadet = RattachementFactory(famille=famille, individu=IndividuFactory(nom="Enfant", prenom="Cadet"),
                                categorie=2).individu
    activite_voisine = ActiviteFactory(structure=autre_structure, nom="Camp voisin")
    dossiers = {}
    for nom, individu, activite in (("ici", enfant, enfant.inscription_set.get().activite),
                                    ("ailleurs", cadet, activite_voisine)):
        if nom == "ailleurs":
            InscriptionFactory(famille=famille, individu=cadet, activite=activite,
                               date_debut=datetime.date(2020, 1, 1))
        facture = Facture.objects.create(famille=famille, numero=activite.pk, date_edition=datetime.date.today(),
                                         date_debut=datetime.date.today(), date_fin=datetime.date.today(), total=50,
                                         solde=50, activites=str(activite.pk))
        prestation = Prestation.objects.create(
            famille=famille, individu=individu, activite=activite, date=datetime.date.today(), label=nom,
            categorie="consommation", montant_initial=50, montant=50, facture=facture)
        reglement = Reglement.objects.create(
            famille=famille, date=datetime.date.today(), montant=50,
            payeur=Payeur.objects.create(famille=famille, nom=nom), mode=ModeReglement.objects.create(label=nom),
            compte=CompteBancaire.objects.create(nom=nom, structure=activite.structure),
            modelimp=ModeleImpression.objects.create(categorie="reglement", nom=nom, options="{}"))
        Ventilation.objects.create(famille=famille, reglement=reglement, prestation=prestation, montant=50)
        dossiers[nom] = {"individu": individu, "prestation": prestation, "facture": facture, "reglement": reglement}
    return famille, dossiers


@pytest.mark.django_db
class TestFamillePartagee:
    """Rule: a family enrolled in several structures has a shared record (members, medical information), but a
    director only sees the enrolments, prestations, invoices, payments and messages of his structures."""

    @pytest.mark.parametrize("name", ["individu_resume", "individu_identite", "individu_medical_liste"])
    def test_fiche_du_frere_inscrit_ailleurs_accessible(self, directeur_client, famille_partagee, name):
        famille, dossiers = famille_partagee
        url = reverse(name, args=[famille.pk, dossiers["ailleurs"]["individu"].pk])
        assert directeur_client.get(url).status_code == 200

    def test_solde_limite_a_mes_structures(self, directeur_client, famille_partagee):
        famille, dossiers = famille_partagee
        response = directeur_client.get(reverse("famille_resume", args=[famille.pk]))
        assert response.context["liste_prestations_solde"] == [dossiers["ici"]["prestation"]]

    @pytest.mark.parametrize("objet", ["prestation", "facture", "reglement"])
    def test_mes_donnees_listees(self, directeur_client, famille_partagee, objet):
        famille, dossiers = famille_partagee
        page = directeur_client.get(reverse("famille_%ss_liste" % objet, args=[famille.pk]))
        assert dossiers["ici"][objet] in page.context["view"].get_queryset()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "À CONFIRMER: the lists of the family file show the prestations (without their buttons), invoices and "
        "payments of every structure."
    ))
    @pytest.mark.parametrize("objet", ["prestation", "facture", "reglement"])
    def test_donnees_d_une_autre_structure_masquees(self, directeur_client, famille_partagee, objet):
        famille, dossiers = famille_partagee
        page = directeur_client.get(reverse("famille_%ss_liste" % objet, args=[famille.pk]))
        assert dossiers["ailleurs"][objet] not in page.context["view"].get_queryset()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the buttons are hidden for another structure's "
        "prestation, but the edit pages of prestations, invoices and payments open by their URL."
    ))
    @pytest.mark.parametrize("objet", ["prestation", "facture", "reglement"])
    def test_modifier_les_donnees_d_une_autre_structure_interdit(self, directeur_client, famille_partagee, objet):
        famille, dossiers = famille_partagee
        Payeur.objects.create(pk=3, famille=famille, nom="Payeur")  # id hard-coded in the payment form
        url = reverse("famille_%ss_modifier" % objet, args=[famille.pk, dossiers["ailleurs"][objet].pk])
        assert directeur_client.get(url).status_code in (403, 404)

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "À CONFIRMER: the summary of the family lists the current enrolments of every structure."
    ))
    def test_inscriptions_du_resume_limitees_a_mes_structures(self, directeur_client, famille_partagee):
        famille, dossiers = famille_partagee
        response = directeur_client.get(reverse("famille_resume", args=[famille.pk]))
        assert set(response.context["inscriptions_actuelles"]) == {dossiers["ici"]["individu"].pk}

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "À CONFIRMER: the Inscriptions tab of a child lists the enrolments of every structure (without buttons)."
    ))
    def test_inscriptions_du_frere_masquees(self, directeur_client, famille_partagee):
        famille, dossiers = famille_partagee
        url = reverse("individu_inscriptions_liste", args=[famille.pk, dossiers["ailleurs"]["individu"].pk])
        assert not directeur_client.get(url).context["view"].get_queryset().exists()


@pytest.mark.django_db
class TestRechercheGlobale:
    def _rechercher(self, user, texte):
        """Results of the header search (the page itself redirects when there is a single result)."""
        vue = View()
        vue.setup(RequestFactory().get("/", {"champ_recherche": texte}))
        vue.request.user = user
        return vue.Get_resultats()

    def test_ma_famille(self, directeur, famille_bureau):
        famille, _t, enfant = famille_bureau
        assert enfant.pk in {r.individu_id for r in self._rechercher(directeur, enfant.nom)["rattachements"]}

    def test_famille_d_une_autre_structure_introuvable(self, directeur, famille_autre_structure):
        _f, enfant = famille_autre_structure
        assert not self._rechercher(directeur, enfant.nom)["rattachements"]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG (directors are limited to their structures): the search filters the individuals but not the payers "
        "nor the collaborateurs, so another structure's family is found by the name of its payer."
    ))
    def test_payeur_d_une_autre_structure_introuvable(self, directeur, famille_autre_structure):
        Payeur.objects.create(famille=famille_autre_structure[0], nom="Confidentiel")
        assert not self._rechercher(directeur, "Confidentiel")["payeurs"]
