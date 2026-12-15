# -*- coding: utf-8 -*-
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

"""Campagne de vérification des fiches par les familles.

La règle du site : une fiche doit être vérifiée au plus tard N jours avant le début de
l'activité. La campagne s'ouvre un peu avant cette échéance, relance à intervalle régulier,
et continue de relancer tant que la vérification manque, jusqu'au début du séjour.

Les réglages sont globaux (Parametre avec utilisateur=None) ; seule la bascule automatique
ou manuelle se décide activité par activité (Activite.verification_auto).
"""

import datetime
import logging

from django.conf import settings
from django.db.models import Q
from django.urls import reverse

from core.models import Activite, Destinataire, Inscription, Mail, Organisateur
from core.utils import utils_parametres

logger = logging.getLogger(__name__)

CATEGORIE = "verification_fiches"

CORPS_DEMANDE_DEFAUT = (
    "<p>Bonjour,</p>"
    "<p>Le séjour <b>{activite}</b> commence le {date_debut}. Nous avons besoin que vous vérifiiez "
    "les informations personnelles de {prenoms} avant le <b>{echeance}</b>.</p>"
    "<p>Rendez-vous sur votre espace famille : <a href='{lien}'>{lien}</a></p>"
    "<p>Merci et bonne journée,<br>L'équipe {organisateur}</p>"
)
CORPS_RELANCE_DEFAUT = (
    "<p>Bonjour,</p>"
    "<p>Les informations personnelles de {prenoms} n'ont pas encore été vérifiées pour le séjour "
    "<b>{activite}</b>. La date limite est le <b>{echeance}</b>.</p>"
    "<p>Rendez-vous sur votre espace famille : <a href='{lien}'>{lien}</a></p>"
    "<p>Merci et bonne journée,<br>L'équipe {organisateur}</p>"
)
CORPS_RETARD_DEFAUT = (
    "<p>Bonjour,</p>"
    "<p>La date limite du <b>{echeance}</b> est dépassée et les informations personnelles de "
    "{prenoms} ne sont toujours pas vérifiées pour le séjour <b>{activite}</b>, qui commence "
    "le {date_debut}.</p>"
    "<p>Merci de le faire au plus vite sur votre espace famille : <a href='{lien}'>{lien}</a></p>"
    "<p>Bonne journée,<br>L'équipe {organisateur}</p>"
)

PARAMETRES_DEFAUT = {
    # Désactivé tant que le staff n'a pas relu les textes : à la première exécution, la
    # campagne écrirait sinon à toutes les familles dont le séjour est proche.
    "actif": False,
    # Jours avant le début de l'activité où la vérification est exigée
    "delai_echeance": 14,
    # Jours avant l'échéance où la campagne s'ouvre et où part le premier message
    "ouverture": 30,
    "cadence_relance": 7,
    "cadence_relance_retard": 3,
    "objet_demande": "Vérification des informations de {prenoms}",
    "corps_demande": CORPS_DEMANDE_DEFAUT,
    "objet_relance": "Rappel : vérification des informations de {prenoms}",
    "corps_relance": CORPS_RELANCE_DEFAUT,
    "objet_retard": "En retard : vérification des informations de {prenoms}",
    "corps_retard": CORPS_RETARD_DEFAUT,
}


def Get_parametres():
    return utils_parametres.Get_categorie(categorie=CATEGORIE, utilisateur=None, parametres=dict(PARAMETRES_DEFAUT))


def Set_parametres(valeurs):
    utils_parametres.Set_categorie(categorie=CATEGORIE, utilisateur=None, parametres=valeurs)


def Echeance(activite, parametres=None):
    """ Date limite de vérification pour une activité, ou None si elle n'a pas de date de début """
    if not activite or not activite.date_debut:
        return None
    parametres = parametres or Get_parametres()
    return activite.date_debut - datetime.timedelta(days=int(parametres["delai_echeance"]))


def Date_ouverture(activite, parametres=None):
    """ Date à partir de laquelle la campagne peut s'ouvrir """
    parametres = parametres or Get_parametres()
    echeance = Echeance(activite, parametres)
    if not echeance:
        return None
    return echeance - datetime.timedelta(days=int(parametres["ouverture"]))


def Statut(inscription, parametres=None, aujourdhui=None):
    """ Etat de la vérification d'une inscription.

    "verifiee"    : la famille a validé, ou rien ne lui a été demandé
    "non_ouverte" : l'échéance est encore loin, la campagne n'a pas commencé
    "en_attente"  : demandée, échéance pas encore atteinte
    "en_retard"   : demandée, échéance dépassée
    """
    aujourdhui = aujourdhui or datetime.date.today()
    parametres = parametres or Get_parametres()

    if not inscription.besoin_certification:
        return "verifiee"

    echeance = Echeance(inscription.activite, parametres)
    if echeance and aujourdhui > echeance:
        return "en_retard"
    return "en_attente"


