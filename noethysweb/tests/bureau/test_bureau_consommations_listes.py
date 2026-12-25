"""Pages et états des consommations : gestionnaire, pointeuse, suivi, listes d'attente / absences / repas / durées,
synthèse, évolution, états globaux et éditions PDF / Excel."""

import datetime
import json
from decimal import Decimal

import pytest
from core.models import Consommation, Ouverture, Prestation
from django.urls import reverse
from tests.bureau.consommations_helpers import (  # noqa: F401
    AJAX, JOUR, autre_grille, conso_dict, facturer, grille, make_activite_grille, payload,
)

# Droits absents des groupes de directeurs : ces pages ne s'ouvrent en production que pour un superutilisateur
pytestmark = pytest.mark.droits(
    "gestionnaire_conso", "liste_consommations", "pointeuse_conso", "suivi_consommations",
    "liste_attente", "liste_absences", "liste_repas", "liste_durees",
    "synthese_consommations", "evolution_reservations", "etat_nomin",
)

AUCUNE_SUPPRESSION = {"consommations": [], "prestations": [], "memos": []}


@pytest.fixture(autouse=True)
def media(settings, tmp_path):
    """Les PDF / XLSX générés vont dans un MEDIA_ROOT jetable."""
    settings.MEDIA_ROOT = str(tmp_path)
    return tmp_path


def creer_conso(g, etat="reservation", date=JOUR, **kw):
    return Consommation.objects.create(
        individu=g["enfant"], inscription=g["inscription"], activite=g["activite"], date=date, unite=g["unite"],
        groupe=g["groupe"], etat=etat, categorie_tarif=g["categorie"], quantite=1, **kw)


def donnees_grille(g, date=JOUR, activite=None, **extra):
    return {
        "consommations": {}, "prestations": {}, "memos": {}, "suppressions": AUCUNE_SUPPRESSION, "options": {},
        "periode": {"mode": "jour", "selections": {"jour": str(date)}, "periodes": ["%s;%s" % (date, date)]},
        "activite": (activite or g["activite"]).pk, **extra,
    }


def maj(client, url, donnees, **post):
    return client.post(reverse(url), {"type_submit": "MAJ", "donnees": json.dumps(donnees), **post})


