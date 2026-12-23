# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import logging
logger = logging.getLogger(__name__)
logging.getLogger("PIL").setLevel(logging.WARNING)

from xml.sax.saxutils import escape
from reportlab.platypus import Paragraph, Table, TableStyle, Spacer
from reportlab.lib.styles import ParagraphStyle
from reportlab.lib.pagesizes import A4, landscape
from reportlab.lib import colors
from core.utils import utils_impression


# Les deux tableaux du registre : une page "identité", une page "coordonnées et séjour".
# Les 27 colonnes du classeur Excel ne tiennent pas en une seule largeur A4 lisible.
COLONNES_IDENTITE = [
    ("ordre", "N°", 20),
    ("nom", "Nom", 70),
    ("nom_marital", "Nom marital", 60),
    ("surnom", "Totem", 50),
    ("prenom", "Prénom", 60),
    ("sexe", "Sexe", 25),
    ("date_naissance", "Naissance", 50),
    ("departement_naissance", "Dépt", 28),
    ("lieu_naissance", "Lieu de naissance", 80),
    ("pays_naissance", "Pays", 55),
    ("nationalite", "Nationalité", 65),
    ("situation_famille", "Sit.", 38),
    ("profession", "Profession", 90),
    ("num_secu", "N° sécurité sociale", 95),
]

COLONNES_SEJOUR = [
    ("ordre", "N°", 20),
    ("identite", "Nom et prénom", 100),
    ("adresse", "Adresse", 120),
    ("code_postal", "CP", 35),
    ("ville", "Ville", 75),
    ("tel_mobile", "Tél. mobile", 60),
    ("mail", "E-mail", 110),
    ("date_arrivee", "Arrivée", 48),
    ("date_depart", "Départ", 48),
    ("nbre_jours", "Jours", 26),
    ("fonction", "Fonction", 70),
    ("qualification", "Qualif.", 35),
    ("qualification_complementaire", "Compl.", 45),
    ("declare", "Déc.", 25),
]


def _p(texte, style):
    """ Paragraphe de texte brut : un « < » saisi ne doit pas être lu comme une balise """
    return Paragraph(escape(str(texte)), style)


def _date(valeur):
    return valeur.strftime("%d/%m/%Y") if valeur else ""


def Get_valeurs(ligne):
    """ Valeurs textuelles d'une ligne du registre, pour le PDF comme pour un export """
    return {
        "ordre": str(ligne.ordre or ""),
        "nom": ligne.nom or "",
        "nom_marital": ligne.nom_marital or "",
        "surnom": ligne.surnom or "",
        "prenom": ligne.prenom or "",
        "identite": ("%s %s" % ((ligne.nom or "").upper(), ligne.prenom or "")).strip(),
        "sexe": ligne.sexe or "",
        "date_naissance": _date(ligne.date_naissance),
        "departement_naissance": ligne.departement_naissance or "",
        "lieu_naissance": ligne.lieu_naissance or "",
        "pays_naissance": ligne.pays_naissance or "",
        "nationalite": ligne.nationalite or "",
        "situation_famille": ligne.situation_famille or "",
        "profession": ligne.profession or "",
        "adresse": ligne.adresse or "",
        "code_postal": ligne.code_postal or "",
        "ville": ligne.ville or "",
        "tel_mobile": ligne.tel_mobile or "",
        "mail": ligne.mail or "",
        "date_arrivee": _date(ligne.date_arrivee),
        "date_depart": _date(ligne.date_depart),
        "nbre_jours": str(ligne.nbre_jours) if ligne.nbre_jours else "",
        "fonction": ligne.fonction.nom if ligne.fonction else "",
        "qualification": ligne.qualification.code if ligne.qualification else "",
        "qualification_complementaire": ligne.qualification_complementaire.code if ligne.qualification_complementaire else "",
        "declare": "X" if ligne.declare else "",
        "num_secu": ligne.num_secu or "",
    }


