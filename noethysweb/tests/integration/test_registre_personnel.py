"""Registre du personnel : un registre par activité, rempli à la main ou pré-rempli
depuis une fiche individuelle d'une famille."""

import datetime
import decimal
import importlib

import pytest
from django.apps import apps as django_apps
from django.contrib.auth.models import Permission
from django.contrib.contenttypes.models import ContentType
from django.core.cache import cache
from django.urls import reverse

from core.models import (BaremeUrssaf, RegistrePersonnel, RegistrePersonnelFonction, RegistrePersonnelLigne,
                         RegistrePersonnelQualification, Utilisateur)
from individus.utils import utils_urssaf
from individus.views.registre_personnel import Donnees_depuis_individu, Get_synthese
from tests.unit.factories import (ActiviteFactory, IndividuFactory, InscriptionFactory, OrganisateurFactory,
                                  RattachementFactory, UtilisateurFactory)


@pytest.fixture
def listes_par_defaut(db):
    """Les tests tournent avec --nomigrations : on rejoue le peuplement de la migration."""
    migration = importlib.import_module("core.migrations.0274_registre_personnel_donnees_defaut")
    migration.creer(django_apps, None)
    return migration


@pytest.fixture
def activite():
    return ActiviteFactory(date_debut=datetime.date(2026, 7, 6), date_fin=datetime.date(2026, 7, 19),
                           num_decla="0671234CL000123")


@pytest.fixture
def utilisateur(activite):
    user = UtilisateurFactory()
    user.structures.add(activite.structure)
    return user


@pytest.fixture
def navigateur(client, utilisateur):
    client.force_login(utilisateur)
    return client


def url_liste(activite):
    return reverse("registre_personnel", kwargs={"categorie": activite.pk})


def membre_d_une_famille_inscrite(activite, **kwargs):
    """Individu rattaché à une famille qui a une inscription dans la structure de l'activité"""
    individu = IndividuFactory(**kwargs)
    rattachement = RattachementFactory(individu=individu)
    InscriptionFactory(famille=rattachement.famille, activite=activite)
    return individu


# --- Création du registre --------------------------------------------------------------

@pytest.mark.django_db
def test_la_page_cree_un_registre_vide_pour_l_activite(navigateur, activite):
    reponse = navigateur.get(url_liste(activite))

    assert reponse.status_code == 200
    registre = RegistrePersonnel.objects.get(activite=activite)
    assert registre.lignes.count() == 0


@pytest.mark.django_db
def test_l_entete_est_repris_de_l_activite(navigateur, activite):
    navigateur.get(url_liste(activite))
    registre = RegistrePersonnel.objects.get(activite=activite)

    assert registre.intitule == activite.nom
    assert registre.dates == "Du 06/07/2026 au 19/07/2026"
    assert registre.num_declaration == "0671234CL000123"


@pytest.mark.django_db
def test_une_activite_sans_dates_ne_prerempli_pas_de_dates(navigateur):
    """Une activité illimitée est enregistrée du 01/01/1977 au 01/01/2999 : pas des dates de séjour."""
    activite = ActiviteFactory(date_debut=datetime.date(1977, 1, 1), date_fin=datetime.date(2999, 1, 1))
    utilisateur = UtilisateurFactory()
    utilisateur.structures.add(activite.structure)
    navigateur.force_login(utilisateur)
    navigateur.get(url_liste(activite))
    registre = RegistrePersonnel.objects.get(activite=activite)

    assert (registre.date_debut, registre.date_fin, registre.dates) == (None, None, "")
    reponse = navigateur.get(reverse("registre_personnel_ajouter", kwargs={"categorie": activite.pk}))
    initial = reponse.context["form"].initial
    assert initial["date_arrivee"] is None and initial["date_depart"] is None


