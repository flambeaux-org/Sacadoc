"""Menu Outils of the bureau (except the email editor, see test_bureau_outils_emails.py).

Covers: notes and tâches (visibility: me / a structure / everybody), contacts, traitements (assistant
sanitaire), historique, utilisateurs bloqués, the portail messages of the director's structures,
calendrier annuel, correcteur d'anomalies, procédures, statistiques (bureau and portail), sauvegarde and
the maintenance pages.
"""

import datetime
import json

import pytest
from core.models import (
    Activite,
    Consommation,
    Contact,
    Famille,
    Ferie,
    Historique,
    Individu,
    Note,
    PortailMessage,
    Tache,
    Traitement,
    Unite,
    Vacance,
)
from django.urls import reverse
from outils.views import correcteur
from tests.bureau.conftest import AJAX, build_form_data
from tests.unit.factories import (
    ActiviteFactory,
    FamilleFactory,
    IndividuFactory,
    InscriptionFactory,
    PortailMessageFactory,
    StructureFactory,
    UtilisateurFactory,
    create_famille_complete,
)

# Droits absents des groupes de directeurs : ces pages ne s'ouvrent en production que pour un superutilisateur
pytestmark = pytest.mark.droits(
    "calendrier_annuel", "correcteur", "editeur_sms", "historique",
    "liste_conso_sans_presta", "notes_versions", "procedures", "sauvegarde_creer",
    "statistiques", "statistiques_portail", "update",
)


def _rows(client, name, *args, **kwargs):
    response = client.get(reverse(name, args=args, kwargs=kwargs), {"draw": 1, "start": 0, "length": 100}, **AJAX)
    assert response.status_code == 200
    return response.json()["data"]


def _ids(rows):
    return {int(row["DT_RowId"]) for row in rows}


def _post(client, url, **overrides):
    """POST the form of `url` filled with its own initial values, then `overrides`."""
    form = client.get(url).context["form"]
    return client.post(url, build_form_data(form, **overrides))


@pytest.fixture
def voisine(db):
    """A structure the director does not belong to."""
    return StructureFactory(nom="Structure voisine")


# ---------------------------------------------------------------------------
# Notes et tâches : same publication rules
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestNotes:
    def test_creer_une_note_pour_moi(self, directeur_client, directeur):
        response = _post(directeur_client, reverse("notes_ajouter"), texte="Appeler la mairie", acces="moi",
                         date_parution="2026-05-01", priorite="HAUTE", type="INSTANTANE")
        assert response.status_code == 302
        note = Note.objects.get()
        assert (note.texte, note.utilisateur, note.structure, note.priorite) == ("Appeler la mairie", directeur, None, "HAUTE")
        assert note.date_parution == datetime.date(2026, 5, 1)

    def test_note_pour_une_structure(self, directeur_client, structure):
        _post(directeur_client, reverse("notes_ajouter"), texte="Pour tous", acces="structure", structure=structure.pk,
              date_parution="2026-05-01", type="INSTANTANE")
        note = Note.objects.get()
        assert (note.utilisateur, note.structure) == (None, structure)

    def test_note_pour_tous(self, directeur_client, structure):
        _post(directeur_client, reverse("notes_ajouter"), texte="Annonce", acces="tous", structure=structure.pk,
              date_parution="2026-05-01", type="INSTANTANE")
        note = Note.objects.get()
        assert (note.utilisateur, note.structure) == (None, None)  # the structure is dropped when published to everybody

    def test_structure_obligatoire_si_acces_structure(self, directeur_client):
        response = _post(directeur_client, reverse("notes_ajouter"), texte="x", acces="structure", structure="",
                         date_parution="2026-05-01", type="INSTANTANE")
        assert response.status_code == 200
        assert "Vous devez sélectionner une structure" in str(response.context["form"].non_field_errors())
        assert not Note.objects.exists()

    @pytest.mark.xfail(strict=True, raises=KeyError,
                       reason="BUG: outils/forms/notes.py:clean lit cleaned_data['acces'] même si le champ est invalide : "
                              "erreur 500 au lieu d'un message de validation")
    def test_acces_obligatoire(self, directeur_client):
        response = _post(directeur_client, reverse("notes_ajouter"), texte="x", acces="", date_parution="2026-05-01", type="INSTANTANE")
        assert response.status_code == 200
        assert "acces" in response.context["form"].errors
        assert not Note.objects.exists()

    def test_texte_obligatoire(self, directeur_client):
        response = _post(directeur_client, reverse("notes_ajouter"), texte="", acces="moi", date_parution="2026-05-01", type="INSTANTANE")
        assert "texte" in response.context["form"].errors

    def test_liste_visibilite(self, directeur_client, directeur, structure, voisine):
        today = datetime.date.today()
        mienne = Note.objects.create(texte="Perso", utilisateur=directeur, date_parution=today)
        structure_ok = Note.objects.create(texte="Ma structure", structure=structure, date_parution=today)
        tous = Note.objects.create(texte="Tous", date_parution=today)
        Note.objects.create(texte="Collègue", utilisateur=UtilisateurFactory(username="collegue"), date_parution=today)
        Note.objects.create(texte="Voisine", structure=voisine, date_parution=today)
        assert _ids(_rows(directeur_client, "notes_liste")) == {mienne.pk, structure_ok.pk, tous.pk}

    def test_modifier_une_note(self, directeur_client, directeur):
        note = Note.objects.create(texte="Avant", utilisateur=directeur, date_parution=datetime.date(2026, 5, 1))
        form = directeur_client.get(reverse("notes_modifier", args=[note.pk])).context["form"]
        assert form.fields["acces"].initial == "moi"
        response = directeur_client.post(reverse("notes_modifier", args=[note.pk]), build_form_data(form, texte="Après", acces="tous"))
        assert response.status_code == 302
        note.refresh_from_db()
        assert (note.texte, note.utilisateur) == ("Après", None)

    def test_supprimer_une_note(self, directeur_client, directeur):
        note = Note.objects.create(texte="x", utilisateur=directeur, date_parution=datetime.date(2026, 5, 1))
        assert directeur_client.post(reverse("notes_supprimer", args=[note.pk])).status_code == 302
        assert not Note.objects.exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/notes.py:Modifier/Supprimer ne filtrent pas comme la liste, la note personnelle "
                              "d'un autre utilisateur est modifiable/supprimable par son id")
    def test_note_perso_d_un_autre_utilisateur_non_supprimable(self, directeur_client):
        note = Note.objects.create(texte="Privée", utilisateur=UtilisateurFactory(username="collegue"), date_parution=datetime.date(2026, 5, 1))
        directeur_client.post(reverse("notes_supprimer", args=[note.pk]))
        assert Note.objects.filter(pk=note.pk).exists()


