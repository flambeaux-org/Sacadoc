# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import logging
logger = logging.getLogger(__name__)

from django.db.models import Max, Prefetch, Q
from django.http import Http404, JsonResponse
from django.shortcuts import get_object_or_404, redirect
from django.urls import reverse, reverse_lazy
from django.conf import settings
from django.views.generic import TemplateView, View

from core.data import data_civilites
from core.models import (Activite, Individu, Inscription, Rattachement, RegistrePersonnel, RegistrePersonnelLigne,
                         RegistrePersonnelQualification)
from core.views import crud
from core.views.base import CustomView
from core.views.mydatatableview import MyDatatable, columns, helpers
from individus.forms.registre_personnel import FormulaireLigne, FormulaireRecherche
from individus.utils import utils_urssaf


def Activites_autorisees(user):
    return Activite.objects.filter(structure__in=user.structures.all()).order_by("-date_debut", "nom")


def Individus_autorises(user):
    """ Membres des familles ayant au moins une inscription dans une structure de l'utilisateur """
    familles = Inscription.objects.filter(activite__structure__in=user.structures.all()).values("famille_id")
    return Individu.objects.filter(pk__in=Rattachement.objects.filter(famille_id__in=familles).values("individu_id"))


def Donnees_depuis_individu(individu):
    """
    Valeurs initiales d'une ligne du registre à partir d'une fiche individuelle.

    Le registre distingue nom de naissance et nom marital là où la fiche stocke le nom
    d'usage et le nom de jeune fille : on inverse donc les deux quand il y a un nom de
    jeune fille.
    """
    civilite = data_civilites.GetCiviliteForIndividu(individu) or {}
    if individu.nom_jfille:
        nom, nom_marital = individu.nom_jfille, individu.nom
    else:
        nom, nom_marital = individu.nom, ""
    return {
        "individu": individu.pk,
        "nom": nom,
        "nom_marital": nom_marital,
        "prenom": individu.prenom,
        "sexe": civilite.get("sexe") or "",
        "date_naissance": individu.date_naiss,
        # La fiche stocke un code postal de naissance : le registre n'attend que le département
        "departement_naissance": (individu.cp_naiss or "")[:2],
        "lieu_naissance": individu.ville_naiss or "",
        "profession": individu.profession or "",
        "adresse": individu.rue_resid or "",
        "code_postal": individu.cp_resid or "",
        "ville": individu.ville_resid or "",
        "tel_mobile": individu.tel_mobile or "",
        "mail": individu.mail or "",
        "num_secu": individu.secu or "",
    }


def Get_synthese(lignes):
    """ Synthèse des effectifs du registre, sous forme de couples (libellé, valeur) """
    total = len(lignes)
    hommes = len([l for l in lignes if l.sexe == "M"])
    femmes = len([l for l in lignes if l.sexe == "F"])
    diplomes = len([l for l in lignes if l.qualification and l.qualification.diplome])
    # Le taux réglementaire se calcule sur les seuls animateurs (qualification d'animation, "sans formation" compris)
    animateurs = [l for l in lignes if l.qualification and l.qualification.categorie == RegistrePersonnelQualification.CATEGORIE_ANIMATION]
    animateurs_diplomes = len([l for l in animateurs if l.qualification.diplome])
    stagiaires = len([l for l in lignes if l.qualification and l.qualification.stagiaire])
    sans_qualification = len([l for l in lignes if not l.qualification])
    non_declares = len([l for l in lignes if not l.declare])

    synthese = [
        ("Effectif total", total),
        ("dont hommes", hommes),
        ("dont femmes", femmes),
        ("Sexe non renseigné", total - hommes - femmes),
    ]

    # Répartition par fonction, dans l'ordre de paramétrage des fonctions
    par_fonction = {}
    for ligne in lignes:
        libelle = ligne.fonction.nom if ligne.fonction else "Fonction non renseignée"
        par_fonction[libelle] = par_fonction.get(libelle, 0) + 1
    for libelle in sorted(par_fonction):
        synthese.append(("Fonction : %s" % libelle, par_fonction[libelle]))

    synthese += [
        ("Diplômés", diplomes),
        ("Stagiaires", stagiaires),
        ("Sans qualification renseignée", sans_qualification),
        ("Non déclarés", non_declares),
    ]
    if animateurs:
        synthese.append(("Taux de diplômés", "%d %%" % round(animateurs_diplomes * 100 / len(animateurs))))
    return synthese