def Activites_a_traiter(aujourdhui=None, parametres=None):
    """ Activités en mode automatique dont la campagne est ouverte et le séjour pas terminé """
    aujourdhui = aujourdhui or datetime.date.today()
    parametres = parametres or Get_parametres()

    # Activite.objects exclut déjà les activités archivées (l'archivage passe actif à faux)
    conditions = Q(verification_auto=True) & Q(date_debut__isnull=False)
    # Uniquement les séjours à venir : une fois commencés, relancer n'a plus d'intérêt
    conditions &= Q(date_debut__gte=aujourdhui)
    activites = []
    for activite in Activite.objects.filter(conditions):
        ouverture = Date_ouverture(activite, parametres)
        if ouverture and ouverture <= aujourdhui:
            activites.append(activite)
    return activites


def Inscriptions_a_relancer(activite, aujourdhui=None, parametres=None):
    """ Inscriptions dont la relance est due aujourd'hui.

    La cadence protège les familles : tant que le délai n'est pas écoulé depuis le dernier
    envoi, on ne renvoie rien, quel que soit le nombre de passages de la tâche.
    """
    aujourdhui = aujourdhui or datetime.date.today()
    parametres = parametres or Get_parametres()
    echeance = Echeance(activite, parametres)
    en_retard = bool(echeance and aujourdhui > echeance)
    cadence = int(parametres["cadence_relance_retard"] if en_retard else parametres["cadence_relance"])

    a_relancer = []
    for inscription in Inscription.objects.filter(activite=activite, besoin_certification=True).select_related("individu", "famille"):
        dernier_envoi = inscription.verification_derniere_relance or inscription.verification_demandee_le
        if not dernier_envoi:
            a_relancer.append(inscription)
            continue
        if (aujourdhui - dernier_envoi.date()).days >= cadence:
            a_relancer.append(inscription)
    return a_relancer


def Inscriptions_a_ouvrir(activite):
    """ Inscriptions pour lesquelles la vérification n'a pas encore été demandée """
    return list(Inscription.objects.filter(activite=activite, besoin_certification=False,
                                           verification_demandee_le__isnull=True)
                .select_related("individu", "famille"))


def Grouper_par_famille(inscriptions):
    """ Un seul message par famille : une famille de trois enfants recevait trois mails """
    familles = {}
    for inscription in inscriptions:
        familles.setdefault(inscription.famille, []).append(inscription)
    return familles


def Get_lien_portail(request=None):
    """ Adresse du portail famille, déduite du site lui-même.

    Avec une requête on prend l'URL réellement servie ; la tâche planifiée n'en a pas,
    on retombe alors sur le premier hôte déclaré qui ne soit pas une adresse locale
    (même principe que utils_email.Get_contexte_portail).
    """
    if request:
        return request.build_absolute_uri(reverse("portail_accueil"))
    hotes = [hote for hote in settings.ALLOWED_HOSTS if hote not in ("localhost", "127.0.0.1", "*")]
    if not hotes:
        logger.warning("Vérification des fiches : aucun hôte public dans ALLOWED_HOSTS, lien absent du message.")
        return ""
    return "https://%s%s" % (hotes[0], reverse("portail_accueil"))


def Get_contexte(famille, inscriptions, parametres, organisateur=None, request=None):
    activite = inscriptions[0].activite
    echeance = Echeance(activite, parametres)
    prenoms = ", ".join(sorted({inscription.individu.prenom for inscription in inscriptions if inscription.individu}))
    return {
        "famille": famille.nom if famille else "",
        "prenoms": prenoms,
        "activite": activite.nom,
        "date_debut": activite.date_debut.strftime("%d/%m/%Y") if activite.date_debut else "",
        "echeance": echeance.strftime("%d/%m/%Y") if echeance else "",
        "lien": Get_lien_portail(request),
        "organisateur": (organisateur.nom if organisateur else ""),
    }


def Formater(gabarit, contexte):
    """ Remplace les variables sans jamais lever d'erreur sur un gabarit mal saisi """
    texte = gabarit or ""
    for cle, valeur in contexte.items():
        texte = texte.replace("{%s}" % cle, str(valeur))
    return texte


def Get_adresse_exp(activite):
    """ Adresse d'expédition de la structure qui porte l'activité.

    Les familles reçoivent ainsi un message venant de la structure qui organise le séjour,
    et peuvent répondre à la bonne boîte. En automatique il n'y a pas d'utilisateur
    connecté, donc on ne peut pas se rabattre sur request.user.adresse_exp.
    """
    structure = activite.structure if activite else None
    if structure and structure.adresse_exp_id:
        return structure.adresse_exp
    return None