@pytest.mark.django_db
class TestTaches:
    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/forms/taches.py ne rend pas le champ structure facultatif (contrairement aux notes) alors que la page le "
                              "masque : un directeur ne peut pas enregistrer une tâche pour lui-même ou pour tous")
    def test_creer_une_tache(self, directeur_client, directeur):
        response = _post(directeur_client, reverse("taches_ajouter"), titre="Commander les goûters", date="2026-06-01", acces="moi")
        assert response.status_code == 302
        tache = Tache.objects.get()
        assert (tache.titre, tache.utilisateur, tache.date, tache.fait) == ("Commander les goûters", directeur, datetime.date(2026, 6, 1), False)

    def test_creer_une_tache_pour_ma_structure(self, directeur_client, structure):
        response = _post(directeur_client, reverse("taches_ajouter"), titre="Ranger", date="2026-06-01", acces="structure", structure=structure.pk)
        assert response.status_code == 302
        assert (Tache.objects.get().structure, Tache.objects.get().utilisateur) == (structure, None)

    @pytest.mark.xfail(strict=True, raises=KeyError,
                       reason="BUG: outils/forms/taches.py:clean lit cleaned_data['structure'], absent quand le champ obligatoire est vide : "
                              "erreur 500 au lieu d'un message de validation")
    def test_structure_obligatoire(self, directeur_client):
        response = _post(directeur_client, reverse("taches_ajouter"), titre="x", date="2026-06-01", acces="structure", structure="")
        assert response.status_code == 200 and not Tache.objects.exists()

    def test_liste_visibilite(self, directeur_client, directeur, structure, voisine):
        today = datetime.date.today()
        visibles = {Tache.objects.create(titre="Perso", date=today, utilisateur=directeur).pk,
                    Tache.objects.create(titre="Structure", date=today, structure=structure).pk,
                    Tache.objects.create(titre="Tous", date=today).pk}
        Tache.objects.create(titre="Voisine", date=today, structure=voisine)
        Tache.objects.create(titre="Collègue", date=today, utilisateur=UtilisateurFactory(username="collegue"))
        assert _ids(_rows(directeur_client, "taches_liste")) == visibles

    def test_modifier_et_supprimer(self, directeur_client, structure):
        tache = Tache.objects.create(titre="Avant", date=datetime.date(2026, 6, 1), structure=structure)
        _post(directeur_client, reverse("taches_modifier", args=[tache.pk]), titre="Après", acces="structure", structure=structure.pk)
        tache.refresh_from_db()
        assert tache.titre == "Après"
        directeur_client.post(reverse("taches_supprimer", args=[tache.pk]))
        assert not Tache.objects.exists()


# ---------------------------------------------------------------------------
# Contacts, traitements
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestContacts:
    def test_cycle_de_vie(self, directeur_client):
        response = _post(directeur_client, reverse("contacts_ajouter"), nom="DUPONT", prenom="Jeanne", mail="jeanne@test.org")
        assert response.status_code == 302
        contact = Contact.objects.get()
        assert (contact.nom, contact.prenom, contact.mail) == ("DUPONT", "Jeanne", "jeanne@test.org")
        rows = _rows(directeur_client, "contacts_liste")
        assert _ids(rows) == {contact.pk} and "jeanne@test.org" in json.dumps(rows)
        _post(directeur_client, reverse("contacts_modifier", args=[contact.pk]), nom="MARTIN")
        contact.refresh_from_db()
        assert contact.nom == "MARTIN"
        directeur_client.post(reverse("contacts_supprimer", args=[contact.pk]))
        assert not Contact.objects.exists()

    def test_nom_obligatoire(self, directeur_client):
        response = _post(directeur_client, reverse("contacts_ajouter"), nom="", prenom="Jeanne")
        assert "nom" in response.context["form"].errors
        assert not Contact.objects.exists()


