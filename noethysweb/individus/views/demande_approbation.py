# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import datetime, decimal, json
from django.urls import reverse_lazy, reverse
from django.db.models import Q, Sum
from core.views.mydatatableview import MyDatatable, columns, helpers
from core.views import crud
from core.models import Inscription, Activite, Rattachement, Cotisation, Groupe, Prestation, Ventilation, Mail, Destinataire
from core.utils import utils_texte, utils_verification_fiches
from fiche_individu.forms.individu_inscriptions import Formulaire
from django.shortcuts import redirect
from django.contrib import messages
from django.shortcuts import get_object_or_404
from django.views import View
from outils.utils import utils_email

class Page(crud.Page):
    model = Inscription
    url_liste = "demande_approbation_liste"
    url_modifier = "demande_approbation_modifier"
    url_supprimer = "demande_approbation_supprimer"
    url_supprimer_plusieurs = "inscriptions_activite_supprimer_plusieurs"
    description_liste = "Sélectionnez une activité puis effectuez la demande souhaitée. Vous pouvez soit demander à tous les inscrits de vérifier leurs informations personnelles ou relancer ceux qui ne l'ont pas encore fait."
    description_saisie = "Saisissez toutes les informations concernant l'inscription à saisir et cliquez sur le bouton Enregistrer."
    objet_singulier = "une vérification"
    objet_pluriel = "des vérifications"


class Liste(Page, crud.Liste):
    template_name = "individus/demande_approbation_liste.html"
    model = Inscription

    def get_queryset(self):
        condition = Q(activite__structure__in=self.request.user.structures.all())
        condition &= Q(activite__visible=True)
        qs = Inscription.objects.select_related(
            "famille", "individu", "groupe", "categorie_tarif", "activite", "activite__structure"
        ).filter(self.Get_filtres("Q"), condition, activite=self.Get_activite())

        # Annotation pour le tri
        from django.db.models import Max
        qs = qs.annotate(
            last_certification_date=Max("individu__rattachement__certification_date")
        )

        return qs
    def get_context_data(self, **kwargs):
        context = super(Liste, self).get_context_data(**kwargs)
        context['box_titre'] = "Liste des demandes de vérification"
        context["afficher_menu_brothers"] = True
        context["active_checkbox"] = False

        # Choix de l'activité
        context['activite'] = int(self.Get_activite()) if self.Get_activite() else None
        condition = Q(visible=True)
        liste_activites = []
        for activite in Activite.objects.filter(self.Get_condition_structure(), condition).order_by("-date_fin", "nom"):
            if activite.date_fin.year == 2999:
                liste_activites.append((activite.pk, "%s - Activité illimitée" % activite.nom))
            elif activite.date_fin:
                liste_activites.append((activite.pk, "%s - Du %s au %s" % (activite.nom, activite.date_debut.strftime("%d/%m/%Y"), activite.date_fin.strftime("%d/%m/%Y"))))
            else:
                liste_activites.append((activite.pk, "%s - A partir du %s" % (activite.nom, activite.date_debut.strftime("%d/%m/%Y"))))
        context['liste_activites'] = [(None, "--------")] + liste_activites

        context['url_supprimer_plusieurs'] = reverse_lazy(self.url_supprimer_plusieurs, kwargs={'activite': self.kwargs.get('activite', None), "listepk": "xxx"})

        # Echéance et compteurs de l'activité sélectionnée
        context.update(self.Get_suivi())
        return context

    def Get_suivi(self):
        """ Echéance, compteurs et mode d'envoi de l'activité sélectionnée """
        parametres = utils_verification_fiches.Get_parametres()
        suivi = {"parametres_verification": parametres, "objet_activite": None, "echeance": None,
                 "jours_restants": None, "nbre_verifiees": 0, "nbre_en_attente": 0, "nbre_en_retard": 0}
        if not self.Get_activite():
            return suivi

        activite = Activite.objects_all.filter(pk=self.Get_activite()).first()
        if not activite:
            return suivi

        aujourdhui = datetime.date.today()
        echeance = utils_verification_fiches.Echeance(activite, parametres)
        suivi["objet_activite"] = activite
        suivi["echeance"] = echeance
        if echeance:
            suivi["jours_restants"] = (echeance - aujourdhui).days

        for inscription in Inscription.objects.filter(activite=activite).select_related("activite"):
            statut = utils_verification_fiches.Statut(inscription, parametres, aujourdhui)
            if statut == "verifiee":
                suivi["nbre_verifiees"] += 1
            elif statut == "en_retard":
                suivi["nbre_en_retard"] += 1
            else:
                suivi["nbre_en_attente"] += 1
        return suivi

    def Get_activite(self):
        activite = self.kwargs.get("activite", None)
        if activite:
            activite = activite.replace("A", "")
            return activite
        return None


    def post(self, request, *args, **kwargs):
        """ Envois manuels, pour les activités en mode manuel ou pour un cas particulier.

        Tout passe par utils_verification_fiches : même textes paramétrés, un seul message
        par famille, et la cadence de relance empêche d'envoyer deux fois le même jour.
        """
        action = request.POST.get("action")
        activite_id = self.Get_activite()
        if not activite_id:
            messages.error(request, "Aucune activité sélectionnée.")
            return redirect(request.path)

        activite = Activite.objects_all.filter(pk=activite_id, structure__in=request.user.structures.all()).first()
        if not activite:
            messages.error(request, "Vous n'avez pas les droits sur cette activité.")
            return redirect(request.path)

        if action == "demande_annulation":
            nbre = Inscription.objects.filter(activite=activite).update(
                besoin_certification=False, verification_demandee_le=None,
                verification_derniere_relance=None, verification_nbre_relances=0)
            messages.success(request, "%d demande(s) de vérification annulée(s)." % nbre)
            return redirect(request.path)

        if action not in ("demande_globale", "demande_rappel"):
            messages.error(request, "Action inconnue.")
            return redirect(request.path)

        parametres = utils_verification_fiches.Get_parametres()
        bilan = utils_verification_fiches.Traiter_activite(
            activite, parametres=parametres, request=request,
            # Le rappel ne s'adresse qu'aux demandes déjà ouvertes
            ouvrir=(action == "demande_globale"))

        if bilan["ouvertures"]:
            messages.success(request, "%d inscription(s) mise(s) en demande de vérification." % bilan["ouvertures"])
        if bilan["relances"]:
            messages.success(request, "%d relance(s) envoyée(s)." % bilan["relances"])
        if not bilan["ouvertures"] and not bilan["relances"]:
            messages.info(request, "Rien à envoyer : soit tout est déjà vérifié, soit les familles ont "
                                   "été relancées trop récemment (intervalle de %s jours)."
                                   % parametres["cadence_relance"])
        if bilan["sans_email"]:
            messages.warning(request, "Aucun message envoyé à ces familles (email manquant ou adresse "
                                      "d'expédition absente sur la structure) : %s" % ", ".join(bilan["sans_email"]))
        return redirect(request.path)

    class datatable_class(MyDatatable):
        filtres = [ "individu__nom", "individu__prenom","besoin_certification", "last_approbation"]
        actions = columns.TextColumn("Actions", sources=None, processor="Get_actions_speciales")
        individu = columns.CompoundColumn("Individu", sources=["individu__nom", "individu__prenom"])
        last_approbation = columns.TextColumn("Date de dernière vérification", sources=[lambda instance: instance.last_certification_date or datetime.datetime.min], processor="Get_certification_date")
        besoin_certification = columns.TextColumn("Statut", sources=["besoin_certification"], processor="Format_bool")
        relances = columns.TextColumn("Relances", sources=["verification_nbre_relances"], processor="Get_relances")

        class Meta:
            structure_template = MyDatatable.structure_template
            columns = [ "individu","besoin_certification","last_approbation","relances"]
            hidden_columns = []
            page_length = 100
            processors = {
            }
            labels = {
            }
            ordering = ["individu"]

        def Format_bool(self, instance, *args, **kwargs):
            """ Vérifiée, en attente ou en retard sur l'échéance de l'activité """
            statut = utils_verification_fiches.Statut(instance)
            if statut == "verifiee":
                return "<span style='color: green; font-weight: bold;'>Vérifiée</span>"
            if statut == "en_retard":
                return "<span style='color: red; font-weight: bold;'><i class='fa fa-exclamation-triangle margin-r-5'></i>En retard</span>"
            return "<span style='color: #ff851b; font-weight: bold;'>En attente</span>"

        def Get_relances(self, instance, *args, **kwargs):
            """ Nombre de relances et date du dernier envoi, pour savoir si on peut rappeler """
            if not instance.verification_demandee_le:
                return "-"
            dernier = instance.verification_derniere_relance or instance.verification_demandee_le
            return "%d (le %s)" % (instance.verification_nbre_relances or 0, dernier.strftime("%d/%m/%Y"))

        def Get_certification_date(self, instance, *args, **kwargs):
            # instance = Inscription
            individu = instance.individu
            if not individu:
                return "-"
            # On récupère le dernier rattachement
            dernier_rattachement = individu.rattachement_set.order_by('-certification_date').first()
            if not dernier_rattachement or not dernier_rattachement.certification_date:
                return "-"
            return dernier_rattachement.certification_date.strftime("%d/%m/%Y")

        def Get_actions_speciales(self, instance, *args, **kwargs):
            view = kwargs["view"]
            html = [
                self.Create_bouton(url=reverse("famille_resume", args=[instance.famille_id]), title="Ouvrir la fiche famille", icone="fa-users"),
                self.Create_bouton(
                    url=reverse("demande_approbation_individuelle", args=[instance.pk]),
                    title="Envoyer une demande de vérification",
                    icone="fa-paper-plane",
                ),
            ]

            return self.Create_boutons_actions(html)


