# -*- coding: utf-8 -*-
#  Copyright (c) 2019-2021 Ivan LUCAS.
#  Noethysweb, application de gestion multi-activités.
#  Distribué sous licence GNU GPL.

import datetime
from django.db.models import Q, F
from django import forms
from django.forms import ModelForm
from django.forms.models import inlineformset_factory, BaseInlineFormSet
from crispy_forms.helper import FormHelper
from crispy_forms.layout import Layout, Hidden, HTML, Fieldset, Div
from crispy_forms.bootstrap import Field, PrependedText
from django_select2.forms import ModelSelect2Widget, Select2Widget
from core.forms.base import FormulaireBase
from core.utils.utils_commandes import Commandes
from core.models import Prestation, Deduction, Rattachement, Inscription, Activite, CategorieTarif, Tarif , TarifLigne, TypeDeduction
from core.widgets import DatePickerWidget, Formset
from core.utils import utils_preferences
from fiche_famille.widgets import Facture_prestation, Consommations_prestation
from core.widgets import Select_avec_commandes_form
from django.utils.translation import gettext_lazy as _
from crispy_forms.layout import Layout
from crispy_forms.bootstrap import Field


def Get_label_type_deduction(type_deduction):
    """ Met en avant les mouvements standard (sans structure), suggérés pour toutes les structures """
    return "★ %s (Mouvement)" % type_deduction.nom if type_deduction.structure_id is None else type_deduction.nom


class DeductionForm(forms.ModelForm):
    class Meta:
        model = Deduction
        exclude = []

    def __init__(self, *args, structure=None, **kwargs):
        super().__init__(*args, **kwargs)
        self.structure = structure
        self.helper = FormHelper()
        self.helper.form_show_labels = False
        self.helper.form_class = "formset_deductions"
        self.helper.form_method = 'post'

        if 'label' in self.fields:  # label = ForeignKey vers TypeDeduction
            qs = TypeDeduction.objects.all()
            if self.structure:
                qs = qs.filter(Q(structure__in=self.structure) | Q(structure__isnull=True))
            self.fields['label'].queryset = qs.order_by(F("structure_id").asc(nulls_first=True), "nom")
            self.fields['label'].label_from_instance = Get_label_type_deduction
            self.fields['label'].label = "Type de déduction"
    def clean(self):
        return self.cleaned_data


class BaseDeductionFormSet(BaseInlineFormSet):
    def __init__(self, *args, structure=None, **kwargs):
        self.structure = structure  # garde la structure ici
        super().__init__(*args, **kwargs)

    def _construct_form(self, i, **kwargs):
        # passe la structure au form
        kwargs['structure'] = self.structure
        return super()._construct_form(i, **kwargs)
    def clean(self):
        for form in self.forms:
            if not self._should_delete_form(form):
                if not form.is_valid() or len(form.cleaned_data) == 0:
                    for field, erreur in form.errors.as_data().items():
                        message = erreur[0].message
                        form.add_error(field, message)
                        return


FORMSET_DEDUCTIONS = inlineformset_factory(
    Prestation,
    Deduction,
    form=DeductionForm,
    fk_name="prestation",
    formset=BaseDeductionFormSet,
    fields=["montant", "label"],  # label = TypeDeduction
    extra=1,
    min_num=0,
    can_delete=True,
    validate_max=True,
    can_order=False
)




