# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.
import logging
logger = logging.getLogger(__name__)
import datetime, decimal
from django.urls import reverse_lazy, reverse
from django.db.models import Q, Sum
from django.http import JsonResponse
from django.contrib import messages
from django.shortcuts import redirect
from core.views.mydatatableview import MyDatatable, columns, helpers
from core.views import crud
from core.models import Inscription, Activite, Groupe, Rattachement, Cotisation, Prestation, Ventilation, Tarif, Individu, CategorieTarif, TarifLigne
from core.utils import utils_texte
from django.shortcuts import render
from django.http import HttpResponse, HttpResponseRedirect
from django.views import View
from core.views.base import CustomView




class Page(crud.Page):
    model = Inscription
    url_liste = "inscriptions_activite_lot"
    description_liste = "Sélectionnez une activité et un groupe, puis cochez les familles souhaitées et cliquez sur le bouton 'Inscrire en lot'."
    objet_singulier = "une inscription"
    objet_pluriel = "des inscriptions"


class Liste(Page, crud.Liste):
    template_name = "individus/inscriptions_activite_lot.html"
    model = Inscription

    def get_queryset(self):
        activites_autorisees = Activite.objects.filter(structure__in=self.request.user.structures.all())
        return Rattachement.objects.select_related("famille", "individu").filter(individu__inscription__activite__in=activites_autorisees).filter(self.Get_filtres("Q"))

    def get_context_data(self, **kwargs):
        context = super().get_context_data(**kwargs)
        context["impression_conclusion"] = ""
        context["afficher_menu_brothers"] = True
        context["active_checkbox"] = True
        context["bouton_supprimer"] = False
        context['box_titre'] = "Créer des inscriptions en lot"
        context["impression_titre"] = Activite.objects.get(pk=self.Get_activite()).nom if self.Get_activite() else ""
        context["impression_introduction"] = Groupe.objects.get(pk=self.Get_groupe()).nom if self.Get_groupe() else ""

        # Liste des activités
        condition = Q()
        liste_activites = [
                              (
                                  activite.pk,
                                  f"{activite.nom}"
                              )
                              for activite in
                              Activite.objects.filter(self.Get_condition_structure(), condition).order_by("nom")
                          ]
        context['liste_activites'] = liste_activites

        # Liste des groupes
        if self.Get_activite():
            context['liste_groupes'] = [
                (groupe.pk, groupe.nom) for groupe in
                Groupe.objects.filter(activite_id=int(self.Get_activite())).order_by("ordre")
            ]

        # Liste des tarifs
        context['liste_tarifs'] = []
        if self.Get_activite():
            context['liste_tarifs'] += [
                (tarif.pk, tarif.description) for tarif in
                Tarif.objects.filter(activite=int(self.Get_activite()))
            ]

        context['tarifs'] = int(self.Get_tarif()) if self.Get_tarif() else None
        context['groupe'] = int(self.Get_groupe()) if self.Get_groupe() else None
        context['activite'] = int(self.Get_activite()) if self.Get_activite() else None
        return context

    def Get_activite(self):
        activite = self.kwargs.get("activite", None)
        if activite:
            activite = activite.replace("A", "")
            return activite
        return None

    def Get_groupe(self):
        groupe = self.kwargs.get("groupe", None)
        if groupe:
            return int(groupe)
        return None

    def Get_tarif(self):
        tarifs = self.request.GET.getlist("tarif", [])
        return [int(tarif) for tarif in tarifs if tarif.isdigit()]

    class datatable_class(MyDatatable):
        filtres = ["ipresent:individu", "famille__nom", "individu__nom", "individu__prenom"]
        check = columns.CheckBoxSelectColumn(label="")
        id = columns.TextColumn("ID", sources=["individu__idindividu"])
        famille = columns.TextColumn("Famille", sources=["famille__nom"])
        individu = columns.CompoundColumn("Individu", sources=["individu__nom", "individu__prenom"])

        class Meta:
            structure_template = MyDatatable.structure_template
            columns = ["check", "id", "individu", "famille"]
            page_length = 100
            ordering = ["famille"]

        def Init_dict_parents(self):
            # Importation initiale des parents
            if not hasattr(self, "dict_parents"):
                self.dict_parents = {}
                self.liste_enfants = []
                for rattachement in Rattachement.objects.select_related("individu").all():
                    if rattachement.categorie == 1:
                        self.dict_parents.setdefault(rattachement.famille_id, [])
                        self.dict_parents[rattachement.famille_id].append(rattachement.individu)
                    if rattachement.categorie == 2:
                        self.liste_enfants.append((rattachement.famille_id, rattachement.individu_id))

    # Fonction de vérification des inscriptions existantes
def check_inscriptions_existantes(request, activite, individu, famille, instance=None):
    activite_f = Activite.objects.get(idactivite=activite)
    if not activite_f.inscriptions_multiples:
        date_debut = datetime.date.today()
        date_fin = datetime.date(2999, 12, 31)
        inscriptions_paralleles = []

        # On filtre les inscriptions existantes pour cet individu, famille, et activité
        for inscription in Inscription.objects.filter(
                individu=individu,
                famille=famille,
                activite=activite):
                # Si l'inscription est différente de l'instance actuelle, on la considère comme parallèle
                if inscription != instance:
                    inscriptions_paralleles.append(inscription)

        # Si des inscriptions parallèles existent, on affiche un message d'erreur
        if inscriptions_paralleles:
            return False
    return True