@pytest.mark.django_db
def test_les_donnees_personnelles_sont_chiffrees_en_base(navigateur, activite):
    from django.db import connection
    navigateur.get(url_liste(activite))
    registre = RegistrePersonnel.objects.get(activite=activite)
    ligne = RegistrePersonnelLigne.objects.create(registre=registre, nom="X", num_secu="1850767123456", ville="Strasbourg")

    with connection.cursor() as curseur:
        curseur.execute("SELECT num_secu, ville FROM registre_personnel_lignes WHERE idligne = %s", [ligne.pk])
        brut = curseur.fetchone()
    assert b"1850767123456" not in bytes(brut[0]) and b"Strasbourg" not in bytes(brut[1])
    ligne.refresh_from_db()
    assert (ligne.num_secu, ligne.ville) == ("1850767123456", "Strasbourg")


@pytest.mark.django_db
def test_l_entete_suit_les_modifications_de_l_activite(navigateur, activite):
    navigateur.get(url_liste(activite))
    registre = RegistrePersonnel.objects.get(activite=activite)

    activite.nom = "Camp PF Saint-Cyr"
    activite.num_decla = "AUTRE"
    activite.save()
    registre.refresh_from_db()

    # Rien n'est recopié en base : l'en-tête est toujours celui de la fiche activité
    assert registre.intitule == "Camp PF Saint-Cyr"
    assert registre.num_declaration == "AUTRE"


@pytest.mark.django_db
def test_une_seule_consultation_cree_un_seul_registre(navigateur, activite):
    navigateur.get(url_liste(activite))
    navigateur.get(url_liste(activite))

    assert RegistrePersonnel.objects.filter(activite=activite).count() == 1


@pytest.mark.django_db
def test_une_activite_d_une_autre_structure_est_refusee(navigateur):
    autre = ActiviteFactory()

    assert navigateur.get(url_liste(autre)).status_code == 403


# --- Rapatriement depuis une fiche individuelle ----------------------------------------

@pytest.mark.django_db
def test_les_donnees_sont_reprises_de_la_fiche_individuelle():
    individu = IndividuFactory(nom="PHILIPPOT", nom_jfille="KEHREN", prenom="Manue", civilite=3,
                               date_naiss=datetime.date(1990, 1, 20), cp_naiss="67000", ville_naiss="Strasbourg",
                               situation_familiale=2, profession="Secrétaire", rue_resid="37 rue des cimetières",
                               cp_resid="67240", ville_resid="BISCHWILLER", tel_mobile="06 36 77 31 52",
                               mail="manue@test.org", secu="2 90 01 67 482 260 26")

    donnees = Donnees_depuis_individu(individu)

    # Le registre sépare nom de naissance et nom marital, là où la fiche stocke le nom d'usage
    assert donnees["nom"] == "KEHREN"
    assert donnees["nom_marital"] == "PHILIPPOT"
    assert donnees["sexe"] == "F"
    assert donnees["departement_naissance"] == "67"
    assert donnees["lieu_naissance"] == "Strasbourg"
    # La situation familiale de la fiche est celle des parents : elle n'est pas reprise
    assert "situation_famille" not in donnees
    assert donnees["num_secu"] == "2 90 01 67 482 260 26"


@pytest.mark.django_db
def test_sans_nom_de_jeune_fille_le_nom_marital_reste_vide():
    individu = IndividuFactory(nom="SATTLER", prenom="Noé", civilite=1)

    donnees = Donnees_depuis_individu(individu)

    assert (donnees["nom"], donnees["nom_marital"], donnees["sexe"]) == ("SATTLER", "", "M")


@pytest.mark.django_db
def test_le_formulaire_d_ajout_est_prerempli_depuis_un_individu(navigateur, activite):
    individu = membre_d_une_famille_inscrite(activite, nom="LUTZ", prenom="Mathilde", civilite=3)
    navigateur.get(url_liste(activite))

    url = reverse("registre_personnel_ajouter", kwargs={"categorie": activite.pk})
    reponse = navigateur.get("%s?individu=%s" % (url, individu.pk))

    initial = reponse.context["form"].initial
    assert initial["nom"] == "LUTZ"
    assert initial["prenom"] == "Mathilde"
    # Les dates du séjour servent de valeurs par défaut
    assert initial["date_arrivee"] == datetime.date(2026, 7, 6)
    assert initial["ordre"] == 1