@pytest.mark.django_db
class TestTraitements:
    @pytest.fixture
    def inscrit(self, famille_bureau, activite):
        return famille_bureau[2]

    def test_formulaire_limite_a_mes_activites_et_individus(self, directeur_client, activite, inscrit, voisine):
        ActiviteFactory(structure=voisine, nom="Activité voisine")
        inconnu = IndividuFactory(nom="Inconnu")
        fields = directeur_client.get(reverse("traitement_ajouter")).context["form"].fields
        assert list(fields["activite"].queryset) == [activite]
        assert list(fields["individu"].queryset) == [inscrit]
        assert inconnu not in fields["individu"].queryset

    def test_enregistrer_un_traitement(self, directeur_client, directeur, activite, inscrit):
        response = directeur_client.post(reverse("traitement_ajouter"), {
            "date": "2026-07-10", "individu": inscrit.pk, "activite": activite.pk, "titre": "Pansement",
            "Description": "Genou gauche", "typemaladie": "Chute", "auteur": directeur.pk})
        assert response.status_code == 302, getattr(response, "context", None) and response.context["form"].errors
        traitement = Traitement.objects.get()
        assert (traitement.titre, traitement.individu, traitement.activite, traitement.auteur) == ("Pansement", inscrit, activite, directeur)

    def test_activite_d_une_autre_structure_refusee(self, directeur_client, directeur, inscrit, voisine):
        autre = ActiviteFactory(structure=voisine)
        response = directeur_client.post(reverse("traitement_ajouter"), {
            "date": "2026-07-10", "individu": inscrit.pk, "activite": autre.pk, "titre": "x", "Description": "x", "typemaladie": "x", "auteur": directeur.pk})
        assert response.status_code == 200 and "activite" in response.context["form"].errors
        assert not Traitement.objects.exists()

    def test_liste_limitee_a_mes_activites(self, directeur_client, directeur, activite, inscrit, voisine):
        mien = Traitement.objects.create(auteur=directeur, individu=inscrit, date=datetime.date(2026, 7, 10), titre="Mien", Description="d", typemaladie="m", activite=activite)
        Traitement.objects.create(auteur=directeur, individu=inscrit, date=datetime.date(2026, 7, 10), titre="Voisin", Description="d", typemaladie="m",
                                  activite=ActiviteFactory(structure=voisine))
        assert _ids(_rows(directeur_client, "traitement_liste")) == {mien.pk}


# ---------------------------------------------------------------------------
# Historique, utilisateurs bloqués
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestHistorique:
    def _historique(self, **kwargs):
        return Historique.objects.create(**kwargs)

    def test_actions_de_ma_structure_et_des_familles(self, directeur_client, directeur, famille_bureau, voisine):
        famille, _t, _e = famille_bureau
        mien = self._historique(utilisateur=directeur, titre="Action directeur")
        portail = self._historique(utilisateur=famille.utilisateur, titre="Connexion au portail", famille=famille)
        collegue_voisin = UtilisateurFactory(username="voisin")
        collegue_voisin.structures.add(voisine)
        self._historique(utilisateur=collegue_voisin, titre="Action d'une autre structure")
        assert _ids(_rows(directeur_client, "historique")) == {mien.pk, portail.pk}

    def test_dix_derniers_jours_par_defaut(self, directeur_client, directeur):
        recent = self._historique(utilisateur=directeur, titre="Récente")
        ancienne = self._historique(utilisateur=directeur, titre="Ancienne")
        Historique.objects.filter(pk=ancienne.pk).update(horodatage=datetime.datetime.now() - datetime.timedelta(days=30))
        assert _ids(_rows(directeur_client, "historique")) == {recent.pk}
        assert directeur_client.get(reverse("historique")).context["afficher_dernier_mois"] is True

    def test_tout_l_historique_si_option_decochee(self, directeur_client, directeur):
        from core.utils import utils_parametres

        ancienne = self._historique(utilisateur=directeur, titre="Ancienne")
        Historique.objects.filter(pk=ancienne.pk).update(horodatage=datetime.datetime.now() - datetime.timedelta(days=30))
        utils_parametres.Set(nom="afficher_dernier_mois", categorie="historique", utilisateur=directeur, valeur=False)
        assert _ids(_rows(directeur_client, "historique")) == {ancienne.pk}

    def test_une_action_est_historisee_par_les_ecrans(self, directeur_client, directeur):
        """Creating a contact leaves a trace in the history, visible on the page."""
        _post(directeur_client, reverse("contacts_ajouter"), nom="DUPONT", prenom="Jeanne")
        action = Historique.objects.get(utilisateur=directeur)
        assert "contact" in action.titre.lower()
        assert action.pk in _ids(_rows(directeur_client, "historique"))


