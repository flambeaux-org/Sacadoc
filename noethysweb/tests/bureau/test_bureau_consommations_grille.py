"""Grille des consommations (gestionnaire) : calcul AJAX des prestations selon les tarifs et enregistrement.

Le navigateur envoie d'abord les cases touchées à /consommations/facturer (calcul des prestations d'après les tarifs de
l'activité), puis poste l'ensemble au gestionnaire pour l'enregistrement : les tests rejouent ces deux étapes.
"""

import datetime
from decimal import Decimal

import pytest
from core.models import (
    Aide, CategorieTarif, CombiAide, CombiTarif, Consommation, Deduction, Facture, MemoJournee, NomTarif, Ouverture,
    Prestation, Tarif, TarifLigne, Unite, Ventilation,
)
from tests.bureau.consommations_helpers import (  # noqa: F401
    JOUR, case_dict, conso_dict, dict_presta, enregistrer, facturer, grille, payload, reglement_ventile, saisir,
)
from tests.unit.factories import GroupeFactory

# Droits absents des groupes de directeurs : ces pages ne s'ouvrent en production que pour un superutilisateur
pytestmark = pytest.mark.droits("gestionnaire_conso")


# ---------------------------------------------------------------------------------------------------------------------
# Calcul des prestations (AJAX "facturer") : montants selon la configuration du tarif
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.django_db
class TestCalculPrestations:
    def test_montant_unique_cree_la_prestation_du_tarif(self, directeur_client, grille):
        retour = facturer(directeur_client, payload(grille, [conso_dict(grille)]))
        (presta,) = retour["nouvelles_prestations"].values()
        assert presta["montant"] == presta["montant_initial"] == 10.0
        assert presta["label"] == "Tarif journée"
        assert (presta["tarif"], presta["tarif_ligne"]) == (grille["tarif"].pk, grille["ligne"].pk)
        assert (presta["famille"], presta["individu"], presta["activite"]) == (grille["famille"].pk, grille["enfant"].pk, grille["activite"].pk)
        # rien n'est écrit en base tant que la grille n'est pas enregistrée
        assert not Prestation.objects.exists() and not Consommation.objects.exists()

    @pytest.mark.parametrize("montant", ["7.50", "12", "0.99"])
    def test_le_montant_suit_la_ligne_du_tarif(self, directeur_client, grille, montant):
        TarifLigne.objects.filter(pk=grille["ligne"].pk).update(montant_unique=Decimal(montant))
        retour = facturer(directeur_client, payload(grille, [conso_dict(grille)]))
        (presta,) = retour["nouvelles_prestations"].values()
        assert Decimal(str(presta["montant"])) == Decimal(montant)

    def test_label_prestation_personnalise(self, directeur_client, grille):
        Tarif.objects.filter(pk=grille["tarif"].pk).update(label_prestation="autre:Garderie du lundi")
        (presta,) = facturer(directeur_client, payload(grille, [conso_dict(grille)]))["nouvelles_prestations"].values()
        assert presta["label"] == "Garderie du lundi"

    def test_tva_et_code_compta_recopies(self, directeur_client, grille):
        Tarif.objects.filter(pk=grille["tarif"].pk).update(tva=Decimal("5.5"), code_compta="706")
        (presta,) = facturer(directeur_client, payload(grille, [conso_dict(grille)]))["nouvelles_prestations"].values()
        assert (Decimal(str(presta["tva"])), presta["code_compta"]) == (Decimal("5.5"), "706")

    @pytest.mark.parametrize("etat, facture", [("reservation", True), ("present", True), ("absentj", False), ("attente", False), ("refus", False)])
    def test_seuls_les_etats_du_tarif_sont_factures(self, directeur_client, grille, etat, facture):
        retour = facturer(directeur_client, payload(grille, [conso_dict(grille, etat=etat)]))
        assert bool(retour["nouvelles_prestations"]) is facture

    def test_absence_injustifiee_facturee_si_le_tarif_la_couvre(self, directeur_client, grille):
        assert not facturer(directeur_client, payload(grille, [conso_dict(grille, etat="absenti")]))["nouvelles_prestations"]
        Tarif.objects.filter(pk=grille["tarif"].pk).update(etats=["reservation", "present", "absenti"])
        assert facturer(directeur_client, payload(grille, [conso_dict(grille, etat="absenti")]))["nouvelles_prestations"]

    def test_penalite_pourcentage_sur_absence_injustifiee(self, directeur_client, grille):
        Tarif.objects.filter(pk=grille["tarif"].pk).update(
            etats=["reservation", "present", "absenti"], penalite="pourcentage", penalite_pourcentage=Decimal("50"),
            penalite_label="Pénalité {LABEL_PRESTATION}")
        (presta,) = facturer(directeur_client, payload(grille, [conso_dict(grille, etat="absenti")]))["nouvelles_prestations"].values()
        assert presta["montant"] == 5.0
        assert presta["label"] == "Pénalité Tarif journée"
        # la présence, elle, n'est pas pénalisée
        (presta,) = facturer(directeur_client, payload(grille, [conso_dict(grille, etat="present")]))["nouvelles_prestations"].values()
        assert presta["montant"] == 10.0

    def test_unite_quantite_multiplie_le_montant(self, directeur_client, grille):
        Unite.objects.filter(pk=grille["unite"].pk).update(type="Quantite")
        (presta,) = facturer(directeur_client, payload(grille, [conso_dict(grille, quantite=3)]))["nouvelles_prestations"].values()
        assert (presta["montant"], presta["quantite"]) == (30.0, 3)

    def test_tarif_non_encore_valide_ou_expire_ignore(self, directeur_client, grille):
        Tarif.objects.filter(pk=grille["tarif"].pk).update(date_debut=JOUR + datetime.timedelta(days=1))
        assert not facturer(directeur_client, payload(grille, [conso_dict(grille)]))["nouvelles_prestations"]
        Tarif.objects.filter(pk=grille["tarif"].pk).update(date_debut=datetime.date(2020, 1, 1), date_fin=JOUR - datetime.timedelta(days=1))
        assert not facturer(directeur_client, payload(grille, [conso_dict(grille)]))["nouvelles_prestations"]
        Tarif.objects.filter(pk=grille["tarif"].pk).update(date_fin=JOUR)
        assert facturer(directeur_client, payload(grille, [conso_dict(grille)]))["nouvelles_prestations"]

    def test_tarif_limite_a_un_groupe(self, directeur_client, grille):
        autre_groupe = GroupeFactory(activite=grille["activite"], nom="G2")
        grille["tarif"].groupes.add(autre_groupe)
        assert not facturer(directeur_client, payload(grille, [conso_dict(grille)]))["nouvelles_prestations"]
        grille["tarif"].groupes.add(grille["groupe"])
        assert facturer(directeur_client, payload(grille, [conso_dict(grille)]))["nouvelles_prestations"]

    def test_tarif_dune_autre_categorie_ignore(self, directeur_client, grille):
        autre = CategorieTarif.objects.create(activite=grille["activite"], nom="Réduit")
        c = conso_dict(grille, categorie_tarif=autre.pk)
        data = payload(grille, [c])
        data["cases_touchees"][c["key_case"]]["categorie_tarif"] = autre.pk
        assert not facturer(directeur_client, data)["nouvelles_prestations"]

    def test_montant_unique_en_fonction_de_la_date(self, directeur_client, grille):
        Tarif.objects.filter(pk=grille["tarif"].pk).update(methode="montant_unique_date")
        TarifLigne.objects.filter(pk=grille["ligne"].pk).update(date=JOUR, montant_unique=Decimal("8"), label="Jour spécial")
        TarifLigne.objects.create(activite=grille["activite"], tarif=grille["tarif"], num_ligne=2, date=JOUR + datetime.timedelta(days=1), montant_unique=Decimal("99"))
        (presta,) = facturer(directeur_client, payload(grille, [conso_dict(grille)]))["nouvelles_prestations"].values()
        assert (presta["montant"], presta["label"]) == (8.0, "Jour spécial")

    def test_combinaison_de_deux_unites_donne_une_seule_prestation(self, directeur_client, grille):
        unite2 = Unite.objects.create(activite=grille["activite"], ordre=2, nom="Repas", abrege="R")
        Ouverture.objects.create(activite=grille["activite"], unite=unite2, groupe=grille["groupe"], date=JOUR)
        tarif2 = Tarif.objects.create(activite=grille["activite"], nom_tarif=NomTarif.objects.create(activite=grille["activite"], nom="Journée + repas"),
                                      date_debut=datetime.date(2020, 1, 1), etats=["reservation", "present"])
        tarif2.categories_tarifs.add(grille["categorie"])
        TarifLigne.objects.create(activite=grille["activite"], tarif=tarif2, num_ligne=1, montant_unique=Decimal("15"))
        combi = CombiTarif.objects.create(tarif=tarif2, type="JOURN")
        combi.unites.set([grille["unite"], unite2])
        c1 = conso_dict(grille)
        c2 = conso_dict(grille, unite=unite2.pk, key_case="%s_%s_%s" % (JOUR, grille["inscription"].pk, unite2.pk))
        retour = facturer(directeur_client, payload(grille, [c1, c2]))
        # le tarif à 2 unités l'emporte sur le tarif à 1 unité : une seule prestation de 15 EUR
        (presta,) = retour["nouvelles_prestations"].values()
        assert (presta["montant"], presta["label"]) == (15.0, "Journée + repas")
        assert set(retour["modifications_idprestation"].values()) == {presta["prestation"]}
        # avec la seule 1re unité, c'est le tarif simple
        (presta,) = facturer(directeur_client, payload(grille, [c1]))["nouvelles_prestations"].values()
        assert presta["montant"] == 10.0

    def test_prestation_identique_deja_presente_est_reutilisee(self, directeur_client, grille):
        retour = saisir(directeur_client, grille, [conso_dict(grille)])
        (idpresta,) = Prestation.objects.values_list("pk", flat=True)
        c = Consommation.objects.get()
        dict_c = conso_dict(grille, pk=c.pk, prestation=idpresta, dirty=False)
        prestations = {str(idpresta): {
            "date": str(JOUR), "categorie": "consommation", "label": "Tarif journée", "montant_initial": 10.0, "montant": 10.0,
            "activite": grille["activite"].pk, "tarif": grille["tarif"].pk, "facture": None, "famille": grille["famille"].pk,
            "individu": grille["enfant"].pk, "categorie_tarif": grille["categorie"].pk, "temps_facture": None, "quantite": 1,
            "tarif_ligne": grille["ligne"].pk, "forfait_date_debut": None, "forfait_date_fin": None, "forfait": None, "aides": [],
        }}
        retour = facturer(directeur_client, payload(grille, [dict_c], prestations))
        assert retour["nouvelles_prestations"] == {} and retour["anciennes_prestations"] == []
        assert retour["modifications_idprestation"] == {dict_c["key_case"]: str(idpresta)}

    def test_changement_de_montant_remplace_la_prestation(self, directeur_client, grille):
        saisir(directeur_client, grille, [conso_dict(grille)])
        ancienne = Prestation.objects.get()
        TarifLigne.objects.filter(pk=grille["ligne"].pk).update(montant_unique=Decimal("11"))
        c = Consommation.objects.get()
        prestations = {str(ancienne.pk): dict_presta(grille, ancienne)}
        retour = facturer(directeur_client, payload(grille, [conso_dict(grille, pk=c.pk, prestation=ancienne.pk, dirty=True)], prestations))
        (nouvelle,) = retour["nouvelles_prestations"].values()
        assert nouvelle["montant"] == 11.0
        assert retour["anciennes_prestations"] == [str(ancienne.pk)]

    def test_prestation_facturee_est_conservee_meme_si_le_tarif_change(self, directeur_client, grille):
        saisir(directeur_client, grille, [conso_dict(grille)])
        ancienne = Prestation.objects.get()
        facture = Facture.objects.create(numero=1, famille=grille["famille"], date_edition=JOUR, date_debut=JOUR, date_fin=JOUR, total=10)
        Prestation.objects.filter(pk=ancienne.pk).update(facture=facture)
        TarifLigne.objects.filter(pk=grille["ligne"].pk).update(montant_unique=Decimal("50"))
        c = Consommation.objects.get()
        prestations = {str(ancienne.pk): dict_presta(grille, ancienne, facture=facture.pk)}
        retour = facturer(directeur_client, payload(grille, [conso_dict(grille, pk=c.pk, prestation=ancienne.pk, dirty=True)], prestations))
        assert retour["nouvelles_prestations"] == {} and retour["anciennes_prestations"] == []
        assert retour["modifications_idprestation"] == {"%s_%s_%s" % (JOUR, grille["inscription"].pk, grille["unite"].pk): str(ancienne.pk)}

    def test_prestation_ventilee_nest_pas_supprimee_quand_la_conso_disparait(self, directeur_client, grille, reglement_ventile):
        saisir(directeur_client, grille, [conso_dict(grille)])
        presta = Prestation.objects.get()
        reglement_ventile(presta)
        c = Consommation.objects.get()
        prestations = {str(presta.pk): dict_presta(grille, presta)}
        data = payload(grille, [], prestations, {"consommations": [c.pk], "prestations": [], "memos": []})
        data["cases_touchees"] = {"%s_%s_%s" % (JOUR, grille["inscription"].pk, grille["unite"].pk): case_dict(grille)}
        retour = facturer(directeur_client, data)
        assert retour["anciennes_prestations"] == []