class Impression(utils_impression.Impression):
    def __init__(self, *args, **kwds):
        kwds["taille_page"] = landscape(A4)
        super().__init__(*args, **kwds)

    def Draw(self):
        registre = self.dict_donnees["registre"]
        lignes = self.dict_donnees["lignes"]
        synthese = self.dict_donnees.get("synthese")

        style_cellule = ParagraphStyle(name="cellule", fontName="Helvetica", fontSize=6, leading=7, spaceAfter=0)
        style_entete = ParagraphStyle(name="entete", fontName="Helvetica-Bold", fontSize=6, leading=7, spaceAfter=0)
        style_titre = ParagraphStyle(name="titre_bloc", fontName="Helvetica-Bold", fontSize=9, spaceBefore=6, spaceAfter=6)
        style_info = ParagraphStyle(name="info", fontName="Helvetica", fontSize=8, leading=11, spaceAfter=2)

        self.Insert_header(titre="Registre du personnel", espace_apres=10)

        self.story.append(Paragraph("Intitulé du séjour : <b>%s</b>" % escape(registre.intitule or registre.activite.nom or ""), style_info))
        if registre.dates:
            self.story.append(Paragraph("Dates : <b>%s</b>" % escape(registre.dates), style_info))
        if registre.num_declaration:
            self.story.append(Paragraph("N° de déclaration Jeunesse et Sports : <b>%s</b>" % escape(registre.num_declaration), style_info))
        self.story.append(Spacer(0, 8))

        valeurs_lignes = [Get_valeurs(ligne) for ligne in lignes]

        for titre_bloc, colonnes in (("Identité", COLONNES_IDENTITE), ("Coordonnées et séjour", COLONNES_SEJOUR)):
            self.story.append(Paragraph(titre_bloc, style_titre))
            data = [[Paragraph(label, style_entete) for _code, label, _largeur in colonnes]]
            for valeurs in valeurs_lignes:
                data.append([_p(valeurs.get(code, ""), style_cellule) for code, _label, _largeur in colonnes])
            if not valeurs_lignes:
                data.append([Paragraph("Aucune personne enregistrée.", style_cellule)] + [""] * (len(colonnes) - 1))

            tableau = Table(data, [largeur for _code, _label, largeur in colonnes], repeatRows=1)
            tableau.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.black),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDDDDD")),
                ("LEFTPADDING", (0, 0), (-1, -1), 2),
                ("RIGHTPADDING", (0, 0), (-1, -1), 2),
            ]))
            self.story.append(tableau)
            self.story.append(Spacer(0, 10))

        if synthese:
            self.story.append(Paragraph("Synthèse des effectifs", style_titre))
            data = [[Paragraph("Indicateur", style_entete), Paragraph("Effectif", style_entete)]]
            for libelle, valeur in synthese:
                data.append([_p(libelle, style_cellule), _p(valeur, style_cellule)])
            tableau = Table(data, [220, 60])
            tableau.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.black),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDDDDD")),
            ]))
            self.story.append(tableau)

        urssaf = self.dict_donnees.get("urssaf")
        if urssaf and urssaf.get("bareme"):
            self.story.append(Paragraph("Coût URSSAF (cotisations sur assiettes forfaitaires)", style_titre))
            self.story.append(Paragraph(
                "%s — SMIC horaire %s €, total des taux %s %%. Toute semaine entamée est due ; pour chaque fonction "
                "disposant des deux forfaits, le moins coûteux est retenu." % (
                    escape(str(urssaf["bareme"])), urssaf["bareme"].smic_horaire, urssaf["bareme"].taux_total.normalize()),
                style_info))
            entetes = ["Fonction", "Nombre", "Jours", "Semaines", "Forfait", "Assiette", "Cotisation"]
            data = [[Paragraph(libelle, style_entete) for libelle in entetes]]
            for detail in urssaf["fonctions"]:
                data.append([_p(valeur, style_cellule) for valeur in (
                    detail["fonction"].nom, detail["nombre"], detail["nbre_jours"], detail["nbre_semaines"],
                    detail["base"], "%.2f €" % detail["assiette"], "%.2f €" % detail["cotisation"])])
            data.append([_p(valeur, style_entete) for valeur in (
                "Total (%d personne(s))" % urssaf["nbre_calcules"], "", "", "", "",
                "%.2f €" % urssaf["total_assiette"], "%.2f €" % urssaf["total"])])
            tableau = Table(data, [110, 45, 40, 50, 50, 60, 60])
            tableau.setStyle(TableStyle([
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                ("GRID", (0, 0), (-1, -1), 0.25, colors.black),
                ("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#DDDDDD")),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
            ]))
            self.story.append(tableau)
            if urssaf["exclusions"]:
                self.story.append(Spacer(0, 4))
                exclues = ", ".join("%s (%s)" % (item["ligne"], item["motif"]) for item in urssaf["exclusions"])
                self.story.append(_p("Personnes non prises en compte : %s" % exclues, style_cellule))