@pytest.mark.django_db
def test_l_ajout_memorise_l_individu_d_origine(navigateur, activite):
    individu = membre_d_une_famille_inscrite(activite, nom="KUHN", prenom="Isaac")
    navigateur.get(url_liste(activite))
    url = reverse("registre_personnel_ajouter", kwargs={"categorie": activite.pk})

    navigateur.post("%s?individu=%s" % (url, individu.pk),
                    {"nom": "KUHN", "prenom": "Isaac", "ordre": 1, "sexe": "M"})

    ligne = RegistrePersonnelLigne.objects.get()
    assert ligne.individu_id == individu.pk
    assert ligne.registre.activite_id == activite.pk


@pytest.mark.django_db
def test_une_ligne_peut_etre_saisie_entierement_a_la_main(navigateur, activite):
    navigateur.get(url_liste(activite))
    url = reverse("registre_personnel_ajouter", kwargs={"categorie": activite.pk})

    navigateur.post(url, {"nom": "BAUMANN", "prenom": "Hanna", "ordre": 1, "sexe": "F",
                          "nationalite": "Allemande", "pays_naissance": "Allemagne"})

    ligne = RegistrePersonnelLigne.objects.get()
    assert ligne.individu_id is None
    assert ligne.nationalite == "Allemande"


# --- Recherche -------------------------------------------------------------------------

@pytest.mark.django_db
def test_la_recherche_ne_propose_que_les_individus_rattaches_a_une_famille(navigateur, activite):
    rattache = membre_d_une_famille_inscrite(activite, nom="ZIMMERLIN", prenom="Madeline")
    IndividuFactory(nom="ZIMMERLIN", prenom="Detache")
    # Famille inscrite uniquement dans une autre structure : invisible
    membre_d_une_famille_inscrite(ActiviteFactory(), nom="ZIMMERLIN", prenom="Ailleurs")

    reponse = navigateur.get(reverse("registre_personnel_rechercher", kwargs={"categorie": activite.pk}),
                             {"recherche": "ZIMMERLIN"})

    trouves = [resultat["individu"] for resultat in reponse.context["resultats"]]
    assert trouves == [rattache]


@pytest.mark.django_db
def test_la_recherche_trop_courte_ne_renvoie_rien(navigateur, activite):
    RattachementFactory(individu=IndividuFactory(nom="ROTH"))

    reponse = navigateur.get(reverse("registre_personnel_rechercher", kwargs={"categorie": activite.pk}),
                             {"recherche": "R"})

    assert reponse.context["resultats"] == []


# --- Calculs ---------------------------------------------------------------------------

@pytest.mark.django_db
def test_le_nombre_de_jours_inclut_les_deux_bornes():
    ligne = RegistrePersonnelLigne(date_arrivee=datetime.date(2026, 7, 6), date_depart=datetime.date(2026, 7, 19))

    assert ligne.nbre_jours == 14


@pytest.mark.django_db
def test_le_nombre_de_jours_est_vide_sans_les_deux_dates():
    assert RegistrePersonnelLigne(date_arrivee=datetime.date(2026, 7, 6)).nbre_jours is None


@pytest.mark.django_db
def test_la_synthese_compte_les_effectifs(listes_par_defaut):
    anim = RegistrePersonnelFonction.objects.get(nom="Animateur")
    directeur = RegistrePersonnelFonction.objects.get(nom="Directeur")
    diplome = RegistrePersonnelQualification.objects.get(code="AD", categorie="animation")
    stagiaire = RegistrePersonnelQualification.objects.get(code="AP", categorie="animation")
    lignes = [
        RegistrePersonnelLigne(sexe="M", fonction=directeur, qualification=diplome, declare=True),
        RegistrePersonnelLigne(sexe="F", fonction=anim, qualification=stagiaire, declare=True),
        RegistrePersonnelLigne(sexe="F", fonction=anim),
    ]

    synthese = dict(Get_synthese(lignes))

    assert synthese["Effectif total"] == 3
    assert synthese["dont hommes"] == 1
    assert synthese["dont femmes"] == 2
    assert synthese["Fonction : Animateur"] == 2
    assert synthese["Diplômés"] == 1
    assert synthese["Stagiaires"] == 1
    assert synthese["Sans qualification renseignée"] == 1
    assert synthese["Non déclarés"] == 1
    # Taux calculé sur les seuls animateurs (qualification d'animation) : 1 diplômé sur 2
    assert synthese["Taux de diplômés"] == "50 %"


