# -*- coding: utf-8 -*-
#  Distribué sous licence GNU GPL.

"""
Export anonymisé de la base et des médias pour le développement.

Principe : refus par défaut. Tout champ texte, fichier ou chiffré est remplacé, sauf s'il figure
dans CONSERVER. Un champ ajouté plus tard à un modèle est donc anonymisé sans rien faire ici.
"""

import calendar, datetime, io, json, os, pathlib, random, re, shutil, sqlite3, subprocess, sys, time, zipfile
from decimal import Decimal
from django.apps import apps
from django.conf import settings
from django.contrib.auth.hashers import make_password
from django.db import connection, models, transaction
from django_cryptography.fields import EncryptedMixin
from django_cryptography.utils.crypto import FernetBytes
from PIL import Image, ImageDraw, ImageFont
from reportlab.pdfgen import canvas

MOT_DE_PASSE = "sacadoc-dev"

# A côté de la base : volume persistant du conteneur, jamais servi publiquement contrairement à MEDIA_ROOT
REP_EXPORT = os.path.join(os.path.dirname(os.path.abspath(settings.DATABASES["default"]["NAME"])), "export_anonymise")
CHEMIN_ARCHIVE = os.path.join(REP_EXPORT, "export.zip")
CHEMIN_JOURNAL = os.path.join(REP_EXPORT, "export.log")
DUREE_MAX = 3600  # Au-delà, un export est considéré comme interrompu

NOMS = """MARTIN BERNARD THOMAS PETIT ROBERT RICHARD DURAND DUBOIS MOREAU LAURENT SIMON MICHEL LEFEBVRE LEROY ROUX
DAVID BERTRAND MOREL FOURNIER GIRARD BONNET DUPONT LAMBERT FONTAINE ROUSSEAU VINCENT MULLER LEFEVRE FAURE ANDRE MERCIER
BLANC GUERIN BOYER GARNIER CHEVALIER FRANCOIS LEGRAND GAUTHIER GARCIA PERRIN ROBIN CLEMENT MORIN NICOLAS HENRY ROUSSEL
MATHIEU GAUTIER MASSON MARCHAND DUVAL DENIS DUMONT MARIE LEMAIRE NOEL MEYER DUFOUR MEUNIER""".split()
PRENOMS = {
    "M": """Adam Alexandre Antoine Arthur Baptiste Benjamin Clément David Émile Florian Gabriel Hugo Jules Julien Léo
        Louis Lucas Mathis Maxime Nathan Nicolas Noé Olivier Paul Pierre Raphaël Samuel Simon Théo Victor""".split(),
    "F": """Alice Anaïs Anna Camille Caroline Céline Chloé Clara Élise Emma Eva Inès Jeanne Julie Juliette Laura Léa
        Léna Louise Lucie Manon Marie Mathilde Nina Pauline Rose Sarah Sophie Valérie Zoé""".split(),
}
VILLES = [("75012", "PARIS"), ("69003", "LYON"), ("13005", "MARSEILLE"), ("31000", "TOULOUSE"), ("44000", "NANTES"),
          ("67000", "STRASBOURG"), ("35000", "RENNES"), ("59000", "LILLE"), ("33000", "BORDEAUX"), ("21000", "DIJON")]

# Tables vidées : journaux, sessions, jetons, messages envoyés, et contenus nominatifs sans intérêt une fois neutralisés
APPS_VIDEES = ["admin", "sessions", "axes", "django_summernote"]
MODELES_VIDES = ["Historique", "FiltreListe", "TokenHA", "Mail", "Destinataire", "DestinataireSMS", "SMS", "PieceJointe",
                 "DocumentJoint", "PortailRenseignement", "Attestationdoc", "AttestationFiscale", "ModeleWord"]