def Get_urssaf(registre, lignes):
    """ Coût URSSAF du registre, au barème de l'année du séjour """
    date_sejour = registre.date_debut or registre.date_fin
    annee = date_sejour.year if date_sejour else None
    bareme = utils_urssaf.Get_bareme(structure=registre.activite.structure, annee=annee)
    resultat = utils_urssaf.Calculer(lignes, bareme)
    resultat["annee"] = annee
    return resultat


class Page(crud.Page):
    model = RegistrePersonnelLigne
    menu_code = "registre_personnel"
    url_liste = "registre_personnel"
    objet_singulier = "une personne du registre"
    objet_pluriel = "le registre du personnel"

    def Get_categorie(self):
        """ Renvoie l'ID de l'activité sélectionnée (0 si aucune activité accessible) """
        idactivite = self.kwargs.get("categorie", None)
        if idactivite:
            return int(idactivite)
        activite = Activites_autorisees(self.request.user).first()
        return activite.pk if activite else 0

    def test_func_page(self):
        idactivite = self.Get_categorie()
        if idactivite and not Activites_autorisees(self.request.user).filter(pk=idactivite).exists():
            return False
        return True

    def Get_registre(self, creer=True):
        """ Le registre de l'activité sélectionnée. Il n'y en a qu'un par activité. """
        idactivite = self.Get_categorie()
        if not idactivite:
            return None
        activite = get_object_or_404(Activites_autorisees(self.request.user), pk=idactivite)
        if not creer:
            return RegistrePersonnel.objects.filter(activite=activite).first()
        # Un registre vide est créé à la première consultation de l'activité
        registre, _ = RegistrePersonnel.objects.get_or_create(activite=activite)
        return registre

    def get_context_data(self, **kwargs):
        context = super(Page, self).get_context_data(**kwargs)
        context["categorie"] = self.Get_categorie()
        return context