# ---------------------------------------------------------------------------------------------------------------------
# Gestionnaire et pointeuse
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.django_db
class TestGestionnaire:
    def test_page_initiale(self, directeur_client, grille):
        r = directeur_client.get(reverse("gestionnaire_conso"))
        assert r.status_code == 200
        assert r.context["page_titre"] == "Gestionnaire des consommations"

    def test_la_grille_affiche_les_consommations_de_la_date_et_de_lactivite(self, directeur_client, grille):
        conso = creer_conso(grille)
        creer_conso(grille, date=JOUR + datetime.timedelta(days=1))  # autre date : pas affichée
        r = maj(directeur_client, "gestionnaire_conso", donnees_grille(grille))
        assert r.status_code == 200
        data = r.context["data"]
        assert data["selection_activite"] == grille["activite"]
        assert [i.pk for i in data["liste_inscriptions"]] == [grille["inscription"].pk]
        assert [o["pk"] for o in json.loads(data["liste_conso_json"])] == [conso.pk]
        assert [u.pk for u in data["liste_unites"]] == [grille["unite"].pk]
        assert "%s_%s_%s" % (JOUR, grille["groupe"].pk, grille["unite"].pk) in data["liste_ouvertures"]

    def test_seules_les_activites_ouvertes_du_directeur_sont_proposees(self, directeur_client, grille, autre_grille):
        r = maj(directeur_client, "gestionnaire_conso", donnees_grille(grille))
        assert list(r.context["data"]["liste_activites_possibles"]) == [grille["activite"]]

    def test_activite_fermee_ce_jour_nest_pas_proposee(self, directeur_client, grille):
        Ouverture.objects.all().delete()
        r = maj(directeur_client, "gestionnaire_conso", donnees_grille(grille))
        assert list(r.context["data"]["liste_activites_possibles"]) == []

    def test_ajout_des_inscrits_dun_groupe(self, directeur_client, grille):
        r = maj(directeur_client, "gestionnaire_conso", donnees_grille(grille), donnees_ajouter_individu="INSCRITS_TOUS")
        assert [i.pk for i in r.context["data"]["liste_inscriptions"]] == [grille["inscription"].pk]
        # sans ajout, personne n'est affiché tant qu'il n'a pas de consommation
        r = maj(directeur_client, "gestionnaire_conso", donnees_grille(grille))
        assert list(r.context["data"]["liste_inscriptions"]) == []

    def test_ajout_dun_individu_dont_linscription_nest_pas_active(self, directeur_client, grille):
        from core.models import Inscription
        Inscription.objects.filter(pk=grille["inscription"].pk).update(date_debut=JOUR + datetime.timedelta(days=30))
        r = maj(directeur_client, "gestionnaire_conso", donnees_grille(grille), donnees_ajouter_individu=str(grille["enfant"].pk))
        assert list(r.context["data"]["liste_inscriptions"]) == []
        assert "L'inscription de" in " ".join(str(m) for m in r.context["messages"])

    def test_options_daffichage_memorisees(self, directeur_client, grille, directeur):
        from core.utils import utils_parametres
        maj(directeur_client, "gestionnaire_conso", donnees_grille(grille, options={"tri": "prenom", "afficher_age": "oui"}))
        options = utils_parametres.Get_categorie(categorie="gestionnaire_date", utilisateur=directeur, parametres={"tri": "nom", "afficher_age": "non"})
        assert options["tri"] == "prenom" and options["afficher_age"] == "oui"

    def test_les_utilisateurs_famille_nont_pas_acces(self, client, grille):
        from tests.unit.factories import create_famille_user
        client.force_login(create_famille_user(username="portail")[0])
        assert client.get(reverse("gestionnaire_conso")).status_code in (302, 403)


@pytest.mark.django_db
class TestPointeuse:
    def test_page(self, directeur_client, grille):
        assert directeur_client.get(reverse("pointeuse_conso")).status_code == 200
        r = maj(directeur_client, "pointeuse_conso", donnees_grille(grille))
        assert r.status_code == 200 and r.context["page_titre"] == "Pointeuse en temps réel"

    def test_pointage_en_temps_reel_enregistre_conso_et_prestation(self, directeur_client, grille):
        """En mode pointeuse l'AJAX 'facturer' enregistre aussitôt et renvoie les ID créés."""
        c = conso_dict(grille, etat="present")
        data = payload(grille, [c])
        data["mode"] = "pointeuse"
        r = directeur_client.post(reverse("ajax_facturer"), {"donnees": json.dumps(data)}, **AJAX)
        assert r.status_code == 200
        retour = r.json()
        conso, presta = Consommation.objects.get(), Prestation.objects.get()
        assert (conso.etat, conso.prestation, presta.montant) == ("present", presta, Decimal("10"))
        assert retour["modifications_idconso"] == {c["pk"]: conso.pk}
        assert retour["modifications_idprestation"][c["key_case"]] == presta.pk