# Champs texte conservés ("*" = tout le modèle). Les emails et téléphones y sont quand même remplacés.
CONSERVER = {
    # Référentiels
    **dict.fromkeys([
        "contenttypes.ContentType", "auth.Permission", "auth.Group", "CategorieInformation", "CategorieTravail",
        "NiveauScolaire", "Regime", "Caisse", "TypePiece", "TypeQuotient", "Vacance", "Ferie", "Secteur", "TypeMaladie",
        "TypeDeduction", "TypeAllergie", "TypeDispmed", "TypeSieste", "TypeVaccin", "Classe", "TypeCotisation",
        "UniteCotisation", "NoteCategorie", "ListeDiffusion", "RegimeAlimentaire", "MenuCategorie", "MenuLegende",
        "TypeConsentement", "Groupe", "Unite", "UniteRemplissage", "CategorieTarif", "NomTarif", "ModelePrestation",
        "TarifLigne", "CombiTarif", "CategorieCompteInternet", "LotFactures", "PrefixeFacture", "PortailChamp",
        "ComptaAnalytique", "ComptaCompteComptable", "ComptaCategorie", "TypeQualificationCollaborateur",
        "TypePosteCollaborateur", "TypePieceCollaborateur", "TransportLigne", "TransportArret", "QuestionnaireQuestion",
        "SondageQuestion", "ModeReglement", "QuestionStandard", "RegistrePersonnelFonction", "RegistrePersonnelQualification",
    ], "*"),
    # Paramétrage
    "Structure": ["nom"], "Organisateur": ["nom"], "Ecole": ["nom"], "Emetteur": ["nom"], "CompteBancaire": ["nom"],
    "CategorieProduit": ["nom"], "Produit": ["nom"], "TypeGroupeActivite": ["nom"], "GroupeCollaborateurs": ["nom"],
    "TypeEvenementCollaborateur": ["nom"], "TransportCompagnie": ["nom"], "TransportLieu": ["nom"],
    "TarifProduit": ["label_prestation", "code_compta"], "Evenement": ["nom"], "PortailPeriode": ["nom"],
    "Activite": ["nom", "abrege", "code_comptable", "code_analytique", "portail_reservations_limite",
                 "code_produit_local", "service1", "service2"],
    "Tarif": ["forfait_duree", "options", "code_compta", "date_facturation", "label_prestation", "penalite_label"],
    "ModeleDocument": ["nom"], "ModeleEmail": ["nom"], "ModeleSMS": ["nom"], "ModeleImpression": ["nom"],
    "Parametre": ["categorie", "nom", "parametre"], "PortailParametre": ["code", "valeur"],
    "Aide": ["nom"], "Album": ["code"], "Sondage": ["code"], "Registre": ["date_seance"], "Tache_recurrente": ["recurrence"],
    # Champs techniques : codes et listes d'identifiants relus par l'application
    "Utilisateur": ["categorie"], "Transport": ["mode"],
    "Prestation": ["code_compta", "code_analytique", "code_produit_local"],
    "Facture": ["activites", "individus", "prestations", "modelimp"],
    "Attestation": ["activites", "individus", "filtre_prestations", "exclusions_prestations"],
    "Devis": ["activites", "individus"], "Rappel": ["activites", "prestations"],
    "Paiement": ["saisie", "resultrans", "dattrans", "heurtrans", "systeme_paiement", "resultat", "ventilation"],
}
CONSERVER_PARTOUT = ["couleur", "etat"]

# Données sensibles redistribuées entre individus : les volumes restent réalistes mais le lien avec la personne est rompu
TABLES_REDISTRIBUEES = ["Individu_regimes_alimentaires", "Individu_maladies", "Individu_allergies", "Individu_dispmed",
                        "Vaccin", "Information", "Traitement"]

# Seuls ces types sont recopiés tels quels ; un type inconnu fait échouer l'export
TYPES_NEUTRES = (models.AutoField, models.BooleanField, models.IntegerField, models.DecimalField, models.FloatField,
                 models.DateField, models.TimeField, models.DurationField)

