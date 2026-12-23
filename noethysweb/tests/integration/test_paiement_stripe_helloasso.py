"""Paiement en ligne Stripe / HelloAsso (portail familles).

- paiement_tpe acceptait la prestation d'une autre famille (et révélait son reste à payer) ;
- montant en float : 19,99 € partait à 1998 centimes ;
- le règlement était rattaché au payeur n°3 (une autre famille) et tout le montant était
  ventilé sur une seule prestation, même au-delà de son solde ;
- un paiement HelloAsso non autorisé plantait (variable non définie).
Stripe et HelloAsso sont simulés : aucun appel réseau.
"""

import datetime
import decimal
import types

import pytest
import stripe
from django.urls import reverse

from core.models import (
    ComptaAnalytique, ComptaCategorie, CompteBancaire, HelloAssoConfig, ModeleImpression, ModeReglement, Payeur, Prestation,
    Reglement, StripeCompte, TokenHA, Ventilation,
)
from portail.views import attente_paiement
from tests.unit.factories import ActiviteFactory, FamilleFactory, create_famille_user

D = decimal.Decimal


@pytest.fixture
def donnees_compta(db):
    """ Lignes que le code de validation référence par id (mode 6, modèle 2, analytique 1, catégorie 1) """
    ModeReglement.objects.create(pk=6, label="Paiement en ligne")
    ModeleImpression.objects.create(pk=2, categorie="reglement", nom="Reçu")
    ComptaAnalytique.objects.create(pk=1, nom="Général")
    ComptaCategorie.objects.create(pk=1, type="credit", nom="Paiements")
    CompteBancaire.objects.create(nom="Banque")


@pytest.fixture
def famille_stripe(db):
    user, famille = create_famille_user()
    activite = ActiviteFactory(pay_org_tpe="stripe")
    compte = StripeCompte.objects.create(nom="Compte", secret_key="sk_test", publishable_key="pk_test", actif=True)
    compte.activites.add(activite)
    return user, famille, activite, compte


def prestation(famille, activite, montant, jour=1):
    return Prestation.objects.create(date=datetime.date(2026, 9, jour), categorie="consommation", label="Camp",
                                     montant=D(montant), montant_initial=D(montant), famille=famille, activite=activite)


def payer(client, user, idprestation, montant):
    client.force_login(user)
    return client.post(reverse("portail_ajax_paiement_tpe"), {"id_prestation": idprestation, "montant": montant},
                       HTTP_X_REQUESTED_WITH="XMLHttpRequest")


@pytest.fixture
def sessions_stripe(monkeypatch):
    creees = []
    def create(**kwargs):
        creees.append(kwargs)
        return types.SimpleNamespace(url="https://checkout.stripe.test/s")
    monkeypatch.setattr(stripe.checkout.Session, "create", create)
    return creees


# --- Initialisation du paiement (paiement_tpe) ----------------------------------------------

@pytest.mark.django_db
def test_prestation_d_une_autre_famille_refusee_sans_fuite(client, famille_stripe, sessions_stripe):
    user, _, activite, _ = famille_stripe
    etrangere = prestation(FamilleFactory(), activite, "123.45")
    response = payer(client, user, etrangere.pk, "200")
    assert response.status_code == 400
    assert "123" not in response.content.decode()
    assert sessions_stripe == []


@pytest.mark.django_db
def test_montant_au_centime_pres(client, famille_stripe, sessions_stripe):
    user, famille, activite, _ = famille_stripe
    presta = prestation(famille, activite, "50")
    assert payer(client, user, presta.pk, "19,99").status_code == 200
    assert sessions_stripe[0]["line_items"][0]["price_data"]["unit_amount"] == 1999


@pytest.mark.django_db
@pytest.mark.parametrize("montant", ["NaN", "Infinity", "abc", "0.10", "50.01"])
def test_montants_invalides_refuses(client, famille_stripe, sessions_stripe, montant):
    user, famille, activite, _ = famille_stripe
    presta = prestation(famille, activite, "50")
    assert payer(client, user, presta.pk, montant).status_code == 400
    assert sessions_stripe == []


# --- Retour de paiement Stripe (attente_paiement) -------------------------------------------

def retour_stripe(client, monkeypatch, compte, presta, montant_centimes, session_id="cs_test_1"):
    session = types.SimpleNamespace(id=session_id, payment_status="paid", amount_total=montant_centimes,
                                    metadata={"id_prestation": str(presta.pk)})
    monkeypatch.setattr(stripe.checkout.Session, "retrieve", lambda sid: session)
    return client.get(reverse("portail_attente_paiement"), {"session_id": session_id, "compte_id": compte.pk})