class EnvoyerDemandeIndividuelle(View):
    """ Demande ou relance pour une seule inscription, depuis la liste """

    def get(self, request, pk):
        inscription = get_object_or_404(Inscription, pk=pk)
        retour = redirect(reverse("demande_approbation_liste", kwargs={"activite": "A%s" % inscription.activite_id}))

        if inscription.activite.structure not in request.user.structures.all():
            messages.error(request, "Vous n'avez pas les droits sur cette activité.")
            return retour

        parametres = utils_verification_fiches.Get_parametres()
        famille = inscription.famille
        premiere_demande = not inscription.verification_demandee_le
        modele = "demande" if premiere_demande else (
            "retard" if utils_verification_fiches.Statut(inscription, parametres) == "en_retard" else "relance")
        envoye = utils_verification_fiches.Envoyer(famille, [inscription], modele, parametres, request=request)

        maintenant = datetime.datetime.now()
        inscription.besoin_certification = True
        if premiere_demande:
            inscription.verification_demandee_le = maintenant
        else:
            inscription.verification_derniere_relance = maintenant
            inscription.verification_nbre_relances = (inscription.verification_nbre_relances or 0) + 1
        inscription.save()

        if envoye:
            messages.success(request, "Demande envoyée par email à la famille %s pour %s."
                             % (famille, inscription.individu.prenom))
        else:
            messages.error(request, "La demande a été enregistrée mais l'email n'a pas pu être envoyé "
                                    "(email de la famille ou adresse d'expédition de la structure manquante).")
        return retour
