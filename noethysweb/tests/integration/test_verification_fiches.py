"""Campagne de vérification des fiches par les familles.

La règle du site : vérifier au plus tard N jours avant le début du séjour. La campagne
s'ouvre avant cette échéance, relance à cadence fixe, et continue après l'échéance.
Chaque activité choisit si ses envois sont automatiques ou manuels.
"""

import datetime

import pytest
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.urls import reverse

from core.models import AdresseMail, Inscription, Mail, Utilisateur
from core.utils import utils_verification_fiches
from tests.unit.factories import (ActiviteFactory, FamilleFactory, IndividuFactory, InscriptionFactory,
                                  OrganisateurFactory, StructureFactory, UtilisateurFactory)

AUJOURDHUI = datetime.date(2026, 6, 1)


@pytest.fixture(autouse=True)
def envois(monkeypatch):
    """Intercepte l'envoi réel et retient les messages produits."""
    envoyes = []

    def faux_envoi(idmail=None, request=None):
        envoyes.append(Mail.objects.get(pk=idmail))
        return True

    monkeypatch.setattr("outils.utils.utils_email.Envoyer_model_mail", faux_envoi)
    return envoyes


@pytest.fixture(autouse=True)
def campagne_activee(db):
    """La campagne est désactivée par défaut : les tests l'activent explicitement."""
    utils_verification_fiches.Set_parametres({"actif": True})


@pytest.fixture
def structure(db):
    adresse = AdresseMail.objects.create(adresse="camp@asso.org", moteur="console", actif=True)
    return StructureFactory(adresse_exp=adresse)


@pytest.fixture
def activite(structure):
    # Début le 01/07/2026 : échéance par défaut au 17/06, ouverture au 18/05
    return ActiviteFactory(structure=structure, date_debut=datetime.date(2026, 7, 1),
                           date_fin=datetime.date(2026, 7, 15))


def inscrire(activite, prenom="Chloé", famille=None):
    famille = famille or FamilleFactory(mail="parent%s@test.org" % Inscription.objects.count())
    return InscriptionFactory(activite=activite, famille=famille, individu=IndividuFactory(prenom=prenom))


# --- Calcul de l'échéance --------------------------------------------------------------

@pytest.mark.django_db
def test_echeance_calculee_depuis_le_debut_du_sejour(activite):
    assert utils_verification_fiches.Echeance(activite) == datetime.date(2026, 6, 17)


@pytest.mark.django_db
def test_ouverture_calculee_depuis_l_echeance(activite):
    assert utils_verification_fiches.Date_ouverture(activite) == datetime.date(2026, 5, 18)


@pytest.mark.django_db
def test_pas_d_echeance_sans_date_de_debut(structure):
    activite = ActiviteFactory(structure=structure, date_debut=None)
    assert utils_verification_fiches.Echeance(activite) is None


@pytest.mark.django_db
def test_le_delai_du_site_est_parametrable(activite):
    utils_verification_fiches.Set_parametres({"delai_echeance": 28})
    assert utils_verification_fiches.Echeance(activite) == datetime.date(2026, 6, 3)


# --- Ouverture automatique -------------------------------------------------------------

@pytest.mark.django_db
def test_rien_avant_la_date_d_ouverture(activite, envois):
    inscrire(activite)
    utils_verification_fiches.Traiter(aujourdhui=datetime.date(2026, 5, 17))

    assert Inscription.objects.get().besoin_certification is False
    assert envois == []


@pytest.mark.django_db
def test_la_campagne_s_ouvre_et_envoie(activite, envois):
    inscrire(activite)
    bilan = utils_verification_fiches.Traiter(aujourdhui=datetime.date(2026, 5, 18))

    inscription = Inscription.objects.get()
    assert inscription.besoin_certification is True
    assert inscription.verification_demandee_le is not None
    assert bilan["ouvertures"] == 1 and len(envois) == 1


@pytest.mark.django_db
def test_une_activite_en_mode_manuel_est_ignoree(activite, envois):
    activite.verification_auto = False
    activite.save()
    inscrire(activite)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert Inscription.objects.get().besoin_certification is False
    assert envois == []


@pytest.mark.django_db
def test_campagne_desactivee_globalement(activite, envois):
    utils_verification_fiches.Set_parametres({"actif": False})
    inscrire(activite)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert Inscription.objects.get().besoin_certification is False
    assert envois == []