@pytest.mark.django_db
def test_la_synthese_d_un_registre_vide_ne_plante_pas():
    synthese = dict(Get_synthese([]))

    assert synthese["Effectif total"] == 0
    assert "Taux de diplômés" not in synthese


# --- Coût URSSAF -----------------------------------------------------------------------

def ligne_urssaf(fonction, nbre_jours):
    debut = datetime.date(2026, 7, 6)
    return RegistrePersonnelLigne(fonction=fonction, date_arrivee=debut,
                                  date_depart=debut + datetime.timedelta(days=nbre_jours - 1))


@pytest.mark.parametrize("jours, semaines", [(1, 1), (7, 1), (8, 2), (14, 2), (15, 3), (0, 0)])
def test_toute_semaine_entamee_est_due(jours, semaines):
    assert utils_urssaf.Nbre_semaines(jours) == semaines


@pytest.mark.django_db
def test_la_cotisation_d_un_directeur_suit_le_bareme(listes_par_defaut):
    bareme = BaremeUrssaf.objects.get(annee=2025)
    directeur = RegistrePersonnelFonction.objects.get(nom="Directeur")

    calcul = utils_urssaf.Calculer_ligne(ligne_urssaf(directeur, 15), bareme)

    # 25 SMIC x 3 semaines x 11,88 € = 891 €, puis 25,026 % de cotisations
    assert calcul["nbre_semaines"] == 3
    assert calcul["assiette"] == decimal.Decimal("891.00")
    assert calcul["cotisation"] == decimal.Decimal("222.98")
    assert calcul["base"] == "semaine"


@pytest.mark.django_db
def test_le_forfait_le_moins_couteux_est_retenu(listes_par_defaut):
    bareme = BaremeUrssaf.objects.get(annee=2025)
    animateur = RegistrePersonnelFonction.objects.get(nom="Animateur")

    # 3 jours : forfait journalier 3 x 11,88 = 35,64 € contre 1 semaine entamée à 59,40 €
    calcul = utils_urssaf.Calculer_ligne(ligne_urssaf(animateur, 3), bareme)

    assert calcul["base"] == "jour"
    assert calcul["assiette"] == decimal.Decimal("35.64")


@pytest.mark.django_db
def test_une_fonction_sans_assiette_n_est_pas_calculee(listes_par_defaut):
    bareme = BaremeUrssaf.objects.get(annee=2025)
    benevole = RegistrePersonnelFonction.objects.create(nom="Bénévole")

    assert utils_urssaf.Calculer_ligne(ligne_urssaf(benevole, 15), bareme) is None


@pytest.mark.django_db
def test_le_cout_urssaf_reprend_le_scenario_du_classeur_budget(listes_par_defaut):
    """1 directeur, 1 économe, 1 assistant sanitaire et 5 animateurs, 15 jours chacun."""
    bareme = BaremeUrssaf.objects.get(annee=2025)
    fonctions = {nom: RegistrePersonnelFonction.objects.get(nom=nom)
                 for nom in ("Directeur", "Econome", "Assistant sanitaire", "Animateur")}
    lignes = [ligne_urssaf(fonctions["Directeur"], 15), ligne_urssaf(fonctions["Econome"], 15),
              ligne_urssaf(fonctions["Assistant sanitaire"], 15)]
    lignes += [ligne_urssaf(fonctions["Animateur"], 15) for _ in range(5)]

    resultat = utils_urssaf.Calculer(lignes, bareme)

    par_fonction = {detail["fonction"].nom: detail for detail in resultat["fonctions"]}
    assert par_fonction["Directeur"]["cotisation"] == decimal.Decimal("222.98")
    assert par_fonction["Econome"]["cotisation"] == decimal.Decimal("156.09")
    assert par_fonction["Assistant sanitaire"]["cotisation"] == decimal.Decimal("66.89")
    assert par_fonction["Animateur"]["nombre"] == 5
    assert par_fonction["Animateur"]["cotisation"] == decimal.Decimal("222.98")
    assert resultat["nbre_calcules"] == 8
    assert resultat["total"] == decimal.Decimal("668.94")