class Liste(Page, crud.Liste):
    model = RegistrePersonnelLigne
    template_name = "individus/registre_personnel.html"

    def get_queryset(self):
        registre = self.Get_registre()
        if not registre:
            return RegistrePersonnelLigne.objects.none()
        return (RegistrePersonnelLigne.objects.filter(self.Get_filtres("Q"), registre=registre)
                .select_related("fonction", "qualification", "qualification_complementaire"))

    def get_context_data(self, **kwargs):
        context = super(Liste, self).get_context_data(**kwargs)
        context["page_titre"] = "Registre du personnel"
        context["box_titre"] = "Registre du personnel"
        context["label_categorie"] = "Activité"
        context["impression_introduction"] = ""
        context["impression_conclusion"] = ""
        context["afficher_menu_brothers"] = True

        idactivite = self.Get_categorie()
        context["liste_categories"] = [(activite.pk, activite.nom) for activite in Activites_autorisees(self.request.user)]
        if not context["liste_categories"]:
            context["box_introduction"] = ("<b>Vous devez avoir accès à au moins une activité pour utiliser "
                                           "le registre du personnel !</b>")
            return context

        registre = self.Get_registre()
        context["registre"] = registre
        context["url_ajouter"] = reverse("registre_personnel_ajouter", kwargs={"categorie": idactivite})
        context["url_rechercher"] = reverse("registre_personnel_rechercher", kwargs={"categorie": idactivite})
        context["url_pdf"] = reverse("registre_personnel_pdf", kwargs={"categorie": idactivite})

        lignes = list(registre.lignes.select_related("fonction", "qualification").all())
        context["synthese"] = Get_synthese(lignes)
        context["urssaf"] = Get_urssaf(registre, lignes)
        return context

    class datatable_class(MyDatatable):
        # Les colonnes chiffrées ne peuvent être ni filtrées ni triées en base
        filtres = ["idligne", "ordre", "nom", "prenom", "surnom"]

        declare = columns.TextColumn("Déc.", sources=["declare"], processor="Get_declare")
        identite = columns.TextColumn("Nom et prénom", sources=["nom", "prenom"], processor="Get_identite")
        nbre_jours = columns.TextColumn("Jours", sources=None, processor="Get_nbre_jours")
        date_naissance = columns.TextColumn("Naissance", sources=None, processor="Get_date_naissance")
        ville = columns.TextColumn("Ville", sources=None, processor="Get_ville")
        tel_mobile = columns.TextColumn("Tél.", sources=None, processor="Get_tel_mobile")
        num_secu = columns.TextColumn("N° sécu", sources=None, processor="Get_num_secu")
        fonction = columns.TextColumn("Fonction", sources=["fonction__nom"])
        qualification = columns.TextColumn("Qualif.", sources=["qualification__code"], processor="Get_qualification")
        actions = columns.TextColumn("Actions", sources=None, processor="Get_actions")

        class Meta:
            structure_template = MyDatatable.structure_template
            columns = ["ordre", "declare", "identite", "surnom", "sexe", "date_naissance", "ville", "tel_mobile",
                       "mail", "date_arrivee", "date_depart", "nbre_jours", "fonction", "qualification",
                       "num_secu", "actions"]
            ordering = ["ordre"]
            processors = {
                "date_arrivee": helpers.format_date("%d/%m/%Y"),
                "date_depart": helpers.format_date("%d/%m/%Y"),
            }
            labels = {
                "ordre": "N°",
                "sexe": "Sexe",
                "mail": "E-mail",
                "date_arrivee": "Arrivée",
                "date_depart": "Départ",
                "surnom": "Totem",
            }

        def Get_declare(self, instance, **kwargs):
            if instance.declare:
                return '<center><i class="fa fa-check text-green" title="Déclaré"></i></center>'
            return ""

        def Get_identite(self, instance, **kwargs):
            nom = (instance.nom or "").upper()
            if instance.nom_marital:
                nom = "%s (%s)" % (instance.nom_marital.upper(), nom)
            return "%s %s" % (nom, instance.prenom or "")

        def Get_date_naissance(self, instance, **kwargs):
            return instance.date_naissance.strftime("%d/%m/%Y") if instance.date_naissance else ""

        def Get_ville(self, instance, **kwargs):
            return instance.ville or ""

        def Get_tel_mobile(self, instance, **kwargs):
            return instance.tel_mobile or ""

        def Get_num_secu(self, instance, **kwargs):
            return instance.num_secu or ""

        def Get_nbre_jours(self, instance, **kwargs):
            return instance.nbre_jours or ""

        def Get_qualification(self, instance, **kwargs):
            codes = [q.code for q in (instance.qualification, instance.qualification_complementaire) if q]
            return " / ".join(codes)

        def Get_actions(self, instance, **kwargs):
            vue = kwargs.get("view")
            categorie = vue.Get_categorie() if vue else 0
            html = [
                self.Create_bouton_modifier(url=reverse("registre_personnel_modifier",
                                                        kwargs={"categorie": categorie, "pk": instance.pk})),
                self.Create_bouton_supprimer(url=reverse("registre_personnel_supprimer",
                                                         kwargs={"categorie": categorie, "pk": instance.pk})),
            ]
            return self.Create_boutons_actions(html)


class SaisieLigne(Page):
    """ Commun aux vues d'ajout et de modification d'une ligne """
    form_class = FormulaireLigne
    template_name = "core/crud/edit.html"

    def get_form_kwargs(self, **kwargs):
        form_kwargs = super(SaisieLigne, self).get_form_kwargs(**kwargs)
        form_kwargs["registre"] = self.Get_registre()
        return form_kwargs

    def get_success_url(self):
        return reverse_lazy("registre_personnel", kwargs={"categorie": self.Get_categorie()})