class Formulaire(FormulaireBase, ModelForm):
    quantite = forms.IntegerField(label="Quantité", initial=1, min_value=1, required=True)
    montant_unitaire = forms.DecimalField(label="Montant unitaire", max_digits=6, decimal_places=2, initial=0.0, required=True)
    consommations = forms.CharField(label="Consommations", widget=Consommations_prestation(), required=False)
    activite = forms.ModelChoiceField(label="Activité", widget=Select2Widget({"lang": "fr", "data-width": "100%"}),
                                      queryset=Activite.objects.all().order_by("-date_fin"), required=False)
    categorie_tarif = forms.ModelChoiceField(label="Catégorie de tarif", widget=ModelSelect2Widget(
        {"lang": "fr", "data-width": "100%", "data-minimum-input-length": 0}, search_fields=['nom__icontains'],
        dependent_fields={"activite": "activite"}), queryset=CategorieTarif.objects.all(), required=False,
        help_text="Attention, modifier ici la catégorie de tarif ne changera pas automatiquement le montant de la prestation.")
    tarif = forms.ModelChoiceField(label="Tarif", widget=ModelSelect2Widget(
        {"lang": "fr", "data-width": "100%", "data-minimum-input-length": 0}, search_fields=['nom_tarif__nom__icontains'],
        dependent_fields={"activite": "activite"}), queryset=Tarif.objects.all().order_by("date_debut"), required=False,
        help_text="Attention, modifier ici le tarif ne changera pas automatiquement le montant de la prestation.")
    tarif_ligne = forms.ModelChoiceField(label="Ligne tarifaire", widget=ModelSelect2Widget(
        {"lang": "fr", "data-width": "100%", "data-minimum-input-length": 0}, search_fields=['nom_tarif__nom__icontains'],
        dependent_fields={"tarif": "tarif"}), queryset=TarifLigne.objects.all(), required=False,
        help_text="Attention, modifier ici la ligne tarifaire ne changera pas automatiquement le montant de la prestation.")


    class Meta:
        model = Prestation
        fields = "__all__"
        widgets = {
            "date": DatePickerWidget(),
            "facture": Facture_prestation(),
        }
        labels = {
            "montant_initial": "Montant initial",
            "montant": "Montant final",
        }
        help_texts = {
            "montant_initial": "Le montant initial est égal à quantité x montant unitaire.",
            "montant": "Le montant final est égal à montant initial - total des déductions.",
        }

    def __init__(self, *args, **kwargs):
        idfamille = kwargs.pop("idfamille")
        mode_ajout = kwargs.pop("mode_ajout", False)
        super(Formulaire, self).__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = 'famille_prestations_form'
        self.helper.form_method = 'post'

        self.helper.form_class = 'form-horizontal'
        self.helper.label_class = 'col-md-2'
        self.helper.field_class = 'col-md-10'

        if mode_ajout:
            self.fields["categorie"].initial = "autre"
            self.fields["categorie"].widget = forms.HiddenInput()

        self.fields["facture"].widget = forms.HiddenInput()


        # Date
        if not self.instance.pk:
            self.fields["date"].initial = datetime.date.today()

        # Individu
        rattachements = Rattachement.objects.select_related("individu").filter(famille_id=idfamille).order_by("individu__nom", "individu__prenom")
        self.fields["individu"].choices = [(None, "---------")] + [(rattachement.individu.idindividu, rattachement.individu) for rattachement in rattachements]

        # Activité
        if self.instance.pk:
            for champ in ("date", "categorie", "individu", "label", "activite", "categorie_tarif", "tarif", "quantite", "montant_unitaire", "montant_initial", "tva", "tarif_ligne"):
                self.fields[champ].disabled = True
                self.fields[champ].help_text = "Ce champ n'est pas modifiable car la prestation est générée par l'inscription."
        activites = {inscription.activite_id: inscription.activite.nom for inscription in Inscription.objects.select_related("activite").filter(famille_id=idfamille)}
        self.fields["activite"].choices = [(None, "---------")] + [(idactivite, nom_activite) for idactivite, nom_activite in activites.items()]

        # Si prestation facturée
        if self.instance.facture:
            for champ in ("date", "categorie", "individu", "activite", "categorie_tarif", "tarif", "quantite", "montant_unitaire", "montant_initial", "montant", "tva", "tarif_ligne"):
                self.fields[champ].disabled = True
                self.fields[champ].help_text = "Ce champ n'est pas modifiable car la prestation est déjà facturée."

        self.fields["consommations"].initial = self.instance.pk

        # Affichage
        self.helper.layout = Layout(
            Commandes(annuler_url="{{ view.get_success_url }}"),
            Hidden('famille', value=idfamille, id="id_famille"),
            Fieldset("Généralités",
                Field('date'),
                Field('categorie'),
                Field('label'),
                Field('individu'),
                Field('facture'),
            ),
            Fieldset("Activité",
                Field('activite'),
                Field('categorie_tarif'),
            #    Field('tarif'),
            #    Field('tarif_ligne'),
                id="fieldset_activite",
            ),
            Fieldset("Tarification",
            #    PrependedText('tva', '%'),
                PrependedText('montant_unitaire', utils_preferences.Get_symbole_monnaie()),
                Field('quantite'),
                PrependedText('montant_initial', utils_preferences.Get_symbole_monnaie()),
                PrependedText('montant', utils_preferences.Get_symbole_monnaie()),
            ),
            #Fieldset("Comptabilité",
            #    Field('code_compta'),
            #    Field('code_analytique'),
            #    Field('code_produit_local'),
            #),

            #Fieldset("Consommations associées",
            #    Field('consommations'),
            #    id="fieldset_consommations",
            #),
            Fieldset("Déductions",
                Div(
                    Div(
                        HTML("<label class='col-form-label col-md-2 requiredField'><b></b></label>"),
                        Div(
                            Formset("formset_combi"),
                            css_class="controls col-md-10"
                        ),
                        css_class="form-group row"
                    ),

                ),
            ),
            HTML(EXTRA_HTML),
        )

    def clean(self):
        if not self.cleaned_data["activite"]:
            self.add_error("activite", "Ce champ est obligatoire.")
            self.cleaned_data["categorie_tarif"] = None
        if not self.cleaned_data["categorie_tarif"]:
            self.cleaned_data["tarif"] = None
        if not self.cleaned_data["tarif"]:
            self.cleaned_data["tarif_ligne"] = None
        return self.cleaned_data