@pytest.mark.droits("utilisateurs_bloques_liste")
@pytest.mark.django_db
class TestUtilisateursBloques:
    def test_liste_et_deblocage(self, directeur_client):
        from axes.models import AccessAttempt

        tentative = AccessAttempt.objects.create(username="intrus", ip_address="10.0.0.1", user_agent="x", failures_since_start=5,
                                                 get_data="", post_data="", http_accept="", path_info="/")
        autre = AccessAttempt.objects.create(username="autre", ip_address="10.0.0.2", user_agent="x", failures_since_start=3,
                                             get_data="", post_data="", http_accept="", path_info="/")
        rows = _rows(directeur_client, "utilisateurs_bloques_liste")
        assert _ids(rows) == {tentative.pk, autre.pk}
        assert "intrus" in json.dumps(rows)
        directeur_client.post(reverse("utilisateurs_bloques_supprimer", args=[tentative.pk]))
        assert list(AccessAttempt.objects.all()) == [autre]
        directeur_client.post(reverse("utilisateurs_bloques_supprimer_plusieurs", args=[str(autre.pk)]))
        assert not AccessAttempt.objects.exists()


# ---------------------------------------------------------------------------
# Messages du portail
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestMessagesPortail:
    def test_liste_limitee_a_mes_structures(self, directeur_client, structure, voisine, famille_bureau):
        famille, _t, _e = famille_bureau
        mien = PortailMessageFactory(famille=famille, structure=structure, texte="<p>Bonjour la structure</p>")
        PortailMessageFactory(famille=famille, structure=voisine, texte="Pour la voisine")
        rows = _rows(directeur_client, "messages_portail_liste")
        assert _ids(rows) == {mien.pk}
        assert "Bonjour la structure" in json.dumps(rows) and "<p>" not in rows[0]["5"]  # tags stripped
        assert "Non lu" in rows[0]["7"]

    def test_marquer_lu_et_non_lu(self, directeur_client, structure, famille_bureau):
        message = PortailMessageFactory(famille=famille_bureau[0], structure=structure)
        directeur_client.post(reverse("ajax_message_marquer_lu"), {"idmessage": message.pk, "etat": "true"}, **AJAX)
        message.refresh_from_db()
        assert message.date_lecture is not None
        directeur_client.post(reverse("ajax_message_marquer_lu"), {"idmessage": message.pk, "etat": "false"}, **AJAX)
        message.refresh_from_db()
        assert message.date_lecture is None

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/messagerie_portail.py:Marquer_lu modifie n'importe quel message par son id, "
                              "y compris ceux d'une autre structure")
    def test_marquer_lu_message_d_une_autre_structure(self, directeur_client, voisine, famille_bureau):
        message = PortailMessageFactory(famille=famille_bureau[0], structure=voisine)
        directeur_client.post(reverse("ajax_message_marquer_lu"), {"idmessage": message.pk, "etat": "true"}, **AJAX)
        message.refresh_from_db()
        assert message.date_lecture is None

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/messages_portail.py:Get_date_lecture formate les minutes avec %m (mois) : "
                              "10h45 en mars s'affiche 10:03")
    def test_heure_de_lecture_affichee(self, directeur_client, structure, famille_bureau):
        message = PortailMessageFactory(famille=famille_bureau[0], structure=structure)
        PortailMessage.objects.filter(pk=message.pk).update(date_lecture=datetime.datetime(2026, 3, 2, 10, 45))
        assert "02/03/2026 10:45" in _rows(directeur_client, "messages_portail_liste")[0]["7"]

    def test_supprimer_un_message(self, directeur_client, structure, famille_bureau):
        message = PortailMessageFactory(famille=famille_bureau[0], structure=structure)
        directeur_client.post(reverse("messages_portail_supprimer", args=[message.pk]))
        assert not PortailMessage.objects.exists()

    def test_envoyer_un_message_a_une_famille(self, directeur_client, directeur, structure, famille_bureau, monkeypatch):
        from outils.views import messagerie_portail

        notifications = []
        monkeypatch.setattr(messagerie_portail, "Envoi_notification_message", lambda **kw: notifications.append(kw))
        famille, _t, _e = famille_bureau
        url = reverse("messagerie_portail", kwargs={"idstructure": structure.pk, "idfamille": famille.pk})
        page = directeur_client.get(url)
        assert page.status_code == 200
        assert famille in page.context["toutes_les_familles"]
        response = directeur_client.post(url, {"texte": "Bonjour, le dossier est complet", "famille": famille.pk, "structure": structure.pk,
                                               "utilisateur": directeur.pk})
        assert response.status_code == 302, getattr(response, "context", None) and response.context["form"].errors
        message = PortailMessage.objects.get()
        assert (message.famille, message.structure, message.utilisateur) == (famille, structure, directeur)
        assert [n["famille"] for n in notifications] == [famille]

    def test_message_au_nom_d_une_autre_structure(self, directeur_client, directeur, voisine, famille_bureau, monkeypatch):
        from outils.views import messagerie_portail

        monkeypatch.setattr(messagerie_portail, "Envoi_notification_message", lambda **kw: None)
        famille, _t, _e = famille_bureau
        url = reverse("messagerie_portail", kwargs={"idstructure": voisine.pk, "idfamille": famille.pk})
        directeur_client.post(url, {"texte": "Usurpation", "famille": famille.pk, "structure": voisine.pk, "utilisateur": directeur.pk})
        assert not PortailMessage.objects.exists()

    def test_conversation_marque_les_messages_lus(self, directeur_client, structure, famille_bureau):
        famille, _t, _e = famille_bureau
        message = PortailMessageFactory(famille=famille, structure=structure)
        page = directeur_client.get(reverse("messagerie_portail", kwargs={"idstructure": structure.pk, "idfamille": famille.pk}))
        assert message in page.context["liste_messages_discussion"]