REGEX_EMAIL = re.compile(r"[\w.+-]+@[\w-]+(?:\.[\w-]+)+")
REGEX_TELEPHONE = re.compile(r"(?<!\d)(?:(?:\+|00)33[\s.-]?(?:\(0\))?|0)[\s.-]?[1-9](?:[\s.-]?\d{2}){4}(?!\d)")
REGEX_VALEUR_SIMPLE = re.compile(r"^(True|False|None|-?\d{1,4}(\.\d+)?)?$")


class AnonymisationImpossible(Exception):
    pass


def Get_nom_modele(modele):
    return modele._meta.label.replace("core.", "")

def Get_modeles():
    """ Tous les modèles ayant une table, tables de liaison comprises """
    return [m for m in apps.get_models(include_auto_created=True) if m._meta.managed and not m._meta.proxy]

def Is_vide(modele):
    return modele._meta.app_label in APPS_VIDEES or Get_nom_modele(modele) in MODELES_VIDES

def Is_conserve(champ):
    regle = CONSERVER.get(Get_nom_modele(champ.model), [])
    return regle == "*" or champ.name in regle or champ.name in CONSERVER_PARTOUT

def Get_champs(modele):
    """ Champs du modèle à réécrire """
    champs = []
    for champ in modele._meta.local_fields:
        if champ.is_relation:
            continue
        if not isinstance(champ, EncryptedMixin):
            # Le code civil des pays et nationalités rares suffit à identifier quelqu'un
            if champ.name in ("idnationalite", "idpays_naiss", "moteur"):
                champs.append(champ)
                continue
            if isinstance(champ, TYPES_NEUTRES) or champ.choices:
                continue
        if not isinstance(champ, (EncryptedMixin, models.CharField, models.TextField, models.FileField)):
            raise AnonymisationImpossible("Type de champ non géré : %s (%s)" % (champ, type(champ).__name__))
        champs.append(champ)
    return champs


# ------------------------------------------- Valeurs de remplacement -------------------------------------------