EXTRA_HTML = """
<div class="text-center my-3">
    <button type="button"
            class="btn btn-sm btn-primary"
            data-toggle="modal"
            data-target="#modalTypeDeduction">
        Ajouter un nouveau type de déduction
    </button>
</div>

<div class="modal fade" id="modalTypeDeduction" tabindex="-1" role="dialog">
  <div class="modal-dialog modal-dialog-centered" role="document">
    <div class="modal-content">

      <div class="modal-header">
        <h5 class="modal-title">Ajouter un type de déduction</h5>
        <button type="button" class="close" data-dismiss="modal">
          <span>&times;</span>
        </button>
      </div>

      <div class="modal-body">

        <!-- Nom -->
        <div class="form-group row">
          <label class="col-sm-4 col-form-label">
            Nom
          </label>
          <div class="col-sm-8">
            <input type="text"
                   id="nom_type_deduction_modal"
                   class="form-control form-control-sm"
                   placeholder="Ex : Aide commune Obernai">
          </div>
        </div>

        <!-- Structure -->
        <div class="form-group row">
          <label class="col-sm-4 col-form-label">
            Structure
          </label>
          <div class="col-sm-8">
            <select id="structure_type_deduction_modal"
                    class="form-control form-control-sm">
              {% if request.user.is_staff %}
                  <option value="">Mouvement (toutes les structures)</option>
              {% else %}
                  <option value="">---------</option>
              {% endif %}
              {% for structure in request.user.structures.all %}
                  <option value="{{ structure.pk }}">{{ structure }}</option>
              {% endfor %}
            </select>
          </div>
        </div>

        <!-- Remboursée par un tiers -->
        <div class="form-group row">
          <div class="col-sm-4"></div>
          <div class="col-sm-8">
            <div class="custom-control custom-checkbox">
              <input type="checkbox"
                     class="custom-control-input"
                     id="remb_type_deduction_modal"
                     checked>
              <label class="custom-control-label"
                     for="remb_type_deduction_modal">
                Déduction payée par un tiers
              </label>
            </div>
          </div>
        </div>

        <!-- Messages -->
        <div class="row">
          <div class="col-sm-12">
            <div class="alert d-none mt-2" id="typeDeductionMessage"></div>
          </div>
        </div>

      </div>

      <div class="modal-footer">
        <button type="button"
                class="btn btn-secondary btn-sm"
                data-dismiss="modal">
          Annuler
        </button>
        <button type="button"
                class="btn btn-primary btn-sm"
                id="saveTypeDeduction">
          Enregistrer
        </button>
      </div>

    </div>
  </div>
</div>



<script>
//type déduction
var is_staff_type_deduction = {{ request.user.is_staff|yesno:"true,false" }};
$(document).ready(function () {

    $('#saveTypeDeduction').click(function () {

        let data = {
            nom_type_deduction: $('#nom_type_deduction_modal').val().trim(),
            structure: $('#structure_type_deduction_modal').val(),
            remb: $('#remb_type_deduction_modal').is(':checked'),
            csrfmiddlewaretoken: '{{ csrf_token }}'
        };

        let messageBox = $('#typeDeductionMessage');
        messageBox.addClass('d-none').removeClass('alert-success alert-danger');

        if (!data.nom_type_deduction || (!data.structure && !is_staff_type_deduction)) {
            messageBox
                .removeClass('d-none')
                .addClass('alert alert-danger')
                .text("Le nom et la structure sont obligatoires.");
            return;
        }

        $.post("{% url 'ajouter_type_deduction' %}", data)
            .done(function (response) {
                if (response.success) {
                    messageBox
                        .removeClass('d-none')
                        .addClass('alert alert-success')
                        .text(response.message);

                    setTimeout(function () {
                        $('#modalTypeDeduction').modal('hide');
                        location.reload();
                    }, 800);
                } else {
                    messageBox
                        .removeClass('d-none')
                        .addClass('alert alert-danger')
                        .text(response.message);
                }
            })
            .fail(function () {
                messageBox
                    .removeClass('d-none')
                    .addClass('alert alert-danger')
                    .text("Erreur serveur.");
            });
    });

});



// Sur sélection de l'individu
function On_selection_individu() {
    $('#fieldset_activite').hide();
    if ($("#id_individu").val()) {
        $('#fieldset_activite').show();
    };
    var idindividu = $("#id_individu").val();
    var idfamille = $("#id_famille").val();
    var idactivite = $("#id_activite").val();
    $.ajax({ 
        type: "POST",
        url: "{% url 'ajax_get_activites_prestation' %}",
        data: {
            'idindividu': idindividu,
            'idfamille': idfamille,
        },
        success: function (data) { 
            $("#id_activite").html(data); 
            $("#id_activite").val(idactivite);
            if (data == '') {
                $("#fieldset_activite").hide()
            } else {
                $("#fieldset_activite").show()
            }
            On_change_activite();
        }
    });
}
$(document).ready(function() {
    $('#id_individu').on('change', On_selection_individu);
    On_selection_individu.call($('#id_individu').get(0));
});


// Actualise la liste des catégories de tarifs
function On_change_activite() {
    var idactivite = $("#id_activite").val();
    var idcategorie_tarif = $("#id_categorie_tarif").val();
    if (idactivite == '') {
        $("#div_id_categorie_tarif").hide()
    } else {
        $("#div_id_categorie_tarif").hide()
    }
    On_change_categorie_tarif();
};
$(document).ready(function() {
    $('#id_activite').change(On_change_activite);
    On_change_activite.call($('#id_activite').get(0));
});


// Actualise la liste des tarifs
function On_change_categorie_tarif() {
    var idactivite = $("#id_activite").val();
    var idcategorie_tarif = $("#id_categorie_tarif").val();
    var idtarif = $("#id_tarif").val();
    if ((idactivite == '') | (idcategorie_tarif == '')) {
        $("#div_id_tarif").hide();
    } else {
        $("#div_id_tarif").show();
    };
    On_change_tarif();
};
$(document).ready(function() {
    $('#id_categorie_tarif').change(On_change_categorie_tarif);
    On_change_categorie_tarif.call($('#id_categorie_tarif').get(0));
});


// Actualise la liste des lignes de tarifs
function On_change_tarif() {
    var idtarif = $("#id_tarif").val();
    var idactivite = $("#id_activite").val();
    var idcategorie_tarif = $("#id_categorie_tarif").val();
    if ((idactivite == '') | (idtarif == '') | (idcategorie_tarif == '')) {
        $("#div_id_tarif_ligne").hide()
    } else {
        $("#div_id_tarif_ligne").show()
    }
};
$(document).ready(function() {
    $('#id_tarif').change(On_change_tarif);
    On_change_tarif.call($('#id_tarif').get(0));
});


// Calcul du total des déductions

function formset_apres_ajout(row) {
    init_calcul_montant_final();
};
    
function formset_apres_suppression(row) {
    init_calcul_montant_final();
};

function init_calcul_montant_final() {
    $("input[name*='-montant']").on('input', function() {
        calcul_montant_final();
    });
    calcul_montant_final();
};

function calcul_montant_final() {

    // Calcule le total des déductions
    var total_deductions = 0.0;
    $("input[name*='-montant']").filter(':visible').each(function(){
        var montant = parseFloat($(this).val());
        if (montant){
            total_deductions = total_deductions + montant;
        };
    });
    
    // Calcule le montant initial
    var quantite = $("#id_quantite").val();
    var montant_unitaire = $("#id_montant_unitaire").val();
    var montant_initial = montant_unitaire * quantite;
    $("#id_montant_initial").val(montant_initial.toFixed(2));
    
    // Affiche le montant final
    var montant_final = montant_initial - total_deductions;
    $("#id_montant").val(montant_final.toFixed(2));
    
};

$(document).ready(function() {
    // Calcule le montant unitaire
    var quantite = $("#id_quantite").val();
    var montant_initial = $("#id_montant_initial").val();
    var montant_unitaire = montant_initial / quantite;
    $("#id_montant_unitaire").val(montant_unitaire.toFixed(2));
    
    // Calcule le montant final
    $("#id_montant_unitaire, #id_montant_initial, #id_quantite").on('input', function() {
        calcul_montant_final();
    });
    init_calcul_montant_final();
    
    // Désactive le montant initial et le montant final
    $("#id_montant_initial").prop('readonly', 'true');
    $("#id_montant").prop('readonly', 'true');

    // Désactive les déductions si prestation facturée
    if ($("#id_facture").val()) {
        $("input[name*='deduction_set']").prop('readonly', 'true');
        $(".delete-row-deduction_set").prop('hidden', true);
        $(".add-row-deduction_set").prop('hidden', true);
    };
        
});

</script>
"""


