"""Outils de la grille : traitement par lot, forfaits crédit, liste des consommations, détail d'une case."""

import datetime
import json
from decimal import Decimal

import pytest
from core.models import CombiTarif, Consommation, NomTarif, Prestation, Rattachement, Tarif, TarifLigne
from django.urls import reverse
from tests.bureau.consommations_helpers import (  # noqa: F401
    AJAX, JOUR, autre_grille, conso_dict, facturer, grille, payload,
)
from tests.bureau.test_bureau_consommations_listes import creer_conso

# Droits absents des groupes de directeurs : ces pages ne s'ouvrent en production que pour un superutilisateur
pytestmark = pytest.mark.droits("consommations_traitement_lot", "liste_consommations", "gestionnaire_conso")


def fr(date):
    return date.strftime("%d/%m/%Y")


def donnees_lot(g, **kw):
    rattachement = Rattachement.objects.get(famille=g["famille"], individu=g["enfant"])
    data = {
        "action_type": "SAISIE", "date_debut": fr(JOUR), "date_fin": fr(JOUR + datetime.timedelta(days=6)),
        "jours_scolaires": list("0123456"), "jours_vacances": list("0123456"), "frequence_type": "1", "inclure_feries": "on",
        "individus_coches": json.dumps([rattachement.pk]), "idactivite": g["activite"].pk, "unite_%d" % g["unite"].pk: "on",
    }
    data.update(kw)
    return data


@pytest.mark.django_db
class TestTraitementParLot:
    def test_pages(self, directeur_client, grille):
        assert directeur_client.get(reverse("consommations_traitement_lot")).status_code == 200
        r = directeur_client.get(reverse("consommations_traitement_lot_liste", args=[grille["activite"].pk]))
        assert r.status_code == 200 and r.context["idactivite"] == grille["activite"].pk
        assert [u.pk for u in r.context["data"]["liste_unites"]] == [grille["unite"].pk]

    def test_la_selection_de_lactivite_redirige_vers_la_liste(self, directeur_client, grille):
        r = directeur_client.post(reverse("consommations_traitement_lot"), {"activite": grille["activite"].pk})
        assert r.status_code == 302 and r.url == reverse("consommations_traitement_lot_liste", args=[grille["activite"].pk])

    def test_saisie_par_lot_cree_les_consos_ouvertes_et_leurs_prestations(self, directeur_client, grille):
        r = directeur_client.post(reverse("ajax_consommations_traitement_lot"), donnees_lot(grille), **AJAX)
        assert r.status_code == 200 and r.json() == {"success": True}
        conso = Consommation.objects.get()  # seule la date ouverte reçoit une consommation
        assert (conso.date, conso.etat, conso.unite, conso.individu) == (JOUR, "reservation", grille["unite"], grille["enfant"])
        assert conso.prestation.montant == Decimal("10")

    def test_saisie_deux_fois_ne_duplique_pas(self, directeur_client, grille):
        for _ in range(2):
            directeur_client.post(reverse("ajax_consommations_traitement_lot"), donnees_lot(grille), **AJAX)
        assert Consommation.objects.count() == 1 and Prestation.objects.count() == 1

    def test_effacement_par_lot_supprime_sauf_les_consos_pointees(self, directeur_client, grille):
        from core.models import Ouverture
        jour2 = JOUR + datetime.timedelta(days=1)
        Ouverture.objects.create(activite=grille["activite"], unite=grille["unite"], groupe=grille["groupe"], date=jour2)
        directeur_client.post(reverse("ajax_consommations_traitement_lot"), donnees_lot(grille), **AJAX)
        assert Consommation.objects.count() == 2
        Consommation.objects.filter(date=jour2).update(etat="present")
        directeur_client.post(reverse("ajax_consommations_traitement_lot"), donnees_lot(grille, action_type="EFFACER"), **AJAX)
        (reste,) = Consommation.objects.all()
        assert reste.date == jour2 and reste.etat == "present"
        assert Prestation.objects.count() == 1 and Prestation.objects.get().date == jour2

    @pytest.mark.parametrize("retire, message", [("date_fin", "date de fin"), ("individus_coches", None), ("unite_1", "unités")])
    def test_parametres_incomplets_refuses(self, directeur_client, grille, retire, message):
        data = donnees_lot(grille)
        data.pop(retire if retire != "unite_1" else "unite_%d" % grille["unite"].pk)
        if retire == "individus_coches":
            data["individus_coches"] = "[]"
        r = directeur_client.post(reverse("ajax_consommations_traitement_lot"), data, **AJAX)
        assert r.status_code == 401
        assert not Consommation.objects.exists()
        if message:
            assert message in r.json()["erreur"]

    def test_date_de_fin_avant_le_debut_refusee(self, directeur_client, grille):
        r = directeur_client.post(reverse("ajax_consommations_traitement_lot"), donnees_lot(grille, date_fin=fr(JOUR - datetime.timedelta(days=1))), **AJAX)
        assert r.status_code == 401 and not Consommation.objects.exists()

    def test_horaires_et_quantite_de_lunite(self, directeur_client, grille):
        data = donnees_lot(grille, **{"unite_%d_debut" % grille["unite"].pk: "08:00", "unite_%d_fin" % grille["unite"].pk: "17:30"})
        directeur_client.post(reverse("ajax_consommations_traitement_lot"), data, **AJAX)
        conso = Consommation.objects.get()
        assert (conso.heure_debut, conso.heure_fin) == (datetime.time(8), datetime.time(17, 30))

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: consommations/views/consommations_traitement_lot.py Appliquer : idactivite et les rattachements postes ne sont pas "
        "controles par structure, un directeur cree des consommations sur l'activite d'une autre structure"))
    def test_traitement_sur_une_autre_structure_refuse(self, directeur_client, autre_grille):
        Consommation.objects.all().delete()
        Prestation.objects.all().delete()
        directeur_client.post(reverse("ajax_consommations_traitement_lot"), donnees_lot(autre_grille), **AJAX)
        assert not Consommation.objects.exists()