class Ajouter(SaisieLigne, crud.Ajouter):
    description_saisie = ("Complétez la fiche de la personne puis cliquez sur Enregistrer. Les champs peuvent avoir été "
                          "pré-remplis depuis une fiche individuelle : vérifiez-les et corrigez-les si nécessaire.")

    def Get_individu(self):
        """ Fiche d'origine passée en ?individu=, limitée aux familles des structures de l'utilisateur """
        idindividu = self.request.GET.get("individu")
        if not idindividu:
            return None
        if not idindividu.isdigit():
            raise Http404("Individu inconnu")
        return get_object_or_404(Individus_autorises(self.request.user), pk=int(idindividu))

    def get_initial(self):
        initial = super(Ajouter, self).get_initial()
        registre = self.Get_registre()
        # Numérotation continue des lignes du registre, sans doublon après une suppression
        initial["ordre"] = (registre.lignes.aggregate(Max("ordre"))["ordre__max"] or 0) + 1 if registre else 1
        if registre:
            initial["date_arrivee"] = registre.date_debut
            initial["date_depart"] = registre.date_fin

        individu = self.Get_individu()
        if individu:
            initial.update(Donnees_depuis_individu(individu))
        return initial

    def form_valid(self, form):
        # L'individu d'origine n'est pas un champ du formulaire : on le repose ici
        individu = self.Get_individu()
        if individu:
            form.instance.individu = individu
        return super(Ajouter, self).form_valid(form)


class Modifier(SaisieLigne, crud.Modifier):
    description_saisie = "Complétez la fiche de la personne puis cliquez sur Enregistrer."

    def get_queryset(self):
        return RegistrePersonnelLigne.objects.filter(registre=self.Get_registre())


class Supprimer(Page, crud.Supprimer):
    form_class = FormulaireLigne
    objet_singulier = "une personne du registre"

    def get_queryset(self):
        return RegistrePersonnelLigne.objects.filter(registre=self.Get_registre())

    def get_success_url(self):
        return reverse_lazy("registre_personnel", kwargs={"categorie": self.Get_categorie()})


class Rechercher(Page, TemplateView):
    """ Recherche d'un individu d'une famille pour pré-remplir une ligne du registre """
    template_name = "individus/registre_personnel_rechercher.html"

    def get_context_data(self, **kwargs):
        context = super(Rechercher, self).get_context_data(**kwargs)
        idactivite = self.Get_categorie()
        context["page_titre"] = "Registre du personnel"
        context["box_titre"] = "Rechercher une personne dans les fiches familles"
        context["box_introduction"] = ("Saisissez un nom ou un prénom, puis choisissez la personne à ajouter au registre. "
                                       "Ses informations seront reprises dans le formulaire, où vous pourrez les corriger.")
        context["url_retour"] = reverse("registre_personnel", kwargs={"categorie": idactivite})

        recherche = (self.request.GET.get("recherche") or "").strip()
        context["form"] = FormulaireRecherche(initial={"recherche": recherche})
        context["recherche"] = recherche
        context["resultats"] = []
        if len(recherche) >= 2:
            # Seuls les membres des familles des structures de l'utilisateur sont proposés
            individus = (Individus_autorises(self.request.user)
                         .filter(Q(nom__icontains=recherche) | Q(prenom__icontains=recherche))
                         .prefetch_related(Prefetch("rattachement_set", queryset=Rattachement.objects.select_related("famille")))
                         .order_by("nom", "prenom")[:50])
            context["resultats"] = [{
                "individu": individu,
                "familles": ", ".join(sorted({r.famille.nom for r in individu.rattachement_set.all() if r.famille})),
                "url_ajouter": "%s?individu=%s" % (reverse("registre_personnel_ajouter", kwargs={"categorie": idactivite}), individu.pk),
            } for individu in individus]
        return context


class Generer_pdf(Page, View):
    """ Edition PDF du registre complet """

    def get(self, request, *args, **kwargs):
        registre = self.Get_registre(creer=False)
        if not registre:
            return JsonResponse({"erreur": "Aucun registre à imprimer pour cette activité"}, status=404)

        lignes = list(registre.lignes.select_related("fonction", "qualification", "qualification_complementaire").all())
        from individus.utils import utils_impression_registre_personnel
        impression = utils_impression_registre_personnel.Impression(
            titre="Registre du personnel", request=request,
            dict_donnees={"registre": registre, "lignes": lignes, "synthese": Get_synthese(lignes),
                          "urssaf": Get_urssaf(registre, lignes)})
        if impression.erreurs:
            return JsonResponse({"erreur": impression.erreurs[0]}, status=401)
        return redirect(settings.MEDIA_URL.rstrip("/") + impression.Get_nom_fichier())