# ---------------------------------------------------------------------------
# Calendrier annuel
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCalendrierAnnuel:
    def test_vacances_et_feries_de_l_annee(self, directeur_client):
        Vacance.objects.create(nom="Noël", annee=2026, date_debut=datetime.date(2026, 12, 19), date_fin=datetime.date(2027, 1, 3))
        Vacance.objects.create(nom="Eté", annee=2025, date_debut=datetime.date(2025, 7, 5), date_fin=datetime.date(2025, 9, 1))
        Ferie.objects.create(type="fixe", nom="Noël", jour=25, mois=12, annee=0)
        Ferie.objects.create(type="variable", nom="Lundi de Pâques", jour=6, mois=4, annee=2026)
        Ferie.objects.create(type="variable", nom="Lundi de Pâques", jour=21, mois=4, annee=2025)
        response = directeur_client.post(reverse("ajax_get_calendrier_annuel"), {"annee": 2026}, **AJAX)
        events = response.json()
        assert {"debut": [2026, 11, 19], "fin": [2027, 0, 3], "color": "#faffc9"} in events  # months are 0-based for the JS calendar
        feries = {tuple(e["debut"]) for e in events if e["color"] == "#eaeaea"}
        assert feries == {(2026, 11, 25), (2026, 3, 6)}
        assert len(events) == 3

    def test_requete_ajax_obligatoire(self, directeur_client):
        assert directeur_client.post(reverse("ajax_get_calendrier_annuel"), {"annee": 2026}).status_code == 400

    def test_page(self, directeur_client):
        assert directeur_client.get(reverse("calendrier_annuel")).status_code == 200


# ---------------------------------------------------------------------------
# Correcteur d'anomalies
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestCorrecteur:
    @pytest.fixture
    def doublon(self, famille_bureau, activite):
        famille, _t, enfant = famille_bureau
        inscription = enfant.inscription_set.get()
        unite = Unite.objects.create(activite=activite, ordre=1, nom="Journée", abrege="J", type="Unitaire")
        groupe = inscription.groupe
        jour = datetime.date.today() - datetime.timedelta(days=2)
        for _ in range(2):
            Consommation.objects.create(individu=enfant, inscription=inscription, activite=activite, date=jour, unite=unite, groupe=groupe,
                                        etat="present", quantite=1)
        return enfant, jour

    def test_detecte_les_doublons_de_consommations(self, directeur_client, doublon):
        enfant, jour = doublon
        data = correcteur.Get_anomalies()
        (titre, anomalies), = [(t, a) for t, a in data.items() if t.startswith("Doublons de consommations")]
        assert titre == "Doublons de consommations (1)"
        assert enfant.nom in anomalies[0].label and "2 doublons" in anomalies[0].label
        assert directeur_client.get(reverse("correcteur")).status_code == 200

    def test_corrige_les_doublons(self, directeur_client, doublon):
        enfant, jour = doublon
        anomalie = correcteur.Get_anomalies()
        pk = next(a.pk for t, liste in anomalie.items() for a in liste if a.idcategorie == "doublons_consommations")
        response = directeur_client.post(reverse("correcteur"), {"anomalies": [pk]})
        assert response.status_code == 302
        assert Consommation.objects.filter(individu=enfant, date=jour).count() == 1

    def test_anomalie_hors_fenetre_ignoree(self, directeur_client, doublon, settings):
        enfant, jour = doublon
        Consommation.objects.filter(individu=enfant).update(date=datetime.date.today() - datetime.timedelta(days=settings.CORRECTEUR_JOURS_RETROACTION + 5))
        assert correcteur.Get_anomalies()["Doublons de consommations (0)"] == []

    def test_anomalie_pk_aller_retour(self):
        anomalie = correcteur.Anomalie(idcategorie="doublons_prestations", idfamille=3, idindividu=4, idactivite=5,
                                       date_min=datetime.date(2026, 1, 2), date_max=datetime.date(2026, 1, 3))
        relue = correcteur.Anomalie(importation=anomalie.pk)
        assert (relue.idcategorie, relue.idfamille, relue.idindividu, relue.idactivite, relue.date_min, relue.date_max) == \
               ("doublons_prestations", 3, 4, 5, datetime.date(2026, 1, 2), datetime.date(2026, 1, 3))

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/correcteur.py:Get_anomalies ne filtre pas par structure, "
                              "les anomalies des autres structures sont listées (et corrigeables)")
    def test_anomalies_des_autres_structures_masquees(self, directeur_client, voisine):

        activite = ActiviteFactory(structure=voisine)
        _u, famille, ratt = create_famille_complete(username="famille_voisine")
        enfant = ratt[1].individu
        inscription = InscriptionFactory(famille=famille, individu=enfant, activite=activite)
        unite = Unite.objects.create(activite=activite, ordre=1, nom="Journée", abrege="J", type="Unitaire")
        jour = datetime.date.today() - datetime.timedelta(days=1)
        for _ in range(2):
            Consommation.objects.create(individu=enfant, inscription=inscription, activite=activite, date=jour, unite=unite,
                                        groupe=inscription.groupe, etat="present", quantite=1)
        assert "Doublons de consommations (0)" in correcteur.Get_anomalies()


