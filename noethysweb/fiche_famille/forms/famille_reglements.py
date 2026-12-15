# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

from django import forms
from django.forms import ModelForm
from core.forms.base import FormulaireBase
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Hidden, Submit, HTML, Fieldset, ButtonHolder, Div
from crispy_forms.bootstrap import Field, StrictButton, PrependedText, InlineField
from core.utils.utils_commandes import Commandes
from core.models import Famille, Reglement, ModeReglement, Emetteur, Payeur, CompteBancaire, ModeleImpression
from core.widgets import DatePickerWidget, Select_avec_commandes, Select_avec_commandes_advanced
from fiche_famille.widgets import Selection_emetteur, Selection_mode_reglement, Saisie_ventilation
from core.utils import utils_preferences, utils_dates
from django.db.models import Q
import datetime


class Formulaire(FormulaireBase, ModelForm):
    date = forms.DateField(label="Date", required=True, widget=DatePickerWidget())
    mode = forms.ModelChoiceField(label="Mode de règlement", queryset=ModeReglement.objects.all().order_by("label"), widget=Selection_mode_reglement(), required=True)
    emetteur = forms.ModelChoiceField(label="Emetteur", queryset=Emetteur.objects.all().order_by("nom"), widget=Selection_emetteur(), required=False)
    payeur = forms.ModelChoiceField(label="Payeur", queryset=Payeur.objects.none(), widget=Select_avec_commandes(), required=True)
    observations = forms.CharField(label="Observations", widget=forms.Textarea(attrs={'rows': 1}), required=False)
    date_differe = forms.DateField(label="Encaissement différé", required=False, widget=DatePickerWidget())
    ventilation = forms.CharField(label="Ventilation", widget=Saisie_ventilation(), required=False)
    compte = forms.ModelChoiceField(
        queryset=CompteBancaire.objects.all(),
        required=True,
        label="Compte bancaire",
        # Le bouton "+" permet de créer la caisse manquante sans quitter le règlement
        widget=Select_avec_commandes_advanced(attrs={
            "id_form": "comptes_bancaires_form", "module_form": "parametrage.forms.comptes_bancaires",
            "nom_objet": "un compte", "champ_nom": "nom"}),
    )

    class Meta:
        model = Reglement
        fields = ["famille", "date", "mode", "emetteur", "payeur", "observations", "date_differe", "numero_quittancier", "montant", "numero_piece", "compte", "modelimp"]

    def __init__(self, *args, **kwargs):
        idfamille = kwargs.pop("idfamille")
        super(Formulaire, self).__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = 'famille_reglements_form'
        self.helper.form_method = 'post'

        self.helper.form_class = 'form-horizontal'
        self.helper.label_class = 'col-md-2'
        self.helper.field_class = 'col-md-10'

        self.fields['compte'].queryset = CompteBancaire.objects.filter(Q(structure__in=self.request.user.structures.all()) | Q(structure__isnull=True)).order_by("nom")

        # Modes communs à toutes les structures + ceux de la structure de l'utilisateur
        self.fields['mode'].queryset = ModeReglement.Get_accessibles(self.request.user)

        self.fields['modelimp'].queryset = ModeleImpression.objects.filter(categorie='reglement')
        if self.fields['modelimp'].queryset.exists():
            self.fields['modelimp'].initial = self.fields['modelimp'].queryset.first()

        # Date
        if not self.instance.idreglement:
            self.fields['date'].initial = datetime.date.today()

        # Mode
        # self.fields["mode"].choices = [(None, "---------")] + [(mode.pk, mode.label) for mode in ModeReglement.objects.all().order_by("label")]

        # Emetteur
        #self.fields["emetteur"].choices = [(None, "---------")] + [(emetteur.pk, emetteur.nom) for emetteur in Emetteur.objects.all().order_by("nom")]

        # Payeur
        self.fields['payeur'].queryset = Payeur.objects.filter(Q(famille_id=idfamille) | Q(idpayeur=3)).order_by("nom")
        self.fields['payeur'].widget.attrs.update({"donnees_extra": {"idfamille": idfamille}, "url_ajax": "ajax_modifier_payeur",
                                                   "textes": {"champ": "Nom du payeur", "ajouter": "Saisir un payeur", "modifier": "Modifier un payeur"}})
        parent_payeur = Payeur.objects.get(idpayeur=3)
        self.fields['payeur'].initial = parent_payeur

        # Récupération des infos du dernier règlement saisi
        if not self.instance.idreglement:
            dernier_reglement = Reglement.objects.filter(famille_id=idfamille).last()
            if dernier_reglement:
                self.fields["mode"].initial = dernier_reglement.mode
                self.fields["emetteur"].initial = dernier_reglement.emetteur
                self.fields["payeur"].initial = dernier_reglement.payeur

        # Compte bancaire par défaut
        try:
            compte = CompteBancaire.objects.get(defaut=True)
            if not self.instance.idreglement and compte:
                self.fields["compte"].initial = compte
        except:
            pass

        # Ventilation
        self.fields['ventilation'].label = False

        # Si le règlement est déjà inclus dans un dépôt
        if self.instance.depot:
            self.fields['date'].widget.attrs['disabled'] = "disabled"
            self.fields['mode'].widget.attrs['disabled'] = "disabled"
            self.fields['emetteur'].widget.attrs['disabled'] = "disabled"
            self.fields['date_differe'].widget.attrs['disabled'] = "disabled"
            self.fields['numero_piece'].disabled = True
            self.fields['montant'].disabled = True
            self.fields['compte'].disabled = True
            self.fields['date'].required = False
            self.fields['mode'].required = False

        # Affichage
        self.helper.layout = Layout(
            Commandes(annuler_url="{{ view.get_success_url }}"),
            Hidden('famille', value=idfamille),
            Fieldset('Généralités',
                Field('date'),
                Field('mode'),
                Field('emetteur'),
                Field('numero_piece'),
                PrependedText('montant', utils_preferences.Get_symbole_monnaie()),
                Field('compte')
            ),
            Fieldset('Ventilation',
                     Field('ventilation'),
                     HTML(EXTRA_HTML),
                     ),

            Fieldset('Options',
                     Field('date_differe'),
                     Field('payeur'),
                     Field('observations'),
                     Field('modelimp'),
            ),

        )
        if self.instance.depot:
            self.helper.layout.insert(1, HTML("""
            <p class='text-orange'><i class='fa fa-exclamation-triangle margin-r-5'></i>
            Certains champs sont protégés contre la modification car ce règlement est déjà inclus dans le dépôt '%s' du %s.</p>
            """ % (self.instance.depot.nom, utils_dates.ConvertDateToFR(self.instance.depot.date))))

    def clean(self):
        # Vérifie qu'un montant a bien été saisi
        if not self.cleaned_data["montant"]:
            self.add_error("montant", "Vous devez saisir un montant")
            return
        self.Verifier_especes()
        return self.cleaned_data

    def Verifier_especes(self):
        """
        Les espèces vont en caisse, le reste en banque.

        Sans ce contrôle, un règlement en liquide atterrissait sur le compte courant et
        les deux trésoreries se mélangeaient, sans moyen de les démêler après coup.
        """
        mode = self.cleaned_data.get("mode")
        compte = self.cleaned_data.get("compte")
        if not mode or not compte:
            return

        if mode.especes and not compte.especes:
            caisses = self.fields["compte"].queryset.filter(especes=True)
            if caisses.exists():
                message = ("Un règlement en espèces doit être encaissé sur une caisse. "
                           "Choisissez l'une de celles-ci : %s." % ", ".join(c.nom for c in caisses))
            else:
                message = ("Un règlement en espèces doit être encaissé sur une caisse, et aucune n'existe "
                           "pour vos structures. Créez-la avec le bouton « + » à droite du champ, en cochant "
                           "« Compte d'espèces (caisse) ».")
            self.add_error("compte", message)

        if compte.especes and not mode.especes:
            self.add_error("compte", "« %s » est une caisse : elle ne reçoit que des règlements en espèces. "
                                     "Choisissez un compte bancaire, ou cochez « Règlement en espèces » sur le "
                                     "mode « %s » s'il s'agit bien de liquide." % (compte.nom, mode.label))

    def clean_mode(self):
        if self.instance and self.instance.depot:
            return getattr(self.instance, "mode")
        return self.cleaned_data["mode"]

    def clean_date(self):
        if self.instance and self.instance.depot:
            return getattr(self.instance, "date")
        return self.cleaned_data["date"]

    def clean_emetteur(self):
        if self.cleaned_data["emetteur"] in ("None", ""):
            self.cleaned_data["emetteur"] = None
        if self.instance and self.instance.depot:
            return getattr(self.instance, "emetteur")
        return self.cleaned_data["emetteur"]

    def clean_date_differe(self):
        if self.instance and self.instance.depot:
            return getattr(self.instance, "date_differe")
        return self.cleaned_data["date_differe"]