@pytest.mark.django_db
def test_une_nouvelle_activite_est_automatique_par_defaut(structure):
    assert ActiviteFactory(structure=structure).verification_auto is True


@pytest.mark.django_db
def test_la_migration_bascule_les_activites_existantes_en_manuel(activite):
    """Sans cela, activer la campagne écrirait d'un coup à toutes les familles des séjours
    proches déjà en base. Les tests tournent avec --nomigrations, on rejoue la bascule."""
    import importlib
    from django.apps import apps as django_apps

    migration = importlib.import_module("core.migrations.0283_verification_auto_seulement_nouvelles_activites")
    migration.passer_existant_en_manuel(django_apps, None)

    activite.refresh_from_db()
    assert activite.verification_auto is False


@pytest.mark.django_db
def test_une_activite_archivee_est_ignoree(activite, envois):
    # L'archivage passe actif et visible à faux (cf. outils/procedures/AR_ACTIVITE)
    activite.actif = False
    activite.visible = False
    activite.save()
    inscrire(activite)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert Inscription.objects.get().besoin_certification is False
    assert envois == []


@pytest.mark.django_db
def test_les_boutons_manuels_refusent_une_activite_archivee(client, activite, envois):
    inscrire(activite)
    activite.actif = False
    activite.save()
    client.force_login(directeur(activite.structure))

    client.post(url_liste(activite), {"action": "demande_globale"})

    assert Inscription.objects.get().besoin_certification is False
    assert envois == []


@pytest.mark.django_db
def test_l_envoi_individuel_refuse_une_activite_archivee(client, activite, envois):
    inscription = inscrire(activite)
    activite.actif = False
    activite.save()
    client.force_login(directeur(activite.structure))

    client.get(reverse("demande_approbation_individuelle", args=[inscription.pk]))

    inscription.refresh_from_db()
    assert inscription.besoin_certification is False
    assert envois == []


@pytest.mark.django_db
def test_une_activite_deja_commencee_n_est_plus_traitee(structure, envois):
    passee = ActiviteFactory(structure=structure, date_debut=datetime.date(2026, 5, 1),
                             date_fin=datetime.date(2026, 5, 10))
    inscrire(passee)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert envois == []


# --- Un seul message par famille -------------------------------------------------------

@pytest.mark.django_db
def test_une_famille_de_trois_enfants_recoit_un_seul_message(activite, envois):
    famille = FamilleFactory(mail="parent@test.org")
    for prenom in ("Chloé", "Lucas", "Jade"):
        inscrire(activite, prenom=prenom, famille=famille)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert len(envois) == 1
    assert Inscription.objects.filter(besoin_certification=True).count() == 3
    # Les trois prénoms figurent dans le message
    for prenom in ("Chloé", "Lucas", "Jade"):
        assert prenom in envois[0].objet or prenom in envois[0].html


@pytest.mark.django_db
def test_une_famille_sans_email_n_est_pas_notifiee_mais_est_marquee(activite, envois):
    inscrire(activite, famille=FamilleFactory(mail=""))

    bilan = utils_verification_fiches.Traiter_activite(activite, aujourdhui=AUJOURDHUI)

    assert envois == []
    assert bilan["echecs"] == 1
    # La demande existe quand même, pour que le directeur la voie en attente
    assert Inscription.objects.get().besoin_certification is True


@pytest.mark.django_db
def test_sans_adresse_d_expedition_sur_la_structure_rien_ne_part(activite, envois):
    activite.structure.adresse_exp = None
    activite.structure.save()
    inscrire(activite)

    bilan = utils_verification_fiches.Traiter_activite(activite, aujourdhui=AUJOURDHUI)

    assert envois == [] and bilan["echecs"] == 1


@pytest.mark.django_db
def test_le_message_part_de_l_adresse_de_la_structure(activite, envois):
    inscrire(activite)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert envois[0].adresse_exp == activite.structure.adresse_exp


# --- Cadence des relances --------------------------------------------------------------

@pytest.mark.django_db
def test_pas_deux_envois_le_meme_jour(activite, envois):
    inscrire(activite)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)
    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert len(envois) == 1


@pytest.mark.django_db
def test_pas_de_relance_avant_la_cadence(activite, envois):
    inscrire(activite)
    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    # Cadence par défaut : 7 jours
    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI + datetime.timedelta(days=6))

    assert len(envois) == 1