# ---------------------------------------------------------------------------
# Procédures
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestProcedures:
    def test_page(self, directeur_client):
        assert directeur_client.get(reverse("procedures")).status_code == 200

    def test_procedure_inconnue(self, directeur_client, structure):
        response = directeur_client.post(reverse("procedures"), {"commande": "N_EXISTE_PAS", "structure": structure.pk})
        assert response.status_code == 200
        assert "n'a pas été trouvé" in response.context["resultat"]

    def test_procedure_exemple_recoit_ses_arguments(self, directeur_client, activite, structure):
        response = directeur_client.post(reverse("procedures"), {"commande": "exemple un deux", "activite": activite.pk, "structure": structure.pk})
        assert response.status_code == 200
        assert response.context["resultat"] is not None
        assert "n'a pas été trouvé" not in str(response.context["resultat"])

    def test_activite_d_une_autre_structure_refusee(self, directeur_client, voisine, structure):
        autre = ActiviteFactory(structure=voisine)
        response = directeur_client.post(reverse("procedures"), {"commande": "exemple", "activite": autre.pk, "structure": structure.pk})
        assert "resultat" not in response.context


# ---------------------------------------------------------------------------
# Statistiques
# ---------------------------------------------------------------------------

def _stats(client, rubrique, activites, **extra):
    data = {"rubrique": rubrique, "choix_activites": "activites", "liste_activites": [a.pk for a in activites], "donnees": "INSCRITS"}
    data.update(extra)
    response = client.post(reverse("statistiques"), data)
    assert response.status_code == 200
    return response


def _textes(response):
    return [e.texte for e in response.context["data"] if e.categorie == "texte"]


def _tableau(response, titre):
    return next(e for e in response.context["data"] if e.categorie == "tableau" and e.titre == titre)


@pytest.mark.django_db
class TestStatistiques:
    def test_page(self, directeur_client):
        assert directeur_client.get(reverse("statistiques")).status_code == 200

    def test_nombre_d_individus_inscrits(self, directeur_client, famille_bureau, activite):
        response = _stats(directeur_client, "individus_nombre", [activite])
        assert _textes(response) == ["1 individus inscrits."]
        assert _tableau(response, "Répartition du nombre d'individus par activité").lignes == [("Centre de loisirs", 1)]

    def test_genre(self, directeur_client, famille_bureau, activite):
        _f, _t, enfant = famille_bureau
        Individu.objects.filter(pk=enfant.pk).update(civilite=1)
        response = _stats(directeur_client, "individus_genre", [activite])
        assert _tableau(response, "Répartition par genre").lignes == [("Garçons", 1), ("Filles", 0)]

    def test_age(self, directeur_client, famille_bureau, activite):
        response = _stats(directeur_client, "individus_age", [activite])
        annees = _tableau(response, "Répartition par année de naissance").lignes
        assert annees == [(2015, 1)]

    def test_coordonnees_villes(self, directeur_client, famille_bureau, activite):
        _f, _t, enfant = famille_bureau
        Individu.objects.filter(pk=enfant.pk).update(ville_resid="Lyon")
        response = _stats(directeur_client, "individus_coordonnees", [activite])
        assert _tableau(response, "Répartition des individus par ville de résidence").lignes == [("Lyon", 1)]

    def test_familles(self, directeur_client, famille_bureau, activite):
        response = _stats(directeur_client, "familles_nombre", [activite])
        assert _textes(response) == ["1 familles dont au moins un membre est inscrit."]

    def test_presents_sur_une_annee(self, directeur_client, famille_bureau, activite):

        _f, _t, enfant = famille_bureau
        inscription = enfant.inscription_set.get()
        unite = Unite.objects.create(activite=activite, ordre=1, nom="Journée", abrege="J", type="Unitaire")
        Consommation.objects.create(individu=enfant, inscription=inscription, activite=activite, date=datetime.date(2026, 3, 3), unite=unite,
                                    groupe=inscription.groupe, etat="present", quantite=1)
        present = _stats(directeur_client, "individus_nombre", [activite], donnees="ANNEE", annee=2026, etats=["present"])
        absent = _stats(directeur_client, "individus_nombre", [activite], donnees="ANNEE", annee=2025, etats=["present"])
        assert _textes(present) == ["1 individus présents."]
        assert _textes(absent) == ["0 individus présents."]

    def test_formulaire_invalide(self, directeur_client):
        response = directeur_client.post(reverse("statistiques"), {"rubrique": "individus_nombre", "donnees": "INSCRITS"})
        assert response.status_code == 200
        assert "activites" in response.context["form_parametres"].errors

    def test_vacances_non_parametrees(self, directeur_client, activite):
        response = directeur_client.post(reverse("statistiques"), {
            "rubrique": "individus_nombre", "choix_activites": "activites", "liste_activites": [activite.pk],
            "donnees": "VACANCES", "vacances": "Noël", "annee": 2026})
        assert "vacances" in response.context["form_parametres"].errors

    @pytest.mark.xfail(strict=True, raises=AssertionError,
                       reason="BUG: outils/views/statistiques.py:Get_data fait confiance aux ids d'activités postés, "
                              "les statistiques d'une activité d'une autre structure sont calculées")
    def test_activite_d_une_autre_structure(self, directeur_client, voisine):
        autre = ActiviteFactory(structure=voisine)
        _u, famille, ratt = create_famille_complete(username="famille_voisine")
        InscriptionFactory(famille=famille, individu=ratt[1].individu, activite=autre)
        response = _stats(directeur_client, "individus_nombre", [autre])
        assert _textes(response) == ["0 individus inscrits."]