# ---------------------------------------------------------------------------------------------------------------------
# Suivi des consommations
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.django_db
class TestSuivi:
    def test_page(self, directeur_client, grille):
        assert directeur_client.get(reverse("suivi_consommations")).status_code == 200

    def test_activites_proposees_limitees_a_ses_structures(self, directeur_client, grille, autre_grille):
        r = directeur_client.get(reverse("ajax_get_activites"), **AJAX)
        assert r.status_code == 200
        noms = [a.nom for a in r.context["activites"]]
        assert grille["activite"].nom in noms and autre_grille["activite"].nom not in noms

    def test_tableau_de_suivi_places_prises(self, directeur_client, grille, autre_grille):
        creer_conso(grille)
        parametres = {"mode": "places_prises", "periode": {"mode": "jour", "selections": {"jour": str(JOUR)}, "periodes": ["%s;%s" % (JOUR, JOUR)]},
                      "activites": [grille["activite"].pk, autre_grille["activite"].pk], "afficher_totaux": True}
        r = directeur_client.post(reverse("ajax_get_suivi_consommations"), {"parametres": json.dumps(parametres)}, **AJAX)
        assert r.status_code == 200
        contenu = r.content.decode()
        assert grille["activite"].nom in contenu
        assert autre_grille["activite"].nom not in contenu


# ---------------------------------------------------------------------------------------------------------------------
# Liste d'attente / refus, places et attribution
# ---------------------------------------------------------------------------------------------------------------------

@pytest.fixture
def attente(grille):
    """Unité de remplissage de 1 place sur JOUR : une réservation (inscrit A) et un inscrit B en attente."""
    from core.models import Remplissage, UniteRemplissage
    from tests.unit.factories import InscriptionFactory, create_famille_complete

    ur = UniteRemplissage.objects.create(activite=grille["activite"], ordre=1, nom="Places", abrege="P", date_debut=datetime.date(2020, 1, 1), date_fin=datetime.date(2999, 12, 31))
    ur.unites.add(grille["unite"])
    Remplissage.objects.create(activite=grille["activite"], unite_remplissage=ur, groupe=grille["groupe"], date=JOUR, places=1)
    _u, famille_b, ratt = create_famille_complete(username="famille_attente")
    enfant_b = ratt[1].individu
    insc_b = InscriptionFactory(famille=famille_b, individu=enfant_b, activite=grille["activite"], groupe=grille["groupe"], categorie_tarif=grille["categorie"], date_debut=datetime.date(2020, 1, 1))
    g_b = {**grille, "famille": famille_b, "enfant": enfant_b, "inscription": insc_b}
    prise = creer_conso(grille)
    en_attente = creer_conso(g_b, etat="attente")
    return {"g": grille, "g_b": g_b, "prise": prise, "attente": en_attente}


def periode_activites(*gs, date=JOUR):
    """Champs postés par les widgets période (jj/mm/aaaa - jj/mm/aaaa) et sélection d'activités."""
    jour = date.strftime("%d/%m/%Y")
    return {"periode": "%s - %s" % (jour, jour), "choix_activites": "activites", "liste_activites": [g["activite"].pk for g in gs]}


def parametres_attente(g, date=JOUR):
    return {"donnees": "periode_definie", **periode_activites(g, date=date)}


def individus_resultats(response):
    return [r for r in json.loads(response.context["resultats"]) if r["type"] == "individu"]