@pytest.mark.django_db
class TestForfaitsCredit:
    @pytest.fixture
    def forfait(self, grille):
        """Tarif forfait crédit de 25 EUR valable 7 jours, utilisable pour 2 journées."""
        nom = NomTarif.objects.create(activite=grille["activite"], nom="Carte 2 jours")
        tarif = Tarif.objects.create(activite=grille["activite"], type="CREDIT", nom_tarif=nom, date_debut=datetime.date(2020, 1, 1), methode="montant_unique",
                                     forfait_duree="j7-m0-a0", description="Carte 2 jours", forfait_saisie_manuelle=True)
        tarif.categories_tarifs.add(grille["categorie"])
        ligne = TarifLigne.objects.create(activite=grille["activite"], tarif=tarif, num_ligne=1, montant_unique=Decimal("25"))
        combi = CombiTarif.objects.create(tarif=tarif, type="JOURN", quantite_max=2)
        combi.unites.add(grille["unite"])
        return tarif, ligne

    def test_forfaits_disponibles_proposent_le_tarif_credit(self, directeur_client, grille, forfait):
        r = directeur_client.post(reverse("ajax_get_forfaits_disponibles"), {
            "idfamille": grille["famille"].pk, "activite": grille["activite"].pk, "selection": "",
            "liste_idinscription": json.dumps([grille["inscription"].pk]), "date_debut": fr(JOUR)}, **AJAX)
        assert r.status_code == 200
        dict_forfaits = json.loads(r.json()["dict_forfaits"])
        (key, detail), = dict_forfaits.items()
        assert key == "%d_%d" % (grille["enfant"].pk, forfait[0].pk)
        assert (detail["montant"], detail["label"], detail["date_fin"], detail["tarif"]) == (25.0, "Carte 2 jours", fr(JOUR + datetime.timedelta(days=6)), forfait[0].pk)
        assert "Carte 2 jours" in r.json()["html_ctrl"] and "25.00" in r.json()["html_ctrl"]

    def test_creation_dun_forfait_renvoie_la_prestation_a_ajouter_a_la_grille(self, directeur_client, grille, forfait):
        detail = {"tarif": forfait[0].pk, "activite": grille["activite"].pk, "famille": grille["famille"].pk, "individu": grille["enfant"].pk,
                  "categorie_tarif": grille["categorie"].pk, "temps_facture": None, "quantite": 1, "tarif_ligne": forfait[1].pk}
        r = directeur_client.post(reverse("ajax_creation_forfait"), {
            "idfamille": grille["famille"].pk, "date_debut": fr(JOUR), "date_fin": fr(JOUR + datetime.timedelta(days=6)), "forfait": "x", "date": fr(JOUR),
            "label": "Carte 2 jours", "montant": "25", "dict_forfait": json.dumps(detail)}, **AJAX)
        assert r.status_code == 200, r.content
        presta = json.loads(r.json()["dict_prestation"])
        assert (presta["montant"], presta["label"], presta["forfait_date_debut"], presta["forfait_date_fin"]) == (25.0, "Carte 2 jours", str(JOUR), str(JOUR + datetime.timedelta(days=6)))

    def test_creation_sans_label_refusee(self, directeur_client, grille):
        r = directeur_client.post(reverse("ajax_creation_forfait"), {"idfamille": grille["famille"].pk, "date_debut": fr(JOUR), "date_fin": fr(JOUR), "forfait": "x", "date": fr(JOUR), "label": "", "montant": "1"}, **AJAX)
        assert r.status_code == 401 and "label" in r.json()["erreur"]

    def _forfait(self, grille, forfait, enregistre):
        """Prestation 'forfait' de 25 EUR ; `enregistre=False` = forfait tout juste créé dans la grille (clé uuid)."""
        import uuid
        fin = JOUR + datetime.timedelta(days=6)
        if enregistre:
            presta = Prestation.objects.create(date=JOUR, categorie="consommation", label="Carte 2 jours", montant_initial=25, montant=25, activite=grille["activite"],
                                               tarif=forfait[0], famille=grille["famille"], individu=grille["enfant"], categorie_tarif=grille["categorie"],
                                               tarif_ligne=forfait[1], forfait_date_debut=JOUR, forfait_date_fin=fin)
            cle = str(presta.pk)
        else:
            cle = str(uuid.uuid4())
        return cle, {cle: {
            "date": str(JOUR), "categorie": "consommation", "label": "Carte 2 jours", "montant_initial": 25.0, "montant": 25.0,
            "activite": grille["activite"].pk, "tarif": forfait[0].pk, "facture": None, "famille": grille["famille"].pk, "individu": grille["enfant"].pk,
            "categorie_tarif": grille["categorie"].pk, "temps_facture": None, "quantite": 1, "tarif_ligne": forfait[1].pk, "tva": None, "code_compta": None,
            "forfait_date_debut": str(JOUR), "forfait_date_fin": str(fin), "forfait": None, "aides": [], "dirty": False}}

    def test_une_conso_sous_forfait_utilise_le_forfait_sans_creer_de_prestation(self, directeur_client, grille, forfait):
        cle, prestations = self._forfait(grille, forfait, enregistre=True)
        retour = facturer(directeur_client, payload(grille, [conso_dict(grille)], prestations))
        assert retour["nouvelles_prestations"] == {}
        assert retour["modifications_idprestation"] == {conso_dict(grille)["key_case"]: cle}

    @pytest.mark.xfail(strict=True, raises=ValueError, reason=(
        "BUG: consommations/views/grille.py Facturation.__init__ : int(idprestation) sur toutes les cles de donnees['prestations'] "
        "alors que les prestations non encore enregistrees ont une cle uuid : le calcul AJAX plante des qu'un forfait / une "
        "prestation fraichement creee est dans la grille"))
    def test_une_conso_sous_un_forfait_tout_juste_cree(self, directeur_client, grille, forfait):
        cle, prestations = self._forfait(grille, forfait, enregistre=False)
        retour = facturer(directeur_client, payload(grille, [conso_dict(grille)], prestations))
        assert retour["modifications_idprestation"] == {conso_dict(grille)["key_case"]: cle}

    def test_forfait_epuise_message_et_tarif_normal(self, directeur_client, grille, forfait):
        cle, prestations = self._forfait(grille, forfait, enregistre=True)
        for decalage in (1, 2):  # les 2 crédits du forfait sont déjà consommés
            creer_conso(grille, date=JOUR + datetime.timedelta(days=decalage), prestation=Prestation.objects.get(pk=int(cle)))
        retour = facturer(directeur_client, payload(grille, [conso_dict(grille)], prestations))
        # la 3e journée dépasse quantite_max : pas de crédit, la prestation normale (10 EUR) est calculée
        assert [p["montant"] for p in retour["nouvelles_prestations"].values()] == [10.0]
        assert any("plus de crédit" in m[1] for m in retour["messages"])