@pytest.mark.django_db
class TestStatistiquesPortail:
    def _post(self, client, rubrique, **extra):
        data = {"rubrique": rubrique, "type_periode": "ANNEE", "annee": 2026}
        data.update(extra)
        return client.post(reverse("statistiques_portail"), data)

    def test_page(self, directeur_client):
        assert directeur_client.get(reverse("statistiques_portail")).status_code == 200

    def test_connexions(self, directeur_client, famille_bureau):
        famille, _t, _e = famille_bureau
        for jour in (datetime.datetime(2026, 3, 2, 9, 0), datetime.datetime(2026, 3, 2, 14, 0), datetime.datetime(2025, 3, 2, 9, 0)):
            action = Historique.objects.create(utilisateur=famille.utilisateur, titre="Connexion au portail", famille=famille)
            Historique.objects.filter(pk=action.pk).update(horodatage=jour)
        response = self._post(directeur_client, "connexions")
        assert response.status_code == 200, response.context["form_parametres"].errors
        data = response.context["data"]
        assert data[0].texte == "2 connexions sur la période."
        par_heure = next(e for e in data if getattr(e, "titre", None) == "Nombre de connexions par heure")
        assert par_heure.valeurs[9] == 1 and par_heure.valeurs[14] == 1 and sum(par_heure.valeurs) == 2

    def test_renseignements_modifies(self, directeur_client, famille_bureau):
        famille, _t, _e = famille_bureau
        action = Historique.objects.create(utilisateur=famille.utilisateur, titre="Modification des coordonnées", portail=True)
        Historique.objects.filter(pk=action.pk).update(horodatage=datetime.datetime(2026, 3, 2, 9, 0))
        response = self._post(directeur_client, "renseignements")
        assert response.context["data"][0].texte == "1 renseignements modifiés sur la période."

    def test_reservations(self, directeur_client, famille_bureau):
        famille, _t, _e = famille_bureau
        action = Historique.objects.create(utilisateur=famille.utilisateur, titre="Ajout d'une consommation")
        Historique.objects.filter(pk=action.pk).update(horodatage=datetime.datetime(2026, 3, 2, 9, 0))
        response = self._post(directeur_client, "reservations")
        ajouts = next(e for e in response.context["data"] if getattr(e, "titre", None) == "Nombre ajouts de consommations par date")
        assert ajouts.valeurs == [1] and ajouts.labels == ["2026-03-02"]


# ---------------------------------------------------------------------------
# Consommations sans prestation, sauvegarde, maintenance
# ---------------------------------------------------------------------------

@pytest.mark.django_db
class TestConsoSansPrestation:
    @pytest.fixture
    def conso(self, famille_bureau, activite):

        _f, _t, enfant = famille_bureau
        inscription = enfant.inscription_set.get()
        unite = Unite.objects.create(activite=activite, ordre=1, nom="Journée", abrege="J", type="Unitaire")
        return lambda etat: Consommation.objects.create(
            individu=enfant, inscription=inscription, activite=activite, date=datetime.date(2026, 3, 3), unite=unite,
            groupe=inscription.groupe, etat=etat, quantite=1)

    def test_liste(self, directeur_client, conso):
        reservee = conso("reservation")
        assert _ids(_rows(directeur_client, "liste_conso_sans_presta")) == {reservee.pk}

    def test_supprimer_une_reservation(self, directeur_client, conso):
        reservee = conso("reservation")
        url = reverse("liste_conso_sans_presta_supprimer_plusieurs", args=[str(reservee.pk)])
        assert directeur_client.get(url).status_code == 200
        assert directeur_client.post(url).status_code == 302
        assert not Consommation.objects.filter(pk=reservee.pk).exists()

    def test_conso_presente_protegee(self, directeur_client, conso):
        presente = conso("present")
        url = reverse("liste_conso_sans_presta_supprimer_plusieurs", args=[str(presente.pk)])
        assert any("present" in e for e in directeur_client.get(url).context["erreurs_protection"])