@pytest.mark.django_db
def test_les_personnes_non_calculables_sont_signalees(listes_par_defaut):
    bareme = BaremeUrssaf.objects.get(annee=2025)
    animateur = RegistrePersonnelFonction.objects.get(nom="Animateur")
    lignes = [RegistrePersonnelLigne(nom="SANS FONCTION"),
              RegistrePersonnelLigne(nom="SANS DATES", fonction=animateur)]

    resultat = utils_urssaf.Calculer(lignes, bareme)

    motifs = [exclusion["motif"] for exclusion in resultat["exclusions"]]
    assert motifs == ["Fonction non renseignée", "Dates d'arrivée et de départ incomplètes"]
    assert resultat["total"] == 0


@pytest.mark.django_db
def test_sans_bareme_le_calcul_est_neutre():
    resultat = utils_urssaf.Calculer([RegistrePersonnelLigne(nom="X")], None)

    assert resultat["bareme"] is None
    assert resultat["fonctions"] == []


@pytest.mark.django_db
def test_le_bareme_de_la_structure_prime_sur_le_bareme_commun(activite, listes_par_defaut):
    propre = BaremeUrssaf.objects.create(annee=2025, smic_horaire="12.00", taux_accident_travail="1.00",
                                         structure=activite.structure)

    assert utils_urssaf.Get_bareme(structure=activite.structure, annee=2026) == propre
    assert utils_urssaf.Get_bareme(structure=None, annee=2026).structure_id is None


@pytest.mark.django_db
def test_la_page_affiche_le_cout_urssaf(navigateur, activite, listes_par_defaut):
    navigateur.get(url_liste(activite))
    RegistrePersonnelLigne.objects.create(
        registre=RegistrePersonnel.objects.get(activite=activite), nom="SATTLER", ordre=1,
        fonction=RegistrePersonnelFonction.objects.get(nom="Directeur"),
        date_arrivee=datetime.date(2026, 7, 6), date_depart=datetime.date(2026, 7, 20))

    urssaf = navigateur.get(url_liste(activite)).context["urssaf"]

    assert urssaf["total"] == decimal.Decimal("222.98")
    assert urssaf["bareme"].annee == 2025


# --- Paramétrage et PDF ----------------------------------------------------------------

@pytest.mark.django_db
def test_les_listes_par_defaut_sont_celles_du_classeur(listes_par_defaut):
    assert RegistrePersonnelFonction.objects.filter(nom="Assistant sanitaire").exists()
    assert RegistrePersonnelQualification.objects.filter(code="D1234", categorie="direction").exists()
    # La colonne accolée du classeur (secourisme, baignade) est une catégorie à part
    assert RegistrePersonnelQualification.objects.filter(categorie="complementaire").count() == 2