@pytest.mark.django_db
def test_relance_une_fois_la_cadence_ecoulee(activite, envois):
    inscrire(activite)
    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI + datetime.timedelta(days=7))

    inscription = Inscription.objects.get()
    assert len(envois) == 2
    assert inscription.verification_nbre_relances == 1
    assert inscription.verification_derniere_relance is not None


@pytest.mark.django_db
def test_une_fiche_verifiee_n_est_plus_relancee(activite, envois):
    inscrire(activite)
    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    # update() et non save() : l'instance locale est périmée et réécrirait les horodatages
    Inscription.objects.update(besoin_certification=False)
    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI + datetime.timedelta(days=30))

    assert len(envois) == 1


# --- Après l'échéance ------------------------------------------------------------------

@pytest.mark.django_db
def test_statut_en_retard_apres_l_echeance(activite):
    inscription = inscrire(activite)
    inscription.besoin_certification = True

    assert utils_verification_fiches.Statut(inscription, aujourdhui=datetime.date(2026, 6, 17)) == "en_attente"
    assert utils_verification_fiches.Statut(inscription, aujourdhui=datetime.date(2026, 6, 18)) == "en_retard"


@pytest.mark.django_db
def test_les_relances_continuent_apres_l_echeance_et_plus_vite(activite, envois):
    inscrire(activite)
    utils_verification_fiches.Traiter(aujourdhui=datetime.date(2026, 6, 18))
    assert len(envois) == 1

    # Cadence de retard par défaut : 3 jours, au lieu de 7
    utils_verification_fiches.Traiter(aujourdhui=datetime.date(2026, 6, 21))

    assert len(envois) == 2


@pytest.mark.django_db
def test_le_message_de_retard_est_un_gabarit_distinct(activite, envois):
    utils_verification_fiches.Set_parametres({"objet_retard": "RETARD pour {prenoms}"})
    inscrire(activite)
    utils_verification_fiches.Traiter(aujourdhui=datetime.date(2026, 6, 18))
    Inscription.objects.update(verification_derniere_relance=None,
                               verification_demandee_le=datetime.datetime(2026, 6, 1))

    utils_verification_fiches.Traiter(aujourdhui=datetime.date(2026, 6, 21))

    assert envois[-1].objet.startswith("RETARD")


# --- Gabarits des messages -------------------------------------------------------------

@pytest.mark.django_db
def test_les_variables_sont_remplacees(activite, envois):
    OrganisateurFactory(nom="Les Flambeaux")
    utils_verification_fiches.Set_parametres({
        "objet_demande": "{prenoms} / {activite}",
        "corps_demande": "<p>{echeance} {date_debut} {lien} {organisateur}</p>",
    })
    inscrire(activite, prenom="Chloé")

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert envois[0].objet == "Chloé / %s" % activite.nom
    assert "17/06/2026" in envois[0].html and "01/07/2026" in envois[0].html
    assert "Les Flambeaux" in envois[0].html


@pytest.mark.django_db
def test_le_lien_est_repris_du_site(activite, envois, settings):
    # Sans requête (tâche planifiée), le lien se déduit du premier hôte public déclaré
    settings.ALLOWED_HOSTS = ["localhost", "sacadoc.exemple.org"]
    utils_verification_fiches.Set_parametres({"corps_demande": "<p>{lien}</p>"})
    inscrire(activite)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert "https://sacadoc.exemple.org/" in envois[0].html


@pytest.mark.django_db
def test_sans_hote_public_le_lien_est_vide_sans_planter(activite, envois, settings):
    settings.ALLOWED_HOSTS = ["localhost", "127.0.0.1"]
    utils_verification_fiches.Set_parametres({"corps_demande": "<p>[{lien}]</p>"})
    inscrire(activite)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert "[]" in envois[0].html


@pytest.mark.django_db
def test_une_variable_inconnue_ne_fait_pas_planter(activite, envois):
    utils_verification_fiches.Set_parametres({"objet_demande": "Bonjour {inexistant}"})
    inscrire(activite)

    utils_verification_fiches.Traiter(aujourdhui=AUJOURDHUI)

    assert envois[0].objet == "Bonjour {inexistant}"


# --- Ecran du directeur ----------------------------------------------------------------