@pytest.mark.django_db
class TestListeAttente:
    def test_pas_de_place_dispo_tant_que_lactivite_est_pleine(self, directeur_client, attente):
        r = directeur_client.post(reverse("liste_attente"), parametres_attente(attente["g"]))
        assert r.status_code == 200
        (ligne,) = individus_resultats(r)
        assert ligne["idindividu"] == attente["g_b"]["enfant"].pk and ligne["place_dispo"] is False
        assert ligne["liste_IDconso"] == []

    def test_place_disponible_quand_la_reservation_est_supprimee(self, directeur_client, attente):
        attente["prise"].delete()
        r = directeur_client.post(reverse("liste_attente"), parametres_attente(attente["g"]))
        (ligne,) = individus_resultats(r)
        assert ligne["place_dispo"] is True and ligne["liste_IDconso"] == [attente["attente"].pk]
        assert ligne["liste_IDunite"] == [attente["g"]["unite"].pk]

    def test_la_place_nest_attribuee_qua_un_seul_en_attente(self, directeur_client, attente):
        """Deux inscrits en attente pour une seule place libérée : seul le premier (conso la plus ancienne) est servi."""
        from tests.unit.factories import InscriptionFactory, create_famille_complete
        attente["prise"].delete()
        _u, famille_c, ratt = create_famille_complete(username="famille_attente2")
        g_c = {**attente["g"], "famille": famille_c, "enfant": ratt[1].individu,
               "inscription": InscriptionFactory(famille=famille_c, individu=ratt[1].individu, activite=attente["g"]["activite"], groupe=attente["g"]["groupe"],
                                                 categorie_tarif=attente["g"]["categorie"], date_debut=datetime.date(2020, 1, 1))}
        creer_conso(g_c, etat="attente")
        r = directeur_client.post(reverse("liste_attente"), parametres_attente(attente["g"]))
        lignes = individus_resultats(r)
        assert [l["place_dispo"] for l in lignes] == [True, False]
        assert lignes[0]["idindividu"] == attente["g_b"]["enfant"].pk

    def test_liste_des_refus(self, directeur_client, attente):
        Consommation.objects.filter(pk=attente["attente"].pk).update(etat="refus")
        r = directeur_client.post(reverse("liste_refus"), parametres_attente(attente["g"]))
        (ligne,) = individus_resultats(r)
        assert ligne["idindividu"] == attente["g_b"]["enfant"].pk
        assert individus_resultats(directeur_client.post(reverse("liste_attente"), parametres_attente(attente["g"]))) == []

    def test_periode_de_reference_sans_parametres(self, directeur_client, attente):
        assert directeur_client.get(reverse("liste_attente")).status_code == 200
        assert directeur_client.get(reverse("liste_refus")).status_code == 200

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/views/liste_attente.py Get_resultats : en mode 'periode_definie' les activites postees ne sont pas "
        "filtrees par structure, la liste d'attente d'une autre structure est affichee"))
    def test_activite_dune_autre_structure_non_visible(self, directeur_client, attente, autre_grille):
        Consommation.objects.filter(pk=autre_grille["conso"].pk).update(etat="attente")
        r = directeur_client.post(reverse("liste_attente"), parametres_attente(autre_grille))
        assert individus_resultats(r) == []



@pytest.fixture
def reattribution(db, attente):
    """Configure l'envoi du mail de notification de places disponibles sur l'activité."""
    from core.models import ModeleEmail
    from tests.unit.factories import AdresseMailFactory

    activite = attente["g"]["activite"]
    activite.reattribution_adresse_exp = AdresseMailFactory(adresse="places@sacadoc.test", moteur="console")
    activite.reattribution_modele_email = ModeleEmail.objects.create(categorie="portail_places_disponibles", nom="Places", objet="Places disponibles", html="{DETAIL_PLACES}")
    activite.save()
    attente["g_b"]["famille"].mail = "famille.attente@sacadoc.test"
    attente["g_b"]["famille"].save()
    return attente


def selection(attente, g=None):
    g = g or attente["g_b"]
    return {"idactivite": g["activite"].pk, "idfamille": g["famille"].pk, "idindividu": g["enfant"].pk, "date": str(JOUR), "unites": "Journée",
            "liste_IDunite": [g["unite"].pk], "liste_IDconso": [attente["attente"].pk], "nom_activite": g["activite"].nom}