@pytest.mark.django_db
class TestListeConsommationsCrud:
    def test_modifier_une_consommation(self, directeur_client, grille):
        conso = creer_conso(grille)
        url = reverse("liste_consommations_modifier", args=[conso.pk])
        r = directeur_client.get(url)
        assert r.status_code == 200
        form = r.context["form"]
        from tests.bureau.conftest import build_form_data
        data = build_form_data(form, etat="absentj", heure_debut="09:00", heure_fin="11:00")
        r = directeur_client.post(url, data)
        assert r.status_code == 302, r.context["form"].errors.as_json() if r.context else r.status_code
        conso.refresh_from_db()
        assert (conso.etat, conso.heure_debut, conso.heure_fin) == ("absentj", datetime.time(9), datetime.time(11))

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: core/views/crud.py Supprimer / Supprimer_plusieurs : Check_protections n'est evalue que pour l'affichage de la page de "
        "confirmation ; le POST supprime quand meme (consommation pointee ou liee a une prestation)"))
    @pytest.mark.parametrize("etat", ["present", "absenti", "absentj"])
    def test_une_conso_pointee_ne_se_supprime_pas(self, directeur_client, grille, etat):
        conso = creer_conso(grille, etat=etat)
        directeur_client.post(reverse("liste_consommations_supprimer", args=[conso.pk]))
        assert Consommation.objects.filter(pk=conso.pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: core/views/crud.py Supprimer / Supprimer_plusieurs : Check_protections n'est evalue que pour l'affichage de la page de "
        "confirmation ; le POST supprime quand meme (consommation pointee ou liee a une prestation)"))
    def test_une_conso_avec_prestation_ne_se_supprime_pas(self, directeur_client, grille):
        presta = Prestation.objects.create(date=JOUR, label="x", montant=1, famille=grille["famille"], individu=grille["enfant"], activite=grille["activite"])
        conso = creer_conso(grille, prestation=presta)
        directeur_client.post(reverse("liste_consommations_supprimer", args=[conso.pk]))
        assert Consommation.objects.filter(pk=conso.pk).exists()

    def test_suppression_dune_reservation_libre(self, directeur_client, grille):
        conso = creer_conso(grille)
        r = directeur_client.post(reverse("liste_consommations_supprimer", args=[conso.pk]))
        assert r.status_code == 302 and not Consommation.objects.filter(pk=conso.pk).exists()

    @pytest.mark.xfail(strict=True, raises=AssertionError, reason=(
        "BUG: core/views/crud.py Supprimer / Supprimer_plusieurs : Check_protections n'est evalue que pour l'affichage de la page de "
        "confirmation ; le POST supprime quand meme (consommation pointee ou liee a une prestation)"))
    def test_suppression_groupee_bloquee_si_une_conso_est_pointee(self, directeur_client, grille):
        libre = creer_conso(grille)
        pointee = creer_conso(grille, etat="present", date=JOUR + datetime.timedelta(days=1))
        directeur_client.post(reverse("consommations_supprimer_plusieurs", args=["%s;%s" % (libre.pk, pointee.pk)]))
        assert Consommation.objects.count() == 2

    def test_dissocier_la_prestation(self, directeur_client, grille):
        presta = Prestation.objects.create(date=JOUR, label="x", montant=1, famille=grille["famille"], individu=grille["enfant"], activite=grille["activite"])
        conso = creer_conso(grille, prestation=presta)
        r = directeur_client.post(reverse("ajax_consommations_dissocier_prestation"), {"liste_lignes": json.dumps([conso.pk])}, **AJAX)
        assert r.json() == {"resultat": "ok"}
        conso.refresh_from_db()
        assert conso.prestation is None and Prestation.objects.filter(pk=presta.pk).exists()


@pytest.mark.django_db
class TestDetailConsommations:
    def test_detail_dune_case_de_remplissage(self, directeur_client, grille):
        from core.models import UniteRemplissage
        ur = UniteRemplissage.objects.create(activite=grille["activite"], ordre=1, nom="Places", abrege="P")
        ur.unites.add(grille["unite"])
        creer_conso(grille)
        r = directeur_client.get(reverse("detail_consommations", args=["%s_%d_%d" % (JOUR, ur.pk, grille["groupe"].pk)]))
        assert r.status_code == 200
        (ligne,) = json.loads(r.context["resultats"]["liste_lignes"])
        assert ligne["label"] == grille["enfant"].Get_nom() and ligne["unites"] == "Journée (Réservation)"