@pytest.mark.django_db
def test_retour_stripe_payeur_de_la_famille_et_ventilation_repartie(client, monkeypatch, famille_stripe, donnees_compta):
    _, famille, activite, compte = famille_stripe
    autre_payeur = Payeur.objects.create(famille=FamilleFactory(), nom="Autre famille")
    premiere = prestation(famille, activite, "30", jour=1)
    seconde = prestation(famille, activite, "50", jour=2)

    retour_stripe(client, monkeypatch, compte, premiere, 6000)

    reglement = Reglement.objects.get(famille=famille)
    assert reglement.montant == D("60")
    assert reglement.payeur.famille == famille and reglement.payeur != autre_payeur
    assert dict(Ventilation.objects.filter(reglement=reglement).values_list("prestation_id", "montant")) == {
        premiere.pk: D("30"), seconde.pk: D("30")}


@pytest.mark.django_db
def test_retour_stripe_ne_ventile_pas_au_dela_du_du(client, monkeypatch, famille_stripe, donnees_compta):
    _, famille, activite, compte = famille_stripe
    presta = prestation(famille, activite, "30")
    retour_stripe(client, monkeypatch, compte, presta, 5000)
    reglement = Reglement.objects.get(famille=famille)
    assert reglement.montant == D("50")
    assert sum(Ventilation.objects.filter(reglement=reglement).values_list("montant", flat=True)) == D("30")


@pytest.mark.django_db
def test_retour_stripe_enregistre_une_seule_fois(client, monkeypatch, famille_stripe, donnees_compta):
    _, famille, activite, compte = famille_stripe
    presta = prestation(famille, activite, "30")
    for _ in range(2):
        retour_stripe(client, monkeypatch, compte, presta, 3000)
    assert Reglement.objects.filter(famille=famille).count() == 1


# --- Retour de paiement HelloAsso -----------------------------------------------------------

@pytest.fixture
def checkout_helloasso(db):
    _, famille = create_famille_user(username="famille_ha")
    activite = ActiviteFactory(pay_org_tpe="helloasso")
    config = HelloAssoConfig.objects.create(client_id="id", client_secret="secret", org_slug="asso", actif=True)
    config.activites.add(activite)
    presta = prestation(famille, activite, "40")
    TokenHA.objects.create(prestation=presta, checkout_intent_id="42", organisation_slug="asso", access_token="t",
                           expires_at=datetime.datetime.now() + datetime.timedelta(minutes=10))
    return famille


def retour_helloasso(client, monkeypatch, reponse_api):
    reponse = types.SimpleNamespace(raise_for_status=lambda: None, json=lambda: reponse_api)
    monkeypatch.setattr(attente_paiement.requests, "get", lambda *args, **kwargs: reponse)
    return client.get(reverse("portail_attente_paiement"), {"checkoutIntentId": "42"})


@pytest.mark.django_db
@pytest.mark.parametrize("reponse_api", [
    {"order": {"id": 7, "amount": {"total": 4000}, "payments": [{"state": "Refused"}]}},
    {"order": {"id": 7, "amount": {"total": 4000}, "payments": []}},
    {},
])
def test_helloasso_non_autorise_sans_reglement(client, monkeypatch, checkout_helloasso, donnees_compta, reponse_api):
    assert retour_helloasso(client, monkeypatch, reponse_api).status_code == 302
    assert not Reglement.objects.exists()


@pytest.mark.django_db
def test_helloasso_autorise_cree_le_reglement(client, monkeypatch, checkout_helloasso, donnees_compta):
    reponse_api = {"order": {"id": 7, "amount": {"total": 4000}, "payments": [{"state": "Authorized"}]}}
    retour_helloasso(client, monkeypatch, reponse_api)
    reglement = Reglement.objects.get()
    assert (reglement.famille, reglement.montant, reglement.observations) == (checkout_helloasso, D("40"), "HELLOASSO_7")


# --- PayFiP / PayZen : retours publics désactivés quand le système n'est pas choisi ---------

@pytest.mark.django_db
@pytest.mark.parametrize("route,donnees", [
    ("retour_payfip", {"resultrans": "P", "refdet": "000123"}),
    ("ipn_payzen", {"vads_trans_status": "AUTHORISED", "signature": "x", "vads_ctx_mode": "TEST", "vads_auth_result": "00"}),
])
def test_retours_payfip_payzen_inactifs_sans_systeme_configure(client, route, donnees):
    from core.models import Paiement
    famille = FamilleFactory()
    Paiement.objects.create(famille=famille, systeme_paiement="payfip", idtransaction="000123", montant=D("50"))
    assert client.post(reverse(route), donnees).status_code == 404
    assert Paiement.objects.get().resultat is None
    assert not Reglement.objects.exists()