@pytest.mark.django_db
class TestAttributionDesPlaces:
    def test_attribution_manuelle_passe_la_conso_en_reservation_et_la_facture(self, directeur_client, reattribution):
        from core.models import Mail
        reattribution["prise"].delete()
        r = directeur_client.post(reverse("liste_attente_attribution_manuelle"), {"selections": json.dumps([selection(reattribution)])}, **AJAX)
        assert r.json() == {"resultat": True}
        conso = Consommation.objects.get(pk=reattribution["attente"].pk)
        assert conso.etat == "reservation"
        assert (conso.prestation.montant, conso.prestation.famille) == (Decimal("10"), reattribution["g_b"]["famille"])
        mail = Mail.objects.get()
        assert mail.categorie == "portail_places_disponibles"
        (destinataire,) = mail.destinataires.all()
        assert destinataire.adresse == "famille.attente@sacadoc.test"
        assert "Journée (Accueil)" in json.loads(destinataire.valeurs)["{DETAIL_PLACES}"]

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/utils/utils_traitement_attentes.py Traiter_attentes : sans adresse d'expedition ou modele d'email "
        "sur l'activite, la procedure s'arrete (continue) AVANT la transformation attente -> reservation, mais "
        "Attribution_manuelle repond quand meme {'resultat': True} : l'attribution manuelle echoue sans message"))
    def test_attribution_manuelle_sans_adresse_dexpedition(self, directeur_client, attente):
        attente["prise"].delete()
        r = directeur_client.post(reverse("liste_attente_attribution_manuelle"), {"selections": json.dumps([selection(attente)])}, **AJAX)
        assert r.json() == {"resultat": True}
        assert Consommation.objects.get(pk=attente["attente"].pk).etat == "reservation"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/views/liste_attente.py Attribution_manuelle : les activites/consommations des 'selections' postees "
        "ne sont pas controlees par structure, un directeur peut attribuer les places d'une autre structure"))
    def test_attribution_manuelle_sur_une_autre_structure(self, directeur_client, autre_grille):
        from core.models import ModeleEmail
        from tests.unit.factories import AdresseMailFactory
        activite = autre_grille["activite"]
        activite.reattribution_adresse_exp = AdresseMailFactory(adresse="voisin@sacadoc.test", moteur="console")
        activite.reattribution_modele_email = ModeleEmail.objects.create(categorie="portail_places_disponibles", nom="Places", objet="x", html="{DETAIL_PLACES}")
        activite.save()
        Consommation.objects.filter(pk=autre_grille["conso"].pk).update(etat="attente", prestation=None)
        sel = selection({"attente": autre_grille["conso"]}, g=autre_grille)
        directeur_client.post(reverse("liste_attente_attribution_manuelle"), {"selections": json.dumps([sel])}, **AJAX)
        assert Consommation.objects.get(pk=autre_grille["conso"].pk).etat == "attente"

    def test_traitement_automatique_reattribue_les_places_libres(self, directeur_client, reattribution):
        from core.models import Remplissage
        g = reattribution["g"]
        jour = datetime.date.today() + datetime.timedelta(days=5)
        ur = Remplissage.objects.filter(activite=g["activite"]).first().unite_remplissage
        Ouverture.objects.create(activite=g["activite"], unite=g["unite"], groupe=g["groupe"], date=jour)
        Remplissage.objects.create(activite=g["activite"], unite_remplissage=ur, groupe=g["groupe"], date=jour, places=1)
        type(g["activite"]).objects.filter(pk=g["activite"].pk).update(reattribution_auto=True, reattribution_delai=2)
        conso = creer_conso(reattribution["g_b"], etat="attente", date=jour)
        r = directeur_client.get(reverse("liste_attente_traitement_automatique"))
        assert r.status_code == 302 and r.url == reverse("liste_attente")
        conso.refresh_from_db()
        assert conso.etat == "reservation" and conso.prestation.montant == Decimal("10")

    def test_traitement_automatique_ignore_les_activites_sans_reattribution_auto(self, directeur_client, reattribution):
        g = reattribution["g"]
        jour = datetime.date.today() + datetime.timedelta(days=5)
        conso = creer_conso(reattribution["g_b"], etat="attente", date=jour)
        directeur_client.get(reverse("liste_attente_traitement_automatique"))
        conso.refresh_from_db()
        assert conso.etat == "attente"

    def test_traitement_automatique_refuse_aux_comptes_famille(self, client, reattribution):
        from tests.unit.factories import create_famille_user
        client.force_login(create_famille_user(username="portail2")[0])
        r = client.get(reverse("liste_attente_traitement_automatique"))
        assert r.status_code in (302, 403)