def Envoyer(famille, inscriptions, modele, parametres, request=None, organisateur=None):
    """ Crée et envoie un message à une famille. Renvoie True si l'envoi a réussi.

    modele vaut "demande", "relance" ou "retard".
    """
    from outils.utils import utils_email

    if not famille or not famille.mail:
        return False

    activite = inscriptions[0].activite
    adresse_exp = Get_adresse_exp(activite)
    if not adresse_exp:
        logger.warning("Vérification des fiches : la structure %s n'a pas d'adresse d'expédition.",
                       activite.structure if activite else "?")
        return False

    contexte = Get_contexte(famille, inscriptions, parametres, organisateur, request)
    mail = Mail.objects.create(
        categorie="saisie_libre",
        objet=Formater(parametres.get("objet_%s" % modele), contexte),
        html=Formater(parametres.get("corps_%s" % modele), contexte),
        adresse_exp=adresse_exp,
        selection="NON_ENVOYE",
        utilisateur=request.user if request else None,
    )
    destinataire = Destinataire.objects.create(categorie="famille", famille=famille, adresse=famille.mail)
    mail.destinataires.add(destinataire)
    return bool(utils_email.Envoyer_model_mail(idmail=mail.pk, request=request))


def Traiter_activite(activite, aujourdhui=None, parametres=None, request=None, organisateur=None):
    """ Ouvre la campagne si besoin puis envoie les relances dues. Renvoie un compte-rendu. """
    aujourdhui = aujourdhui or datetime.date.today()
    parametres = parametres or Get_parametres()
    organisateur = organisateur or Organisateur.objects.first()
    # L'horodatage suit la date de traitement : sinon la cadence se calcule entre deux
    # dates incohérentes dès que l'appelant simule un autre jour.
    maintenant = datetime.datetime.combine(aujourdhui, datetime.datetime.now().time())
    echeance = Echeance(activite, parametres)
    en_retard = bool(echeance and aujourdhui > echeance)

    bilan = {"ouvertures": 0, "relances": 0, "envois": 0, "echecs": 0, "sans_email": []}

    # Ouverture : on marque le besoin, puis on envoie en une seule fois par famille
    nouvelles = Inscriptions_a_ouvrir(activite)
    for famille, inscriptions in Grouper_par_famille(nouvelles).items():
        envoye = Envoyer(famille, inscriptions, "demande", parametres, request, organisateur)
        for inscription in inscriptions:
            inscription.besoin_certification = True
            inscription.verification_demandee_le = maintenant
            inscription.verification_nbre_relances = 0
            inscription.save()
            bilan["ouvertures"] += 1
        if envoye:
            bilan["envois"] += 1
        else:
            bilan["echecs"] += 1
            bilan["sans_email"].append(str(famille))

    # Relances des demandes déjà ouvertes
    deja_ouvertes = [i for i in Inscriptions_a_relancer(activite, aujourdhui, parametres)
                     if i.pk not in {n.pk for n in nouvelles}]
    for famille, inscriptions in Grouper_par_famille(deja_ouvertes).items():
        envoye = Envoyer(famille, inscriptions, "retard" if en_retard else "relance", parametres, request, organisateur)
        for inscription in inscriptions:
            inscription.verification_derniere_relance = maintenant
            inscription.verification_nbre_relances = (inscription.verification_nbre_relances or 0) + 1
            inscription.save()
            bilan["relances"] += 1
        if envoye:
            bilan["envois"] += 1
        else:
            bilan["echecs"] += 1
            bilan["sans_email"].append(str(famille))

    return bilan


def Traiter(aujourdhui=None, parametres=None):
    """ Passage quotidien sur toutes les activités en mode automatique """
    parametres = parametres or Get_parametres()
    if not parametres.get("actif"):
        logger.debug("Vérification des fiches : campagne désactivée dans le paramétrage.")
        return {"activites": 0, "ouvertures": 0, "relances": 0, "envois": 0, "echecs": 0}

    aujourdhui = aujourdhui or datetime.date.today()
    organisateur = Organisateur.objects.first()
    total = {"activites": 0, "ouvertures": 0, "relances": 0, "envois": 0, "echecs": 0}

    for activite in Activites_a_traiter(aujourdhui, parametres):
        bilan = Traiter_activite(activite, aujourdhui, parametres, organisateur=organisateur)
        total["activites"] += 1
        for cle in ("ouvertures", "relances", "envois", "echecs"):
            total[cle] += bilan[cle]
        logger.debug("Vérification des fiches : %s -> %s", activite.nom, bilan)

    logger.debug("Vérification des fiches : %s", total)
    return total