# ---------------------------------------------------------------------------------------------------------------------
# Enregistrement de la grille (POST du gestionnaire)
# ---------------------------------------------------------------------------------------------------------------------

@pytest.mark.django_db
class TestEnregistrementGrille:
    def test_ajout_dune_reservation_cree_la_conso_et_sa_prestation(self, directeur_client, grille):
        saisir(directeur_client, grille, [conso_dict(grille, heure_debut="08:00", heure_fin="12:00")])
        conso = Consommation.objects.get()
        assert (conso.individu, conso.inscription, conso.activite, conso.unite, conso.groupe) == (
            grille["enfant"], grille["inscription"], grille["activite"], grille["unite"], grille["groupe"])
        assert (conso.date, conso.etat, conso.quantite) == (JOUR, "reservation", 1)
        assert (conso.heure_debut, conso.heure_fin) == (datetime.time(8), datetime.time(12))
        presta = Prestation.objects.get()
        assert conso.prestation == presta
        assert (presta.montant, presta.montant_initial, presta.categorie, presta.date) == (Decimal("10"), Decimal("10"), "consommation", JOUR)
        assert (presta.famille, presta.individu, presta.activite, presta.tarif, presta.tarif_ligne, presta.categorie_tarif) == (
            grille["famille"], grille["enfant"], grille["activite"], grille["tarif"], grille["ligne"], grille["categorie"])

    def test_passage_en_present_conserve_la_prestation(self, directeur_client, grille):
        saisir(directeur_client, grille, [conso_dict(grille)])
        presta = Prestation.objects.get()
        c = Consommation.objects.get()
        enregistrer(directeur_client, {
            "consommations": {"k": [conso_dict(grille, pk=c.pk, etat="present", prestation=presta.pk)]},
            "prestations": {str(presta.pk): dict_presta(grille, presta)},
            "suppressions": {"consommations": [], "prestations": [], "memos": []}, "memos": {},
        })
        c.refresh_from_db()
        assert c.etat == "present" and c.prestation_id == presta.pk
        presta.refresh_from_db()
        assert presta.montant == Decimal("10")

    def test_conso_non_modifiee_nest_pas_touchee(self, directeur_client, grille):
        saisir(directeur_client, grille, [conso_dict(grille)])
        c = Consommation.objects.get()
        enregistrer(directeur_client, {
            "consommations": {"k": [conso_dict(grille, pk=c.pk, etat="absentj", dirty=False, prestation=c.prestation_id)]},
            "prestations": {}, "suppressions": {"consommations": [], "prestations": [], "memos": []}, "memos": {},
        })
        c.refresh_from_db()
        assert c.etat == "reservation"

    def test_suppression_de_la_conso_et_de_sa_prestation(self, directeur_client, grille):
        saisir(directeur_client, grille, [conso_dict(grille)])
        c, presta = Consommation.objects.get(), Prestation.objects.get()
        enregistrer(directeur_client, {
            "consommations": {}, "prestations": {}, "memos": {},
            "suppressions": {"consommations": [c.pk], "prestations": [presta.pk], "memos": []},
        })
        assert not Consommation.objects.exists() and not Prestation.objects.exists()

    def test_prestation_ventilee_survit_a_la_suppression(self, directeur_client, grille, reglement_ventile):
        saisir(directeur_client, grille, [conso_dict(grille)])
        c, presta = Consommation.objects.get(), Prestation.objects.get()
        reglement_ventile(presta)
        enregistrer(directeur_client, {
            "consommations": {}, "prestations": {}, "memos": {},
            "suppressions": {"consommations": [c.pk], "prestations": [presta.pk], "memos": []},
        })
        assert not Consommation.objects.exists()
        assert Prestation.objects.filter(pk=presta.pk).exists() and Ventilation.objects.count() == 1

    def test_repasser_en_absence_justifiee_supprime_la_prestation(self, directeur_client, grille):
        """Parcours grille : un clic change l'état, le recalcul retire la prestation devenue sans objet."""
        saisir(directeur_client, grille, [conso_dict(grille)])
        c, presta = Consommation.objects.get(), Prestation.objects.get()
        prestations = {str(presta.pk): dict_presta(grille, presta)}
        saisir(directeur_client, grille, [conso_dict(grille, pk=c.pk, etat="absentj", prestation=presta.pk)], prestations)
        c.refresh_from_db()
        assert c.etat == "absentj" and c.prestation_id is None
        assert not Prestation.objects.exists()

    def test_memo_journalier(self, directeur_client, grille):
        memo = {"date": str(JOUR), "inscription": grille["inscription"].pk, "texte": "Allergie", "pk": None, "dirty": True}
        enregistrer(directeur_client, {"consommations": {}, "prestations": {}, "suppressions": {"consommations": [], "prestations": [], "memos": []}, "memos": {"k": memo}})
        m = MemoJournee.objects.get()
        assert (m.texte, m.date, m.inscription) == ("Allergie", JOUR, grille["inscription"])
        enregistrer(directeur_client, {"consommations": {}, "prestations": {}, "suppressions": {"consommations": [], "prestations": [], "memos": []},
                                       "memos": {"k": {**memo, "pk": m.pk, "texte": "Allergie aux noix"}}})
        m.refresh_from_db()
        assert m.texte == "Allergie aux noix"
        enregistrer(directeur_client, {"consommations": {}, "prestations": {}, "memos": {}, "suppressions": {"consommations": [], "prestations": [], "memos": [m.pk]}})
        assert not MemoJournee.objects.exists()

    def test_historique_enregistre(self, directeur_client, grille):
        from core.models import Historique
        saisir(directeur_client, grille, [conso_dict(grille)])
        titres = set(Historique.objects.values_list("titre", flat=True))
        assert {"Ajout d'une consommation", "Ajout d'une prestation"} <= titres

    def test_aide_journaliere_deduite_du_montant(self, directeur_client, grille):
        aide = Aide.objects.create(famille=grille["famille"], activite=grille["activite"], nom="Aide CAF", date_debut=datetime.date(2020, 1, 1), date_fin=datetime.date(2999, 12, 31),
                                    jours_scolaires=list("0123456"), jours_vacances=list("0123456"))
        aide.individus.add(grille["enfant"])
        combi = CombiAide.objects.create(aide=aide, montant=Decimal("4"))
        combi.unites.add(grille["unite"])
        (presta,) = facturer(directeur_client, payload(grille, [conso_dict(grille)]))["nouvelles_prestations"].values()
        assert (presta["montant_initial"], presta["montant"]) == (10.0, 6.0)
        assert [(a["label"], a["montant"]) for a in presta["aides"]] == [("Aide CAF", 4.0)]

    @pytest.mark.xfail(strict=True, raises=ValueError, reason=(
        "BUG: consommations/views/grille.py Save_grille: Deduction.objects.create(label=dict_aide['label']) passe le nom de l'aide (str) "
        "a Deduction.label qui est une ForeignKey TypeDeduction : l'enregistrement d'une prestation avec aide plante"))
    def test_enregistrement_dune_prestation_avec_aide(self, directeur_client, grille):
        aide = Aide.objects.create(famille=grille["famille"], activite=grille["activite"], nom="Aide CAF", date_debut=datetime.date(2020, 1, 1), date_fin=datetime.date(2999, 12, 31),
                                    jours_scolaires=list("0123456"), jours_vacances=list("0123456"))
        aide.individus.add(grille["enfant"])
        CombiAide.objects.create(aide=aide, montant=Decimal("4")).unites.add(grille["unite"])
        saisir(directeur_client, grille, [conso_dict(grille)])
        assert Prestation.objects.get().montant == Decimal("6")
        assert Deduction.objects.get().montant == Decimal("4")