# ---------------------------------------------------------------------------------------------------------------------
# Listes : absences, repas, durées
# ---------------------------------------------------------------------------------------------------------------------

def lignes_json(response, cle="liste_lignes"):
    return json.loads(response.context[cle])


@pytest.mark.django_db
class TestListeAbsences:
    def test_absences_injustifiees_par_individu(self, directeur_client, grille):
        creer_conso(grille, etat="absenti")
        creer_conso(grille, etat="absentj", date=JOUR + datetime.timedelta(days=1))
        creer_conso(grille, etat="reservation", date=JOUR + datetime.timedelta(days=2))
        fin = JOUR + datetime.timedelta(days=10)
        data = {"periode": "%s - %s" % (JOUR.strftime("%d/%m/%Y"), fin.strftime("%d/%m/%Y")), "choix_activites": "activites", "liste_activites": [grille["activite"].pk], "etat": "absenti"}
        r = directeur_client.post(reverse("liste_absences"), data)
        assert r.status_code == 200
        (ligne,) = r.context["datatable"].lignes
        assert ligne[0] == grille["enfant"].Get_nom() and ligne[1] == 1 and "04/03/2990" in ligne[2]
        data["etat"] = "absentj"
        (ligne,) = directeur_client.post(reverse("liste_absences"), data).context["datatable"].lignes
        assert ligne[1] == 1 and "05/03/2990" in ligne[2]

    def test_page_vide_sans_parametres(self, directeur_client, grille):
        r = directeur_client.get(reverse("liste_absences"))
        assert r.status_code == 200 and r.context["datatable"].lignes == []

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/forms/liste_absences.py : le champ 'activites' est un CharField (le queryset assigne dans __init__ "
        "n'a aucun effet), la vue filtre sur les ids postes sans controle de structure"))
    def test_absences_dune_autre_structure_non_visibles(self, directeur_client, grille, autre_grille):
        Consommation.objects.filter(pk=autre_grille["conso"].pk).update(etat="absenti")
        r = directeur_client.post(reverse("liste_absences"), {**periode_activites(autre_grille), "etat": "absenti"})
        assert r.context["datatable"].lignes == []


@pytest.mark.django_db
class TestListeRepas:
    def test_comptage_des_repas_par_groupe_et_par_date(self, directeur_client, grille):
        from core.models import Unite
        Unite.objects.filter(pk=grille["unite"].pk).update(repas=True)
        c = creer_conso(grille, etat="reservation")
        Consommation.objects.filter(pk=c.pk).update(quantite=2)
        r = directeur_client.post(reverse("liste_repas"), periode_activites(grille))
        assert r.status_code == 200
        assert r.context["liste_colonnes"] == ["Date", grille["groupe"].nom, "Total", "Informations"]
        (ligne,) = lignes_json(r)
        assert ligne[:3] == ["04/03/2990", 2, 2]

    def test_les_absences_et_unites_sans_repas_ne_comptent_pas(self, directeur_client, grille):
        from core.models import Unite
        creer_conso(grille, etat="absentj")  # unité sans repas + absente
        r = directeur_client.post(reverse("liste_repas"), periode_activites(grille))
        assert lignes_json(r)[0][1] == 0
        Unite.objects.filter(pk=grille["unite"].pk).update(repas=True)
        assert lignes_json(directeur_client.post(reverse("liste_repas"), periode_activites(grille)))[0][1] == 0

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/forms/liste_repas.py : 'activites' (CharField) n'est pas filtre par structure, "
        "les repas d'une autre structure sont comptes"))
    def test_repas_dune_autre_structure_non_visibles(self, directeur_client, autre_grille):
        from core.models import Unite
        Unite.objects.filter(pk=autre_grille["unite"].pk).update(repas=True)
        r = directeur_client.post(reverse("liste_repas"), periode_activites(autre_grille))
        assert lignes_json(r) == []