def _ids(texte):
    return [int(valeur) for valeur in texte.split(",") if valeur.isdigit()]


class Lancer_inscriptions(CustomView, View):
    """ Inscription en lot : POST uniquement, limitée aux structures de l'utilisateur """
    menu_code = "inscriptions_activite_lot"

    def post(self, request, activite, groupe, tarif, listepk):
        url_liste = reverse("inscriptions_activite_lot")
        activites_autorisees = Activite.objects.filter(structure__in=request.user.structures.all())
        activite_f = activites_autorisees.filter(pk__in=_ids(activite)[:1]).first()
        groupe_f = Groupe.objects.filter(pk__in=_ids(groupe)[:1], activite=activite_f).first() if activite_f else None
        if not activite_f or not groupe_f:
            messages.add_message(request, messages.ERROR, "Merci de sélectionner une activité et un groupe.")
            return HttpResponseRedirect(url_liste)

        # Seuls les tarifs de l'activité et les individus de la liste sont acceptés
        tarifs = Tarif.objects.filter(pk__in=_ids(tarif), activite=activite_f)
        individus = Individu.objects.filter(pk__in=_ids(listepk), inscription__activite__in=activites_autorisees).distinct()
        lancer_inscriptions(request, activite_f, groupe_f, tarifs, individus)
        return HttpResponseRedirect(url_liste)


# Vue pour gérer l'inscription en lot
def lancer_inscriptions(request, activite_f, groupe_f, tarifs_selectionnes, individus):
    activite = activite_f.pk
    for individu in individus:
        rattachements = list(Rattachement.objects.select_related("famille").filter(individu=individu))
        if len(rattachements) != 1:
            # Famille ambiguë (individu rattaché à plusieurs familles) : à inscrire depuis sa fiche
            messages.add_message(request, messages.ERROR, f"{individu} est rattaché à plusieurs familles : inscription à faire depuis sa fiche.")
            continue
        famille = rattachements[0].famille

        # Vérification des inscriptions existantes
        if not check_inscriptions_existantes(request=request, activite=activite, individu=individu, famille=famille):
            messages.add_message(request, messages.ERROR, f"{individu} est déjà inscrit à cette activité. Veuillez plutôt modifier l'inscription")
            continue

        premiere_categorie = CategorieTarif.objects.filter(activite=activite).order_by('idcategorie_tarif').first()
        if not premiere_categorie:
            messages.add_message(request, messages.ERROR, "Aucune catégorie tarifaire trouvée pour cette activité.")
            continue

        logger.debug(f"Création de l'inscription pour {individu} dans l'activité {activite}")

        # Crée l'inscription pour cet individu
        inscription = Inscription.objects.create(
            activite=activite_f,
            famille=famille,
            groupe=groupe_f,
            individu=individu,
            categorie_tarif=premiere_categorie,
            internet_reservations=1,
            statut="ok",
            date_debut=datetime.date.today()
        )
        logger.debug(f"Inscription créée : {inscription}")

        # Tarifs des prestations existantes (ids) comparés aux ids sélectionnés
        ids_selectionnes = {tarif.pk for tarif in tarifs_selectionnes}
        tarifs_prestations_existants = set(Prestation.objects.filter(
            individu=individu,
            famille=famille,
            activite=activite,
        ).values_list('tarif', flat=True))

        # Supprimer les prestations des tarifs non sélectionnés
        for tarif_prestation_existant in tarifs_prestations_existants:
            if tarif_prestation_existant not in ids_selectionnes:
                # Supprimer les prestations associées au tarif
                Prestation.objects.filter(
                    tarif=tarif_prestation_existant,
                    individu=individu,
                    famille=famille,
                    activite=activite,
                ).delete()

            # Créer une prestation pour chaque tarif
        for tarif in tarifs_selectionnes:
                if tarif.pk not in tarifs_prestations_existants:
                    tarif_ligne = TarifLigne.objects.get(tarif_id=tarif.pk)
                    montant_unique = tarif_ligne.montant_unique
                    nouvelle_prestation = Prestation.objects.create(
                        date=datetime.date.today(),
                        categorie="consommation",
                        label=tarif.description,
                        forfait=1,
                        montant_initial=montant_unique, #fonctionne pas à chercher dans tarifs_lignes
                        montant=montant_unique, #fonctionne pas a chercher dans tarifs_lignes
                        quantite=1,
                        tva=0,
                        date_valeur=datetime.date.today(),
                        activite=activite_f,
                        categorie_tarif=premiere_categorie,
                        famille=famille,
                        individu=individu,
                        tarif=tarif
                    )
        logger.debug(f"Prestation créée : {individu}")
        messages.add_message(request, messages.SUCCESS, f"L'inscription a bien été enregistrée pour {individu}")