@pytest.mark.django_db
def test_le_tableau_liste_les_personnes_du_registre(navigateur, activite, listes_par_defaut):
    navigateur.get(url_liste(activite))
    RegistrePersonnelLigne.objects.create(
        registre=RegistrePersonnel.objects.get(activite=activite), ordre=1,
        nom="KEHREN", nom_marital="PHILIPPOT", prenom="Manue", sexe="F", declare=True,
        date_arrivee=datetime.date(2026, 7, 6), date_depart=datetime.date(2026, 7, 19),
        fonction=RegistrePersonnelFonction.objects.get(nom="Directeur Adjoint"),
        qualification=RegistrePersonnelQualification.objects.get(code="DD", categorie="direction"))

    reponse = navigateur.get(url_liste(activite), HTTP_X_REQUESTED_WITH="XMLHttpRequest")

    assert reponse.status_code == 200
    donnees = reponse.json()["data"][0]
    ligne = " | ".join(str(valeur) for valeur in donnees.values())
    # Nom marital puis nom de naissance, comme dans le classeur
    assert "PHILIPPOT (KEHREN) Manue" in ligne
    assert "Directeur Adjoint" in ligne
    assert "DD" in ligne
    assert "14" in ligne  # nombre de jours, bornes incluses


PAGES_PARAMETRAGE = ["registre_personnel_fonctions_liste", "registre_personnel_fonctions_ajouter",
                     "registre_personnel_qualifications_liste", "registre_personnel_qualifications_ajouter",
                     "baremes_urssaf_liste", "baremes_urssaf_ajouter"]


@pytest.mark.django_db
@pytest.mark.parametrize("nom_url", PAGES_PARAMETRAGE)
def test_les_pages_de_parametrage_s_affichent_pour_le_staff(navigateur, nom_url):
    assert navigateur.get(reverse(nom_url)).status_code == 200


def utilisateur_non_staff(activite, codenames):
    """Un utilisateur ordinaire à qui on accorde explicitement les permissions demandées.

    Les tests tournent avec --nomigrations : le signal post_migrate ne passe pas, donc
    aucune Permission n'existe en base et il faut les créer à la main.
    """
    utilisateur = UtilisateurFactory(is_staff=False, is_superuser=False)
    utilisateur.structures.add(activite.structure)
    content_type = ContentType.objects.get_for_model(Utilisateur)
    for codename in codenames:
        permission, _ = Permission.objects.get_or_create(codename=codename, content_type=content_type,
                                                         defaults={"name": codename})
        utilisateur.user_permissions.add(permission)
    return utilisateur


@pytest.mark.django_db
@pytest.mark.parametrize("nom_url", PAGES_PARAMETRAGE)
def test_les_pages_de_parametrage_sont_refusees_hors_staff(client, activite, nom_url):
    # Le paramétrage est commun à toutes les structures : il reste réservé au staff,
    # même pour un utilisateur à qui la permission aurait été donnée par erreur.
    utilisateur = utilisateur_non_staff(activite, ["registre_personnel_fonctions_liste",
                                                   "registre_personnel_qualifications_liste",
                                                   "baremes_urssaf_liste"])
    client.force_login(utilisateur)

    assert client.get(reverse(nom_url)).status_code == 403


@pytest.mark.django_db
def test_le_registre_reste_accessible_hors_staff(client, activite):
    client.force_login(utilisateur_non_staff(activite, ["registre_personnel"]))

    assert client.get(url_liste(activite)).status_code == 200


@pytest.mark.django_db
def test_les_pages_de_modification_et_de_suppression_s_affichent(navigateur, activite):
    navigateur.get(url_liste(activite))
    ligne = RegistrePersonnelLigne.objects.create(registre=RegistrePersonnel.objects.get(activite=activite),
                                                  nom="PECHE", prenom="Chloé", ordre=1)

    for nom_url in ("registre_personnel_modifier", "registre_personnel_supprimer"):
        reponse = navigateur.get(reverse(nom_url, kwargs={"categorie": activite.pk, "pk": ligne.pk}))
        assert reponse.status_code == 200, nom_url


@pytest.mark.django_db
def test_une_ligne_d_un_autre_registre_est_introuvable(navigateur, activite, utilisateur):
    autre_activite = ActiviteFactory()
    utilisateur.structures.add(autre_activite.structure)
    navigateur.get(url_liste(autre_activite))
    ligne = RegistrePersonnelLigne.objects.create(registre=RegistrePersonnel.objects.get(activite=autre_activite),
                                                 nom="KARZELEK", ordre=1)

    reponse = navigateur.get(reverse("registre_personnel_modifier",
                                     kwargs={"categorie": activite.pk, "pk": ligne.pk}))

    assert reponse.status_code == 404