@pytest.mark.django_db
class TestListeDurees:
    def test_durees_regroupees_par_horaire(self, directeur_client, grille):
        for _ in range(2):
            creer_conso(grille, heure_debut=datetime.time(8), heure_fin=datetime.time(12, 30))
        data = {"periode": "%s - %s" % (JOUR.strftime("%d/%m/%Y"), JOUR.strftime("%d/%m/%Y")), "activite": grille["activite"].pk, "etats": ["reservation"], "utiliser_equiv_heures": "on"}
        r = directeur_client.post(reverse("liste_durees"), data)
        assert r.status_code == 200
        assert lignes_json(r) == [["04/03/2990", "Journée", "", "08:00", "12:30", "4:30", 2, "9:00"]]

    def test_activite_dune_autre_structure_refusee_par_le_formulaire(self, directeur_client, autre_grille):
        data = {"periode": "%s - %s" % (JOUR.strftime("%d/%m/%Y"), JOUR.strftime("%d/%m/%Y")), "activite": autre_grille["activite"].pk, "etats": ["reservation"]}
        r = directeur_client.post(reverse("liste_durees"), data)
        assert r.status_code == 200 and "activite" in r.context["form_parametres"].errors
        assert "liste_lignes" not in r.context


# ---------------------------------------------------------------------------------------------------------------------
# Synthèse, évolution, état nominatif
# ---------------------------------------------------------------------------------------------------------------------

def post_synthese(client, g, **kw):
    jour = JOUR.strftime("%d/%m/%Y")
    data = {"periode": "%s - %s" % (jour, jour), "activite": g["activite"].pk, "donnees": "quantite", "regroupement": "jour",
            "etats": ["reservation", "present"], **kw}
    return client.post(reverse("synthese_consommations"), data)


@pytest.mark.django_db
class TestSynthese:
    def test_quantite_par_jour(self, directeur_client, grille):
        c = creer_conso(grille)
        Consommation.objects.filter(pk=c.pk).update(quantite=3)
        creer_conso(grille, etat="absentj")  # exclue : etat non demande
        r = post_synthese(directeur_client, grille)
        assert r.status_code == 200
        assert r.context["liste_colonnes"] == ["Regroupement", "Journée"]
        assert lignes_json(r) == [{"0": "Jeudi 4 mars 2990", "1": 3}]

    def test_temps_de_presence(self, directeur_client, grille):
        creer_conso(grille, heure_debut=datetime.time(8), heure_fin=datetime.time(10, 30))
        r = post_synthese(directeur_client, grille, donnees="temps_presence")
        assert lignes_json(r)[0]["1"] == "2h30"

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/views/synthese_consommations.py Get_resultats : pour donnees=temps_facture la valeur "
        "'temps_facture' reste a 0 (la valeur lue sur la prestation est affectee a 'valeur', jamais utilisee), "
        "la synthese affiche toujours 0h00"))
    def test_temps_facture(self, directeur_client, grille):
        presta = Prestation.objects.create(date=JOUR, categorie="consommation", label="x", montant=10, montant_initial=10, famille=grille["famille"],
                                           individu=grille["enfant"], activite=grille["activite"], temps_facture=datetime.timedelta(hours=3))
        creer_conso(grille, prestation=presta)
        r = post_synthese(directeur_client, grille, donnees="temps_facture")
        assert lignes_json(r)[0]["1"] == "3h00"

    def test_regroupement_par_individu_et_detail_groupe(self, directeur_client, grille):
        creer_conso(grille)
        r = post_synthese(directeur_client, grille, regroupement="individu", afficher_detail_groupe="on")
        assert r.context["liste_colonnes"] == ["Regroupement", "%s - J" % grille["groupe"].nom]
        assert lignes_json(r) == [{"0": grille["enfant"].Get_nom(), "1": 1}]

    def test_activite_dune_autre_structure_refusee(self, directeur_client, autre_grille):
        r = post_synthese(directeur_client, autre_grille)
        assert "activite" in r.context["form_parametres"].errors