class Formulaire_rapide(FormulaireBase, ModelForm):
    """
    Saisie express d'une prestation depuis l'écran de règlement.

    Sert à créer en deux clics une prestation manquante (un don supplémentaire, par
    exemple) pour pouvoir y ventiler le règlement en cours. On ne garde donc que le
    strict nécessaire : la date est celle du jour, la catégorie est "Autre" et aucune
    déduction n'est proposée.
    """
    activite = forms.ModelChoiceField(label="Activité", required=False,
                                      queryset=Activite.objects.none(),
                                      widget=Select2Widget({"lang": "fr", "data-width": "100%"}))

    class Meta:
        model = Prestation
        fields = ["label", "individu", "activite", "montant"]
        labels = {"label": "Intitulé", "montant": "Montant"}

    def __init__(self, *args, **kwargs):
        self.idfamille = kwargs.pop("idfamille")
        super(Formulaire_rapide, self).__init__(*args, **kwargs)
        self.helper = FormHelper()
        self.helper.form_id = "famille_prestation_rapide_form"
        self.helper.form_method = "post"
        self.helper.form_tag = False
        self.helper.form_class = "form-horizontal"
        self.helper.label_class = "col-md-3"
        self.helper.field_class = "col-md-9"

        self.fields["label"].required = True
        self.fields["montant"].required = True

        # Individus rattachés à la famille
        rattachements = Rattachement.objects.select_related("individu").filter(
            famille_id=self.idfamille).order_by("individu__nom", "individu__prenom")
        self.fields["individu"].choices = [(None, "---------")] + [
            (rattachement.individu_id, rattachement.individu) for rattachement in rattachements]
        self.fields["individu"].required = False

        # Activités : uniquement celles où la famille est inscrite, et visibles par
        # l'utilisateur. Sans le filtre sur les structures, on pouvait créer la prestation
        # sur une activité d'une autre structure, que la table de ventilation n'affiche
        # pas : la prestation devenait impossible à ventiler.
        # Le champ est masqué s'il ne reste rien, pour ne pas encombrer une saisie de don.
        idactivites = Inscription.objects.filter(famille_id=self.idfamille).values_list("activite_id", flat=True)
        queryset_activites = Activite.objects.filter(
            pk__in=set(idactivites), structure__in=self.request.user.structures.all()).order_by("-date_fin")
        self.fields["activite"].queryset = queryset_activites

        champs = [Field("label"), Field("individu")]
        if queryset_activites.exists():
            champs.append(Field("activite"))
        else:
            del self.fields["activite"]
        champs.append(PrependedText("montant", utils_preferences.Get_symbole_monnaie()))
        self.helper.layout = Layout(*champs)

    def save(self, commit=True):
        prestation = super(Formulaire_rapide, self).save(commit=False)
        prestation.famille_id = self.idfamille
        prestation.categorie = "autre"
        prestation.date = datetime.date.today()
        prestation.date_valeur = prestation.date
        prestation.quantite = 1
        # Aucune déduction n'étant saisie ici, le montant initial est le montant final
        prestation.montant_initial = prestation.montant
        if commit:
            prestation.save()
        return prestation