@pytest.mark.django_db
class TestSauvegardeEtMaintenance:
    def test_page_sauvegarde(self, directeur_client, monkeypatch):
        from outils.views import sauvegarde_creer

        class Stockage:
            def list_backups(self, content_type=None):
                return ["default-host-2026-03-02-101500.dump"] if content_type == "db" else []

        monkeypatch.setattr(sauvegarde_creer, "get_storage", lambda: Stockage())
        monkeypatch.setattr(sauvegarde_creer.utils, "filename_to_date", lambda nom: datetime.datetime(2026, 3, 2, 10, 15))
        response = directeur_client.get(reverse("sauvegarde_creer"))
        assert response.status_code == 200
        assert response.context["fichiers_db"] == [datetime.datetime(2026, 3, 2, 10, 15)]
        assert response.context["fichiers_media"] == []

    def test_liste_des_sauvegardes_ajax(self, directeur_client, monkeypatch):
        from outils.views import sauvegarde_creer

        class Stockage:
            def list_backups(self, content_type=None):
                return []

        monkeypatch.setattr(sauvegarde_creer, "get_storage", lambda: Stockage())
        response = directeur_client.post(reverse("ajax_get_liste_sauvegardes"), {"mode": "db"}, **AJAX)
        assert "Aucune sauvegarde" in response.content.decode()

    def test_sauvegarde_media_en_echec_renvoie_l_erreur(self, directeur_client, monkeypatch):
        from outils.views import sauvegarde_creer

        monkeypatch.setattr(sauvegarde_creer.utils_gnupg, "Importation_cles", lambda: None)

        def echec(*args, **kwargs):
            raise RuntimeError("disque plein")

        monkeypatch.setattr(sauvegarde_creer, "call_command", echec)
        response = directeur_client.post(reverse("ajax_sauvegarder_media"), {}, **AJAX)
        assert response.status_code == 401 and response.json() == {"erreur": "disque plein"}

    def test_telechargement_de_la_base_reserve_au_staff(self, client, famille_bureau):
        famille, _t, _e = famille_bureau
        client.force_login(famille.utilisateur)
        assert client.get(reverse("sauvegarde_telecharger")).status_code == 302

    def test_telechargement_de_la_base_refuse_aux_directeurs(self, directeur_client):
        assert directeur_client.get(reverse("sauvegarde_telecharger")).status_code == 302

    def test_telechargement_de_la_base(self, superutilisateur_client, tmp_path, settings):
        base = tmp_path / "db.sqlite3"
        base.write_bytes(b"SQLite format 3\x00contenu")
        # Réaffecter tout DATABASES : modifier le dict en place fuiterait vers les tests suivants (non restauré)
        settings.DATABASES = {**settings.DATABASES, "default": {**settings.DATABASES["default"], "NAME": str(base)}}
        response = superutilisateur_client.get(reverse("sauvegarde_telecharger"))
        assert response.status_code == 200
        assert "sauvegarde_db.sqlite3" in response["Content-Disposition"]
        assert b"".join(response.streaming_content).startswith(b"SQLite format 3")

    def test_notes_de_versions(self, directeur_client):
        assert directeur_client.get(reverse("notes_versions")).status_code == 200

    def test_mise_a_jour_affiche_la_version_disponible(self, directeur_client, monkeypatch):
        from outils.views import update

        monkeypatch.setattr(update.utils_update, "get_changelog", lambda: ("9.9.9", "Nouveautés"))  # API de #211
        response = directeur_client.get(reverse("update"))
        assert (response.context["version_disponible"], response.context["changelog"]) == ("9.9.9", "Nouveautés")

    @pytest.mark.parametrize("resultat, attendu", [(True, "Mise à jour vers la version 9.9.9 demandée."), (False, "Aucune nouvelle version disponible.")])
    def test_lancer_la_mise_a_jour(self, directeur_client, monkeypatch, resultat, attendu):
        from outils.views import update

        # Depuis #211, Update(utilisateur) dépose une demande pour l'agent de l'hôte et renvoie (succès, message)
        monkeypatch.setattr(update.utils_update, "Update", lambda utilisateur=None: (resultat, attendu))
        response = directeur_client.post(reverse("update"), follow=False)
        assert response.status_code == 302
        assert attendu in [str(m) for m in response.wsgi_request._messages]


@pytest.mark.droits("utilisateurs_bloques_liste")
@pytest.mark.django_db
class TestAccesAuxOutils:
    @pytest.mark.parametrize("name", ["outils_toc", "notes_liste", "notes_ajouter", "taches_liste", "taches_ajouter", "contacts_liste", "contacts_ajouter",
                                       "traitement_liste", "traitement_ajouter", "historique", "utilisateurs_bloques_liste", "messages_portail_liste",
                                       "messagerie_portail", "demandes_portail_liste", "calendrier_annuel", "correcteur", "procedures",
                                       "statistiques", "statistiques_portail", "liste_conso_sans_presta", "emails_liste", "sms_liste",
                                       "editeur_sms", "sauvegarde_creer", "notes_versions"])
    def test_pages_du_menu(self, directeur_client, organisateur, name, monkeypatch):
        from outils.views import sauvegarde_creer

        monkeypatch.setattr(sauvegarde_creer, "get_storage", lambda: type("S", (), {"list_backups": lambda self, content_type=None: []})())
        assert directeur_client.get(reverse(name)).status_code == 200

    @pytest.mark.parametrize("name", ["outils_toc", "notes_liste", "statistiques", "historique", "correcteur", "procedures", "sauvegarde_creer", "editeur_emails"])
    def test_connexion_requise(self, client, name):
        response = client.get(reverse(name))
        assert response.status_code == 302 and "connexion" in response.url

    @pytest.mark.parametrize("name", ["notes_liste", "statistiques", "historique", "correcteur", "procedures", "utilisateurs_bloques_liste"])
    def test_les_familles_n_accedent_pas_aux_outils(self, client, famille_bureau, name):
        famille, _t, _e = famille_bureau
        client.force_login(famille.utilisateur)
        assert client.get(reverse(name)).status_code in (302, 403)