@pytest.mark.django_db
class TestEvolutionReservations:
    def test_courbe_des_ajouts_et_suppressions(self, directeur_client, grille):
        """L'évolution se calcule d'après l'historique écrit par la grille : on rejoue ajout puis suppression."""
        from tests.bureau.consommations_helpers import enregistrer, saisir
        c = conso_dict(grille)
        saisir(directeur_client, grille, [c])
        conso = Consommation.objects.get()
        enregistrer(directeur_client, {"consommations": {}, "prestations": {}, "memos": {}, "suppressions": {"consommations": [conso.pk], "prestations": [conso.prestation_id], "memos": []}})
        r = directeur_client.post(reverse("evolution_reservations"), periode_activites(grille))
        assert r.status_code == 200
        data = json.loads(r.context["data"])
        assert (data["nbre_ajouts"], data["nbre_suppressions"]) == (1, 1)
        assert data["total"] == [0]

    def test_page_sans_parametres(self, directeur_client, grille):
        assert directeur_client.get(reverse("evolution_reservations")).status_code == 200

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/views/evolution_reservations.py Get_data : les activites postees ne sont pas filtrees par structure, "
        "l'historique des consommations d'une autre structure est expose"))
    def test_historique_dune_autre_structure_non_visible(self, directeur_client, autre_grille):
        from core.models import Historique
        Historique.objects.create(titre="Ajout d'une consommation", detail="x", activite=autre_grille["activite"], individu=autre_grille["enfant"],
                                  famille=autre_grille["famille"], date=JOUR, utilisateur=None, classe="Consommation")
        r = directeur_client.post(reverse("evolution_reservations"), periode_activites(autre_grille))
        assert json.loads(r.context["data"])["nbre_ajouts"] == 0


@pytest.mark.django_db
class TestEtatNominatif:
    COLONNES = [{"code": "individu_nom", "nom": "Nom"}, {"code": "*nbre_conso", "nom": "Jours"}, {"code": "*temps_conso", "nom": "Durée"}]

    def post(self, client, g, **kw):
        data = {"titre": "Etat", "tri": "individu_nom_complet", "ordre": "croissant", "format_durees": "horaire", "etats": ["reservation", "present"],
                "colonnes": json.dumps(self.COLONNES), "type_submit": "actualiser", **periode_activites(g), **kw}
        return client.post(reverse("etat_nomin"), data)

    def test_nombre_de_conso_et_duree_par_individu(self, directeur_client, grille):
        creer_conso(grille, heure_debut=datetime.time(8), heure_fin=datetime.time(10))
        creer_conso(grille, etat="present", heure_debut=datetime.time(14), heure_fin=datetime.time(15, 30), date=JOUR)
        r = self.post(directeur_client, grille)
        assert r.status_code == 200
        assert r.context["liste_colonnes"] == ["Nom", "Jours", "Durée"]
        assert lignes_json(r) == [[grille["enfant"].nom, 2, "3h30"]]

    def test_etat_demande_filtre(self, directeur_client, grille):
        creer_conso(grille, etat="absentj")
        assert lignes_json(self.post(directeur_client, grille)) == []
        assert len(lignes_json(self.post(directeur_client, grille, etats=["absentj"]))) == 1

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/forms/etat_nomin.py : 'activites' (CharField) n'est pas filtre par structure, "
        "l'etat nominatif d'une autre structure est affiche"))
    def test_activite_dune_autre_structure_non_visible(self, directeur_client, autre_grille):
        assert lignes_json(self.post(directeur_client, autre_grille)) == []