EXTRA_HTML = """
<div class="input-group" style="margin-bottom: 10px;">
    <div class="input-group-prepend">
        <span id="icone_statut_ventilation" class="input-group-text"><i class="fa fa-check-circle-o"></i></span>
    </div>
    <input id="statut_ventilation" type="text" class="form-control" style="font-weight: bold;" readonly>
    <select id="id_mode_regroupement" title="Mode de regroupement" class="custom-select" style="width: 100px;flex: 0.2;">
        <option value='facture'>Facture</option>
        <option value='mois'>Mois</option>
        <option value='individu'>Individu</option>
        <option value='date'>Date</option>
    </select>
    <span class="input-group-append">
        <button type="button" id="bouton_ventiler_auto" title='Ventiler automatiquement' class="btn btn-default input-group-text"><i class='fa fa-magic'></i></button>
        <button type="button" id="bouton_ventiler_tout" title='Tout ventiler' class="btn btn-default input-group-text"><i class='fa fa-check'></i></button>
        <button type="button" id="bouton_ventiler_rien" title='Tout déventiler' class="btn btn-default input-group-text"><i class='fa fa-remove'></i></button>
        <button type="button" id="bouton_prestation_rapide" title="Ajouter une prestation à cette famille" class="btn btn-default input-group-text"><i class='fa fa-plus'></i></button>
    </span>
</div>

<div id="div_table_ventilation" style="height: 350px;margin-bottom: 20px;">
    <table id="table_ventilation" class="table table-bordered noselect">
        <thead>
            <tr>
                <th>Date</th>
                <th>Individu</th>
                <th>Intitulé</th>
                <th>Activité</th>
                <th style="width: 80px;">N° Facture</th>
                <th style="width: 70px;">Montant</th>
                <th style="width: 70px;">A ventiler</th>
                <th style="width: 70px;">Ventilé</th>
            </tr>
        </thead>
        <tbody>
        </tbody>
    </table>
</div>

<script>
    var idfamille = {{ idfamille|default:0 }};
    var idreglement = {{ reglement.pk|default:0 }};
    

    // Le champ compte est un select2 : il reconstruit sa propre liste, masquer des
    // <option> n'a aucun effet. On retire donc réellement du DOM les comptes
    // incompatibles avec le mode choisi, et on mémorise la liste complète pour pouvoir
    // la restituer au mode suivant.
    var comptes_connus = [];
    var derniere_reponse = null;

    function memoriser_comptes() {
        $('#id_compte option').each(function() {
            var valeur = $(this).val(), texte = $(this).text();
            var deja = comptes_connus.some(function(o) { return o.value === valeur; });
            if (!deja) { comptes_connus.push({value: valeur, text: texte}); }
        });
    }

    function interroger_mode(idmode, appliquer_encaissement) {
        memoriser_comptes();
        if (!idmode || idmode === "None") { return; }
        $.ajax({
            type: "POST",
            url: "{% url 'ajax_on_selection_mode_reglement' %}",
            data: { idmode: idmode },
            success: function(data) {
                derniere_reponse = data;

                if (appliquer_encaissement) {
                    if (data.encaissement) {
                        $('#id_compte')
                            .val(1)
                            .prop('disabled', false)   // reste activé pour la transmission
                            .css('pointer-events', 'none')  // empêche la sélection côté UI
                            .css('background-color', '#e9ecef'); // gris visuel
                    } else {
                        $('#id_compte')
                            .prop('disabled', false)    // champ activé
                            .css('pointer-events', 'auto') // réactive la sélection
                            .css('background-color', ''); // retire le gris
                    }
                }

                // Espèces en caisse, reste en banque : on ne propose que les comptes
                // compatibles, et on prévient tout de suite s'il n'y a pas de caisse.
                filtrer_comptes_especes(data);
            }
        });
    }

    function filtrer_comptes_especes(data) {
        var autorises = data.especes ? data.comptes_especes : data.comptes_banque;
        var select = $('#id_compte');
        var selection = select.val();
        $('#alerte_especes').remove();

        select.empty();
        $.each(comptes_connus, function(i, option) {
            if (!option.value || autorises.indexOf(parseInt(option.value, 10)) !== -1) {
                select.append($('<option>', {value: option.value, text: option.text}));
            }
        });
        // On ne garde la sélection que si elle reste proposée
        select.val(select.find("option[value='" + selection + "']").length ? selection : '');
        select.trigger('change.select2');

        // Attention : ce JS vit dans une chaîne Python, où \' redevient une apostrophe nue.
        // D'où des chaînes JS en guillemets doubles et des attributs HTML en apostrophes.
        var message = null;
        if (data.especes && data.comptes_especes.length === 0) {
            message = "<p id='alerte_especes' class='text-red' style='margin-top:5px;'>"
                + "<i class='fa fa-exclamation-triangle margin-r-5'></i>Aucune caisse n'existe pour vos structures. "
                + "Créez-la avec le bouton « + » ci-dessus en cochant « Compte d'espèces (caisse) ».</p>";
        } else if (data.especes) {
            message = "<p id='alerte_especes' class='text-muted' style='margin-top:5px;'>"
                + "<i class='fa fa-info-circle margin-r-5'></i>Règlement en espèces : seules les caisses sont proposées.</p>";
        }
        if (message) { select.closest('.form-group').append(message); }
    }

    $("#id_mode").on("change", function() {
        interroger_mode($(this).val(), true);
    });

    $(document).ready(function() {
        // Au chargement, on filtre sans toucher au compte déjà enregistré
        interroger_mode($('#id_mode').val(), false);
    });

    // Un compte créé via le bouton « + » est inconnu du dernier retour serveur : à la
    // fermeture de la modale on recharge les listes pour le classer en caisse ou en banque.
    $(document).on('hidden.bs.modal', '#id_compte_modal_modification', function() {
        memoriser_comptes();
        interroger_mode($('#id_mode').val(), false);
    });
</script>

<!-- Création express d'une prestation, pour pouvoir y ventiler le règlement en cours -->
<div class="modal fade" id="modal_prestation_rapide" tabindex="-1" role="dialog" aria-hidden="true">
    <div class="modal-dialog modal-lg" role="document">
        <div class="modal-content">
            <div class="modal-header">
                <h4 class="modal-title">Ajouter une prestation</h4>
                <button type="button" class="close" data-dismiss="modal" aria-label="Fermer"><span aria-hidden="true">&times;</span></button>
            </div>
            <div class="modal-body">
                <p class="text-muted"><small>
                    <i class="fa fa-info-circle"></i> La prestation est datée d'aujourd'hui et sans déduction.
                    Elle apparaîtra aussitôt dans la ventilation ci-dessous.
                </small></p>
                <div id="div_form_prestation_rapide"></div>
            </div>
            <div class="modal-footer">
                <button type="button" class="btn btn-primary" id="bouton_valider_prestation_rapide"><i class="fa fa-check margin-r-5"></i>Ajouter</button>
                <button type="button" class="btn btn-danger" data-dismiss="modal"><i class="fa fa-ban margin-r-5"></i>Annuler</button>
            </div>
        </div>
    </div>
</div>

<script>
    $(document).ready(function () {

        $("#bouton_prestation_rapide").on("click", function () {
            $.ajax({
                type: "POST",
                url: "{% url 'ajax_prestation_rapide' %}",
                data: {
                    csrfmiddlewaretoken: "{{ csrf_token }}",
                    action: "form",
                    idfamille: idfamille,
                },
                success: function (data) {
                    $("#div_form_prestation_rapide").html(data["form_html"]);
                    $("#modal_prestation_rapide").modal("show");
                },
                error: function () {
                    toastr.error("Impossible d'ouvrir le formulaire.");
                }
            });
        });

        $("#bouton_valider_prestation_rapide").on("click", function () {
            var bouton = $(this);
            bouton.prop("disabled", true);
            $.ajax({
                type: "POST",
                url: "{% url 'ajax_prestation_rapide' %}",
                data: $("#div_form_prestation_rapide :input").serialize()
                      + "&csrfmiddlewaretoken={{ csrf_token }}&idfamille=" + idfamille,
                success: function (data) {
                    $("#modal_prestation_rapide").modal("hide");
                    toastr.success("Prestation ajoutée : " + data["label"]);
                    // Recharge la table pour que la prestation soit ventilable aussitôt
                    maj_table();
                },
                error: function (data) {
                    var erreur = data.responseJSON ? data.responseJSON.erreur : "Enregistrement impossible.";
                    toastr.error(erreur);
                },
                complete: function () {
                    bouton.prop("disabled", false);
                }
            });
        });

    });
</script>
"""