def directeur(structure, staff=False):
    user = UtilisateurFactory(is_staff=staff, is_superuser=False)
    user.structures.add(structure)
    content_type = ContentType.objects.get_for_model(Utilisateur)
    for codename in ("demande_approbation_liste", "verification_fiches_parametres"):
        permission, _ = Permission.objects.get_or_create(codename=codename, content_type=content_type,
                                                         defaults={"name": codename})
        user.user_permissions.add(permission)
    return user


def url_liste(activite):
    return reverse("demande_approbation_liste", kwargs={"activite": "A%s" % activite.pk})


@pytest.mark.django_db
def test_l_ecran_affiche_l_echeance_et_les_compteurs(client, activite):
    inscrire(activite)
    client.force_login(directeur(activite.structure))

    reponse = client.get(url_liste(activite))

    assert reponse.status_code == 200
    assert reponse.context["echeance"] == datetime.date(2026, 6, 17)
    assert reponse.context["nbre_verifiees"] == 1


@pytest.mark.django_db
def test_le_bouton_n_apparait_qu_en_mode_manuel(client, activite):
    inscrire(activite)
    client.force_login(directeur(activite.structure))

    # En automatique, la campagne se gère seule : aucun bouton
    assert "Lancer la campagne" not in client.get(url_liste(activite)).content.decode()

    activite.verification_auto = False
    activite.save()
    assert "Lancer la campagne" in client.get(url_liste(activite)).content.decode()


@pytest.mark.django_db
def test_le_bouton_global_ouvre_la_campagne(client, activite, envois):
    inscrire(activite)
    client.force_login(directeur(activite.structure))

    client.post(url_liste(activite), {"action": "demande_globale"})

    assert Inscription.objects.get().besoin_certification is True
    assert len(envois) == 1


@pytest.mark.django_db
def test_le_bouton_global_respecte_la_cadence(client, activite, envois):
    inscrire(activite)
    client.force_login(directeur(activite.structure))

    client.post(url_liste(activite), {"action": "demande_globale"})
    client.post(url_liste(activite), {"action": "demande_globale"})

    # Le second clic ne doit pas renvoyer un message à la même famille
    assert len(envois) == 1


@pytest.mark.django_db
def test_un_directeur_d_une_autre_structure_est_refuse(client, activite, envois):
    inscrire(activite)
    client.force_login(directeur(StructureFactory()))

    client.post(url_liste(activite), {"action": "demande_globale"})

    assert Inscription.objects.get().besoin_certification is False
    assert envois == []


@pytest.mark.django_db
def test_envoi_individuel(client, activite, envois):
    inscription = inscrire(activite)
    client.force_login(directeur(activite.structure))

    client.get(reverse("demande_approbation_individuelle", args=[inscription.pk]))

    inscription.refresh_from_db()
    assert inscription.besoin_certification is True
    assert len(envois) == 1


# --- Paramétrage -----------------------------------------------------------------------

@pytest.mark.django_db
def test_le_parametrage_est_reserve_au_staff(client, structure):
    client.force_login(directeur(structure))
    assert client.get(reverse("verification_fiches_parametres")).status_code == 403


@pytest.mark.django_db
def test_le_parametrage_s_affiche_pour_le_staff(client, structure):
    client.force_login(directeur(structure, staff=True))
    assert client.get(reverse("verification_fiches_parametres")).status_code == 200


@pytest.mark.django_db
def test_enregistrement_du_parametrage(client, structure):
    client.force_login(directeur(structure, staff=True))

    reponse = client.post(reverse("verification_fiches_parametres"), {
        "actif": "on", "delai_echeance": 21, "ouverture": 45,
        "cadence_relance": 10, "cadence_relance_retard": 2,
        "lien_portail": "https://exemple.org/", "objet_demande": "Coucou",
    })

    assert reponse.status_code == 302
    parametres = utils_verification_fiches.Get_parametres()
    assert parametres["delai_echeance"] == 21 and parametres["cadence_relance"] == 10


@pytest.mark.django_db
def test_une_ouverture_a_zero_est_refusee(client, structure):
    client.force_login(directeur(structure, staff=True))

    reponse = client.post(reverse("verification_fiches_parametres"), {
        "actif": "on", "delai_echeance": 14, "ouverture": 0,
        "cadence_relance": 7, "cadence_relance_retard": 3,
    })

    assert reponse.status_code == 200
    assert "ouverture" in reponse.context["form"].errors