def Telephone(pk):
    """ Tranche 06 39 98 réservée par l'ARCEP aux oeuvres de fiction """
    return "06.39.98.%02d.%02d." % (pk // 100 % 100, pk % 100)

def Email(champ, pk):
    return "%s%d@example.org" % (champ.model._meta.model_name, pk)

def Nettoyer(texte):
    return REGEX_TELEPHONE.sub(Telephone(0), REGEX_EMAIL.sub("contact@example.org", texte))

def Texte_modele(texte):
    """ Remplace le texte d'un modèle de document en gardant ses mots-clés de fusion """
    return " ".join(["Texte anonymisé"] + re.findall(r"\{[A-Z0-9_]+\}", texte))

def Json_modele(valeur, cle=""):
    if isinstance(valeur, dict):
        return {k: Json_modele(v, k) for k, v in valeur.items()}
    if isinstance(valeur, list):
        return [Json_modele(v, cle) for v in valeur]
    if isinstance(valeur, str):
        if cle == "src":
            return valeur if valeur.startswith("/static/") else "/static/images/femme.png"
        if cle in ("text", "nom") or cle.startswith("texte") or len(valeur) > 60:
            return Texte_modele(valeur) if valeur else valeur
        return Nettoyer(valeur)
    return valeur

def Date_naissance(date):
    """ Garde l'année pour que les tranches d'âge restent cohérentes """
    jour = datetime.date(date.year, 1, 1) + datetime.timedelta(days=random.randrange(365 + calendar.isleap(date.year)))
    return min(jour, datetime.date.today())

def Contenu_fichier(extension, lignes):
    tampon = io.BytesIO()
    formats = {"jpg": "JPEG", "jpeg": "JPEG", "png": "PNG", "gif": "GIF", "bmp": "BMP", "webp": "WEBP"}
    if extension in formats:
        # Niveaux de gris et qualité basse : seule la lisibilité du texte compte, pas le poids
        image = Image.new("L", (500, 300), 230)
        ImageDraw.Draw(image).multiline_text((20, 90), "\n".join(lignes), fill=0, font=ImageFont.load_default(size=22), spacing=15)
        image.save(tampon, formats[extension], quality=30)
    elif extension == "pdf":
        page = canvas.Canvas(tampon, pageCompression=0)  # Le zip compresse déjà
        for num, ligne in enumerate(lignes):
            page.drawString(60, 750 - num * 25, ligne)
        page.save()
    else:
        tampon.write("\n".join(lignes).encode())
    return tampon.getvalue()


class SansChiffrement:
    """ Remplace le chiffrement des champs : l'export ne dépend d'aucune clé, Importer les chiffre avec celle du poste """
    def encrypt(self, data):
        return data

    def decrypt(self, data, ttl=None):
        return data


class Anonymiseur:
    def __init__(self, archive):
        self.archive = archive
        self.mot_de_passe = make_password(MOT_DE_PASSE)
        self.fichiers = {}  # {champ: [(pk, chemin, extension), ...]}

    def Charger_references(self):
        from core.data import data_civilites
        from core.models import Famille, Individu, QuestionnaireReponse, Rattachement, SondageReponse
        self.famille_utilisateur = dict(Famille.objects.filter(utilisateur__isnull=False).values_list("utilisateur_id", "pk"))
        self.famille_individu = dict(Rattachement.objects.order_by("-pk").values_list("individu_id", "famille_id"))
        self.foyers = dict(Individu.objects.filter(adresse_auto__isnull=False).values_list("pk", "adresse_auto"))
        self.sexes = {pk: data_civilites.GetDictCivilites()[civilite]["sexe"] for pk, civilite in Individu.objects.values_list("pk", "civilite")}
        self.controles = {modele: dict(modele.objects.values_list("pk", "question__controle")) for modele in (QuestionnaireReponse, SondageReponse)}

    def Get_valeur(self, champ, pk, valeur, champ_nom):
        """ Renvoie la valeur à écrire dans l'export """
        modele, nom = champ_nom
        if nom in ("idnationalite", "idpays_naiss"):
            return None
        if nom == "moteur":
            # Aucun mail ne doit pouvoir partir depuis une base de dev
            return "console" if modele == "AdresseMail" else valeur
        if modele == "Utilisateur" and nom == "password":
            return self.mot_de_passe
        if not valeur and valeur != 0:
            return valeur

        if isinstance(champ, models.FileField):
            return self.Creer_fichier(champ, pk, valeur)
        if Is_conserve(champ):
            return Nettoyer(valeur)

        # Comptes
        if modele == "Utilisateur" and nom == "username":
            return "famille%d" % self.famille_utilisateur[pk] if pk in self.famille_utilisateur else "utilisateur%d" % pk
        if modele == "Famille":
            if nom == "internet_identifiant":
                return "famille%d" % pk
            if nom == "internet_mdp":
                return "*****"
            if nom == "internet_secquest":
                return valeur if re.match(r"^datenaiss_\d+$", valeur) else None
            if nom.endswith("_adresses"):
                return "##".join(partie if re.match(r"^\d+;(perso|travail);$", partie) else ";;%s" % Email(champ, pk) for partie in valeur.split("##"))
            if nom in ("mail", "mobile", "code_compta"):
                return None  # Recalculés par Famille.Maj_infos

        # Modèles de documents et réponses aux questionnaires
        if (modele, nom) in (("ModeleDocument", "objets"), ("ModeleImpression", "options")):
            return json.dumps(Json_modele(json.loads(valeur)))
        if modele.startswith("Modele") or modele == "MessageFacture":
            return Texte_modele(valeur)[:champ.max_length]
        if champ.model in self.controles and self.controles[champ.model][pk].startswith("liste_"):
            return Nettoyer(valeur)

        # Personnes et coordonnées
        if isinstance(valeur, datetime.date):
            return Date_naissance(valeur)
        if isinstance(valeur, Decimal):
            return Decimal(random.randint(200, 2500))
        if nom in ("secu", "num_secu"):
            return ""
        if nom in ("prenom", "first_name"):
            return random.choice(PRENOMS.get(self.sexes.get(pk) if modele == "Individu" else None) or PRENOMS["F"] + PRENOMS["M"])
        if modele == "Individu" and nom == "nom":
            return NOMS[self.famille_individu.get(pk, pk) % len(NOMS)]
        if nom in ("nom_jfille", "nom_marital", "surnom", "last_name", "individu_nom", "facturation_nom", "dft_titulaire") or (nom == "nom" and modele in (
                "Famille", "Collaborateur", "Contact", "ContactUrgence", "Medecin", "ResponsableActivite", "Payeur", "ComptaTiers",
                "RegistrePersonnelLigne")):
            return random.choice(NOMS)
        if isinstance(champ, models.EmailField) or "mail" in nom:
            return Email(champ, pk)
        if re.search(r"(^|_)(tel|fax|mobile|telephone)(_|$)", nom):
            return Telephone(pk)
        foyer = self.foyers.get(pk, pk) if modele == "Individu" else pk
        if re.search(r"(^|_)rue(_|$)", nom) or nom == "adresse":
            return "%d rue des Lilas" % (foyer % 200 + 1)
        if re.search(r"(^|_)cp(_|$)", nom) or nom == "code_postal":
            return VILLES[foyer % len(VILLES)][0]
        if re.search(r"(^|_)ville(_|$)", nom):
            return VILLES[foyer % len(VILLES)][1]
        if "iban" in nom and nom != "cle_iban":
            return "FR7630006000011234567890189"  # IBAN d'exemple public
        if nom == "bic":
            return "AGRIFRPP"
        if nom.startswith("num"):
            return str(pk)[-champ.max_length:]

        # Par défaut : le pk en tête garantit l'unicité même si le texte est tronqué
        return ("%d %s anonymisé" % (pk, champ.verbose_name))[:champ.max_length]

    def Creer_fichier(self, champ, pk, valeur):
        """ Le fichier d'origine n'est jamais lu : Generer_fichiers en crée un de même format à ce chemin """
        extension = os.path.splitext(valeur)[1][1:].lower()
        if not re.match(r"^[a-z0-9]{1,5}$", extension):
            extension = "txt"
        chemin = "%s/%d_%s.%s" % (champ.model._meta.db_table, pk, champ.name, extension)
        self.fichiers.setdefault(champ, []).append((pk, chemin, extension))
        return chemin

    def Generer_fichiers(self):
        """ Crée les fichiers avec leur type et le nom de la personne. A appeler une fois toute la base anonymisée. """
        for champ, fichiers in self.fichiers.items():
            noms_champs = {f.name for f in champ.model._meta.local_fields}
            personnes = [nom for nom in ("individu", "collaborateur", "famille") if nom in noms_champs]
            relations = personnes + (["type_piece"] if "type_piece" in noms_champs else [])
            # select_related(None) désactive les jointures
            objets = champ.model._base_manager.select_related(*relations or [None]).in_bulk()
            for pk, chemin, extension in fichiers:
                objet = objets.get(pk)  # None si une clé étrangère est orpheline
                type_piece = getattr(objet, "type_piece", None)
                type_document = type_piece.nom if type_piece else "%s (%s)" % (champ.model._meta.verbose_name, champ.verbose_name)
                personne = next((getattr(objet, nom) for nom in personnes if getattr(objet, nom, None)), None)
                if Get_nom_modele(champ.model) in ("Individu", "Collaborateur"):
                    personne = objet
                lignes = [type_document[:1].upper() + type_document[1:], str(personne or getattr(objet, "nom", None) or "N°%d" % pk), "Document fictif"]
                self.archive.writestr("media/%s" % chemin, Contenu_fichier(extension, lignes))

    def Traiter_modele(self, modele, curseur):
        champs = Get_champs(modele)
        if not champs:
            return
        # _base_manager : certains managers par défaut (Structure) masquent les lignes inactives
        lignes = list(modele._base_manager.values_list("pk", *[champ.name for champ in champs]))
        nom_modele = Get_nom_modele(modele)
        for champ in champs:
            if isinstance(champ, EncryptedMixin):
                champ._fernet = SansChiffrement()
        sql = "UPDATE %s SET %s WHERE %s = %%s" % (
            Q(modele._meta.db_table), ", ".join("%s = %%s" % Q(champ.column) for champ in champs), Q(modele._meta.pk.column))
        curseur.executemany(sql, [
            [champ.get_db_prep_save(self.Get_valeur(champ, pk, valeur, (nom_modele, champ.name)), connection) for champ, valeur in zip(champs, valeurs)] + [pk]
            for pk, *valeurs in lignes
        ])

    def Vider(self, curseur):
        from core.models import Parametre, PortailParametre, QuestionnaireReponse, SondageReponse
        for modele in Get_modeles():
            if Is_vide(modele):
                for table in [modele._meta.db_table] + [m2m.m2m_db_table() for m2m in modele._meta.local_many_to_many]:
                    curseur.execute("DELETE FROM %s" % Q(table))
        # Paramètres libres (textes, identifiants de paiement) : l'application recrée les valeurs par défaut
        for modele, nom in ((Parametre, "parametre"), (PortailParametre, "valeur")):
            pks = [pk for pk, valeur in modele.objects.values_list("pk", nom) if not REGEX_VALEUR_SIMPLE.match(valeur or "")]
            curseur.executemany("DELETE FROM %s WHERE %s = %%s" % (Q(modele._meta.db_table), Q(modele._meta.pk.column)), [[pk] for pk in pks])
        # Réponses typées (nombre, montant, date) : un texte de remplacement serait illisible pour l'application
        for modele in (QuestionnaireReponse, SondageReponse):
            pks = [pk for pk, controle in self.controles[modele].items() if controle != "bloc_texte" and not controle.startswith("liste_")]
            curseur.executemany("DELETE FROM %s WHERE %s = %%s" % (Q(modele._meta.db_table), Q(modele._meta.pk.column)), [[pk] for pk in pks])

    def Redistribuer(self, curseur):
        from core.models import Individu
        curseur.execute("CREATE TEMP TABLE permutation (ancien INTEGER PRIMARY KEY, nouveau INTEGER)")
        civilites = list(Individu.objects.values_list("pk", "civilite"))
        # Les enfants (civilités 4 et 5) échangent entre eux, les autres aussi
        for groupe in ([pk for pk, c in civilites if c in (4, 5)], [pk for pk, c in civilites if c not in (4, 5)]):
            random.shuffle(groupe)
            curseur.executemany("INSERT INTO permutation VALUES (%s, %s)", list(zip(groupe, groupe[1:] + groupe[:1])))
        for nom in TABLES_REDISTRIBUEES:
            table = Q(apps.get_model("core", nom)._meta.db_table)
            colonne = Q(apps.get_model("core", nom)._meta.get_field("individu").column)
            # Passage par des valeurs négatives pour ne pas heurter la contrainte d'unicité pendant l'échange
            curseur.execute("UPDATE %s SET %s = -(SELECT nouveau FROM permutation WHERE ancien = %s)" % (table, colonne, colonne))
            curseur.execute("UPDATE %s SET %s = -%s" % (table, colonne, colonne))
        curseur.execute("DROP TABLE permutation")

    def Executer(self):
        from core.models import Famille, Utilisateur
        champs_chiffres = [champ for modele in Get_modeles() for champ in modele._meta.local_fields if isinstance(champ, EncryptedMixin)]
        fernets = [champ._fernet for champ in champs_chiffres]
        try:
            with connection.constraint_checks_disabled(), transaction.atomic(), connection.cursor() as curseur:
                Verifier_schema(curseur)
                self.Charger_references()
                self.Vider(curseur)
                self.Redistribuer(curseur)
                # Libère les identifiants : "famille12" peut déjà appartenir à un autre compte
                curseur.execute("UPDATE %s SET username = 'tmp-' || id" % Q(Utilisateur._meta.db_table))
                for modele in Get_modeles():
                    if not Is_vide(modele):
                        self.Traiter_modele(modele, curseur)
                for famille in Famille.objects.all():
                    famille.Maj_infos()
                Utilisateur.objects.update(force_reset_password=False, date_expiration_mdp=None)
                self.Generer_fichiers()
        finally:
            for champ, fernet in zip(champs_chiffres, fernets):
                champ._fernet = fernet


def Q(nom):
    return connection.ops.quote_name(nom)

def Verifier_schema(curseur):
    """ Supprime les tables inconnues de Django et refuse les colonnes inconnues : leur contenu échapperait à l'anonymisation """
    colonnes = {modele._meta.db_table: {champ.column for champ in modele._meta.local_fields} for modele in Get_modeles()}
    curseur.execute("SELECT type, name FROM sqlite_master WHERE type IN ('table', 'view', 'trigger') AND name NOT LIKE 'sqlite_%%'")
    for type_objet, nom in curseur.fetchall():
        if type_objet != "table":
            raise AnonymisationImpossible("Vue ou trigger non géré : %s" % nom)
        if nom not in colonnes and nom != "django_migrations":
            curseur.execute("DROP TABLE %s" % Q(nom))
    # Les statistiques d'ANALYZE contiennent des extraits des données
    curseur.execute("SELECT name FROM sqlite_master WHERE name LIKE 'sqlite_stat%%'")
    for (nom,) in curseur.fetchall():
        curseur.execute("DROP TABLE %s" % Q(nom))
    for table, attendues in colonnes.items():
        curseur.execute("PRAGMA table_info(%s)" % Q(table))
        ecart = {ligne[1] for ligne in curseur.fetchall()} ^ attendues
        if ecart:
            raise AnonymisationImpossible("La table %s ne correspond pas au code (%s). Appliquez les migrations puis recommencez." % (table, ", ".join(sorted(ecart))))


def Exporter(sortie):
    """ Crée l'archive zip sortie à charger avec Importer. Elle n'apparaît que si l'export est complet.
    A lancer dans un processus dédié, jamais dans le serveur web : la connexion et les clés de chiffrement du processus sont modifiées. """
    # shortcut: SQLite uniquement comme utils_update.backup_database, à étendre si la prod passe sur MySQL
    if connection.vendor != "sqlite":
        raise AnonymisationImpossible("Seules les bases SQLite sont prises en charge.")
    sortie = os.path.abspath(sortie)
    if os.path.exists(sortie):
        raise AnonymisationImpossible("%s existe déjà." % sortie)

    # Répertoire lisible par le seul utilisateur courant : il contient brièvement la copie non anonymisée
    travail = sortie + ".travail"
    if os.path.isdir(travail) and time.time() - os.path.getmtime(travail) > DUREE_MAX:
        shutil.rmtree(travail)  # Reste d'un export tué en cours de route
    try:
        os.mkdir(travail, 0o700)
    except FileExistsError:
        raise AnonymisationImpossible("Un export est déjà en cours.")
    except FileNotFoundError:
        raise AnonymisationImpossible("Le répertoire %s n'existe pas." % os.path.dirname(sortie))

    chemin_source = connection.settings_dict["NAME"]
    try:
        copie, base, chemin_zip = [os.path.join(travail, nom) for nom in ("copie.sqlite3", "db.sqlite3", "export.zip")]
        source = sqlite3.connect(pathlib.Path(chemin_source).resolve().as_uri() + "?mode=ro", uri=True)
        destination = sqlite3.connect(copie)
        source.backup(destination)
        source.close()
        destination.close()

        # Toute la connexion Django bascule sur la copie : aucun code appelé ensuite ne peut écrire dans la base source
        connection.close()
        connection.settings_dict["NAME"] = copie
        with zipfile.ZipFile(chemin_zip, "w", zipfile.ZIP_DEFLATED) as archive:
            Anonymiseur(archive).Executer()
            # VACUUM INTO réécrit la base : les pages libérées gardent sinon les anciennes données
            with connection.cursor() as curseur:
                curseur.execute("VACUUM INTO %s", [base])
            archive.write(base, "db.sqlite3")
            archive.writestr("champs_chiffres.json", json.dumps([
                (champ.model._meta.db_table, champ.column) for modele in Get_modeles() for champ in modele._meta.local_fields if isinstance(champ, EncryptedMixin)
            ]))
        os.rename(chemin_zip, sortie)
    finally:
        connection.close()
        connection.settings_dict["NAME"] = chemin_source
        shutil.rmtree(travail)


def Importer(chemin_archive):
    """ Installe un export : chiffre les champs avec la clé de ce poste et extrait les médias. N'écrase jamais une base existante. """
    if connection.vendor != "sqlite":
        raise AnonymisationImpossible("Seules les bases SQLite sont prises en charge.")
    chemin_base = str(connection.settings_dict["NAME"])
    if os.path.exists(chemin_base):
        raise AnonymisationImpossible("%s existe déjà : déplacez ou supprimez cette base avant l'import." % chemin_base)
    if not zipfile.is_zipfile(chemin_archive):
        raise AnonymisationImpossible("%s n'est pas une archive d'export." % chemin_archive)

    travail = chemin_base + ".import"
    try:
        with zipfile.ZipFile(chemin_archive) as archive:
            with archive.open("db.sqlite3") as source, open(travail, "wb") as destination:
                shutil.copyfileobj(source, destination)
            fernet, base = FernetBytes(), sqlite3.connect(travail)
            with base:
                for table, colonne in json.loads(archive.read("champs_chiffres.json")):
                    table, colonne = Q(table), Q(colonne)
                    lignes = base.execute("SELECT rowid, %s FROM %s WHERE %s IS NOT NULL" % (colonne, table, colonne)).fetchall()
                    base.executemany("UPDATE %s SET %s = ? WHERE rowid = ?" % (table, colonne), [(fernet.encrypt(valeur), rowid) for rowid, valeur in lignes])
            base.close()
            # extract neutralise les chemins absolus et les ".."
            for nom in archive.namelist():
                if nom.startswith("media/"):
                    membre = archive.getinfo(nom)
                    membre.filename = nom[len("media/"):]
                    archive.extract(membre, settings.MEDIA_ROOT)
        connection.close()
        os.rename(travail, chemin_base)
    finally:
        if os.path.exists(travail):
            os.remove(travail)


# ------------------------------------------- Pilotage depuis la page web -------------------------------------------

def Get_etat():
    """ Renvoie (etat, detail) avec etat parmi absent, en_cours, echec, pret. Lu sur disque car gunicorn a plusieurs workers. """
    if os.path.exists(CHEMIN_ARCHIVE):
        return "pret", None
    if not os.path.exists(CHEMIN_JOURNAL):
        return "absent", None
    with open(CHEMIN_JOURNAL, encoding="utf-8", errors="replace") as journal:
        texte = journal.read().strip()
    if "Traceback" in texte or "CommandError" in texte:
        return "echec", texte.splitlines()[-1]
    if time.time() - os.path.getmtime(CHEMIN_JOURNAL) > DUREE_MAX:
        return "echec", "L'export a été interrompu."
    return "en_cours", None

def Lancer():
    """ Lance l'export dans un processus détaché. Renvoie False si un export est déjà en cours. """
    if Get_etat()[0] == "en_cours":
        return False
    os.makedirs(REP_EXPORT, mode=0o700, exist_ok=True)
    if os.path.exists(CHEMIN_ARCHIVE):
        os.remove(CHEMIN_ARCHIVE)
    with open(CHEMIN_JOURNAL, "w") as journal:
        subprocess.Popen([sys.executable, "manage.py", "anonymiser", CHEMIN_ARCHIVE], cwd=settings.BASE_DIR,
                         stdin=subprocess.DEVNULL, stdout=journal, stderr=journal, start_new_session=True)
    return True