@pytest.mark.django_db
def test_le_pdf_est_genere(navigateur, activite):
    cache.delete("organisateur")
    OrganisateurFactory(pk=1)
    navigateur.get(url_liste(activite))
    RegistrePersonnelLigne.objects.create(registre=RegistrePersonnel.objects.get(activite=activite),
                                          nom="SATTLER", prenom="Noé", sexe="M", ordre=1)

    reponse = navigateur.get(reverse("registre_personnel_pdf", kwargs={"categorie": activite.pk}))

    assert reponse.status_code == 302
    assert reponse["Location"].endswith(".pdf")


# --- Cloisonnement et entrées invalides ---------------------------------------------------

@pytest.mark.django_db
def test_un_individu_d_une_autre_structure_ne_peut_pas_etre_rapatrie(navigateur, activite):
    etranger = membre_d_une_famille_inscrite(ActiviteFactory(), nom="SECRET", secu="1 23 45")
    navigateur.get(url_liste(activite))
    url = reverse("registre_personnel_ajouter", kwargs={"categorie": activite.pk})

    assert navigateur.get("%s?individu=%s" % (url, etranger.pk)).status_code == 404
    reponse = navigateur.post("%s?individu=%s" % (url, etranger.pk), {"nom": "SECRET", "ordre": 1})
    assert reponse.status_code == 404
    assert not RegistrePersonnelLigne.objects.exists()


@pytest.mark.parametrize("valeur", ["abc", "999999"])
@pytest.mark.django_db
def test_un_individu_invalide_renvoie_404(navigateur, activite, valeur):
    navigateur.get(url_liste(activite))
    url = reverse("registre_personnel_ajouter", kwargs={"categorie": activite.pk})

    assert navigateur.get("%s?individu=%s" % (url, valeur)).status_code == 404
    assert navigateur.post("%s?individu=%s" % (url, valeur), {"nom": "X", "ordre": 1}).status_code == 404


@pytest.mark.django_db
def test_le_numero_d_ordre_suit_le_plus_grand_apres_une_suppression(navigateur, activite):
    navigateur.get(url_liste(activite))
    registre = RegistrePersonnel.objects.get(activite=activite)
    RegistrePersonnelLigne.objects.create(registre=registre, nom="A", ordre=1)
    RegistrePersonnelLigne.objects.create(registre=registre, nom="C", ordre=3)

    reponse = navigateur.get(reverse("registre_personnel_ajouter", kwargs={"categorie": activite.pk}))

    assert reponse.context["form"].initial["ordre"] == 4


@pytest.mark.django_db
def test_le_pdf_supporte_les_caracteres_de_balisage(navigateur, activite):
    cache.delete("organisateur")
    OrganisateurFactory(pk=1)
    activite.nom = "Camp <été> & co"
    activite.save()
    navigateur.get(url_liste(activite))
    RegistrePersonnelLigne.objects.create(registre=RegistrePersonnel.objects.get(activite=activite),
                                          nom="a <b", prenom="<i>", adresse="1 < 2 & 3", ordre=1)

    reponse = navigateur.get(reverse("registre_personnel_pdf", kwargs={"categorie": activite.pk}))

    assert reponse.status_code == 302
    assert reponse["Location"].endswith(".pdf")


@pytest.mark.django_db
def test_sans_bareme_pour_l_annee_le_message_le_precise(client, activite):
    BaremeUrssaf.objects.create(annee=2030, smic_horaire=decimal.Decimal("12"))
    client.force_login(utilisateur_non_staff(activite, ["registre_personnel"]))

    reponse = client.get(url_liste(activite))
    contenu = reponse.content.decode()

    assert reponse.context["urssaf"]["bareme"] is None
    assert "2026 ou une année antérieure" in contenu
    # Le lien de création mène à une page réservée au staff : il n'est pas proposé
    assert reverse("baremes_urssaf_ajouter") not in contenu
