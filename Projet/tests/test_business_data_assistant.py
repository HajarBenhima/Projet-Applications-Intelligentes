"""Tests du Data Assistant (ADR 024) : questions de test, contrôle des réponses du LLM, route.

Jeu de données : celui de `tests/test_business_stats.py` (résultats calculés à la main).
« Maintenant » est fixé au mardi 22/12/2026 à 12:00 UTC ; fuseau Africa/Casablanca, soit UTC+0
depuis le 20/09/2026. Base PostgreSQL temporaire : ignorés si PostgreSQL n'est pas joignable.
"""

from __future__ import annotations

from datetime import datetime, timezone

import pytest
from fastapi.testclient import TestClient
from pg_fixtures import alembic_config, db, db_url, engine  # noqa: F401  (fixtures pytest)
from test_business_stats import PASSWORD, config, data, hse  # noqa: F401  (même jeu de données)

from src.api import main
from src.assistant.llm import FakeLLM, LLMUnavailable
from src.business import data_assistant as da
from src.business.db import get_db

NOW = datetime(2026, 12, 22, 12, 0, tzinfo=timezone.utc)
ZONES = [("chantier", "Chantier - gros oeuvre"), ("entrepot", "Entrepôt logistique")]


class ScriptedLLM:
    """LLM de test : renvoie les réponses prévues dans l'ordre (une exception est levée)."""

    def __init__(self, *replies):
        self.replies = list(replies)
        self.prompts: list[str] = []

    def generate(self, prompt: str) -> str:
        self.prompts.append(prompt)
        reply = self.replies.pop(0)
        if isinstance(reply, Exception):
            raise reply
        return reply


def ask(db, question, llm=None):
    """Sans LLM précisé : mode `fake` (phrase modèle, aucun appel au LLM)."""
    return da.answer(db, question, llm=llm or FakeLLM(), now=NOW)


# --- Jeu de questions de test : compréhension par les règles (sans base) --------------------------

QUESTIONS = [
    # (question, intention, zone, EPI, période, langue)
    ("Combien de personnes ne portent pas de casque ?", "ppe_persons", None, "helmet", "all", "fr"),
    ("combien de personne ne porte pas de casque au chantier", "ppe_persons", "chantier", "helmet", "all", "fr"),
    ("Le gilet manque combien de fois à l'entrepôt ?", "ppe_persons", "entrepot", "vest", "all", "fr"),
    ("Quel est le taux de conformité ?", "compliance_rate", None, None, "all", "fr"),
    ("Taux de conformité du gilet cette semaine", "ppe_persons", None, "vest", "this_week", "fr"),
    ("Combien de personnes non conformes hier ?", "persons", None, None, "yesterday", "fr"),
    ("Quel EPI manque le plus ce mois-ci ?", "missing_ppe", None, None, "this_month", "fr"),
    ("Combien d'alertes sont en attente au chantier ?", "pending", "chantier", None, "all", "fr"),
    ("Combien d'alertes casque la semaine dernière ?", "alerts", None, "helmet", "last_week", "fr"),
    ("Combien de fausses alertes le mois dernier ?", "false_alerts", None, None, "last_month", "fr"),
    ("Quelle zone est la moins conforme ?", "zone_comparison", None, None, "all", "fr"),
    ("Évolution des alertes sur les 7 derniers jours", "trend", None, None, "last_n_days", "fr"),
    ("Donne-moi le bilan d'aujourd'hui", "overview", None, None, "today", "fr"),
    ("Taux de conformité le 21/12", "compliance_rate", None, None, "date", "fr"),
    ("How many workers are non-compliant?", "persons", None, None, "all", "en"),
    ("Which PPE is missing the most?", "missing_ppe", None, None, "all", "en"),
    ("What is the compliance rate this week?", "compliance_rate", None, None, "this_week", "en"),
    ("How many people without a helmet today?", "ppe_persons", None, "helmet", "today", "en"),
    ("How many alerts are pending?", "pending", None, None, "all", "en"),
    ("Show the daily trend of alerts for the last 30 days", "trend", None, None, "last_n_days", "en"),
]


@pytest.mark.parametrize("question,intent,zone,ppe,period,lang", QUESTIONS)
def test_questions_comprises_par_les_regles(question, intent, zone, ppe, period, lang):
    p = da.parse_question(question, ZONES, NOW)
    assert (p.intent, p.zone_ids[:1] or [None], p.ppe[:1] or [None], p.period.key, p.language) == \
        (intent, [zone], [ppe], period, lang)


def test_deux_zones_citees_comparaison():
    p = da.parse_question("Compare le chantier et l'entrepôt", ZONES, NOW)
    assert (p.intent, p.zone_ids) == ("zone_comparison", ["chantier", "entrepot"])


@pytest.mark.parametrize("question", ["Le casque est-il obligatoire au chantier ?",
                                      "Is a helmet mandatory by law?", "L'employeur doit-il fournir les gilets ?"])
def test_questions_sur_les_regles_de_securite(question):
    p = da.parse_question(question, ZONES, NOW)
    assert p.intent is None and p.knowledge


def test_periodes_en_journees_locales():
    p = da.parse_question("bilan de la semaine dernière", ZONES, NOW).period
    assert (p.start.isoformat(), p.end.isoformat()) == ("2026-12-14T00:00:00+00:00", "2026-12-21T00:00:00+00:00")
    p = da.parse_question("bilan des 3 derniers jours", ZONES, NOW).period
    assert (p.start.isoformat(), p.end.isoformat()) == ("2026-12-20T00:00:00+00:00", "2026-12-23T00:00:00+00:00")
    assert da.parse_question("taux le 31/02", ZONES, NOW).invalid_date


# --- Réponses, avec les chiffres calculés à la main ----------------------------------------------


def test_personnes_sans_casque(db, data):
    r = ask(db, "Combien de personnes ne portent pas de casque ?")
    assert r["understood"] and r["understood_by"] == "rules" and r["phrased_by"] == "template"
    assert r["data"] == {"ppe": [{"ppe": "helmet", "persons_with_alert": 1, "persons_analysed": 9,
                                  "non_compliance_rate": 0.1111, "pending": 1}]}
    assert "1 sur 9 personnes analysées" in r["answer"] and "(11 %)" in r["answer"]
    assert "en attente de validation : 1" in r["answer"]


def test_casque_non_exige_a_l_entrepot(db, data):
    r = ask(db, "Combien de personnes sans casque à l'entrepôt ?")
    assert r["filters"]["zone_id"] == "entrepot"
    assert "Aucune personne analysée dans une zone où le casque est obligatoire" in r["answer"]


def test_taux_de_conformite_en_anglais(db, data):
    r = ask(db, "What is the compliance rate?")
    assert r["answer"].startswith("Compliance rate (all data): 64%, i.e. 9 compliant out of 14 classified people.")
    assert r["intent_label"] == "compliance rate"


def test_bilan_d_hier(db, data):
    # Hier = 21/12 (UTC+0) : S2 et S3 ; alertes A4 à A8
    r = ask(db, "Donne-moi le bilan d'hier")
    assert r["data"]["people"]["persons"] == 10 and r["data"]["people"]["compliance_rate"] == 0.6667
    assert r["data"]["alerts"]["validated"] == 2 and r["data"]["alerts"]["persons_validated"] == 2
    assert "1 incertaine." in r["answer"] and "1 fausse alerte." in r["answer"]


def test_epi_le_plus_manquant_cette_semaine(db, data):
    r = ask(db, "Quel EPI manque le plus cette semaine ?")
    assert r["data"]["missing_ppe"] == [{"ppe": "vest", "validated": 2, "pending": 1},
                                        {"ppe": "helmet", "validated": 0, "pending": 1}]
    assert r["answer"].startswith("EPI le plus manquant (cette semaine) : gilet, avec 2 non-conformités validées.")


def test_fausses_alertes_et_taux(db, data):
    r = ask(db, "Combien de fausses alertes ?")
    assert (r["data"]["rejected"], r["data"]["checked"], r["data"]["false_alert_rate"]) == (2, 6, 0.3333)
    assert "EPI porté mais non détecté : 1 (Chantier - gros oeuvre)" in r["answer"]


def test_zone_la_moins_conforme(db, data):
    r = ask(db, "Quelle zone est la moins conforme ?")
    assert [z["zone_id"] for z in r["data"]["zones"]] == ["chantier", "entrepot"]
    assert r["answer"].endswith("Zone la moins conforme : Chantier - gros oeuvre.")


def test_evolution_par_jour(db, data):
    r = ask(db, "Évolution des alertes par jour")
    assert [(d["day"], d["total"]) for d in r["data"]["days"]] == [("2026-12-20", 3), ("2026-12-21", 5)]
    assert "Jour le plus chargé : 21/12 (5 alertes)." in r["answer"]


def test_sans_donnees_le_dit_sans_appeler_le_llm(db, data):
    llm = ScriptedLLM()
    r = ask(db, "Donne-moi le bilan d'aujourd'hui", llm)
    assert r["answer"] == "Aucune session d'analyse terminée (aujourd'hui) : je ne peux pas répondre sans données."
    assert r["understood"] and llm.prompts == []


def test_question_sur_les_regles_renvoyee_vers_le_rag(db, data):
    llm = ScriptedLLM()
    r = ask(db, "Le casque est-il obligatoire au chantier ?", llm)
    assert r["out_of_scope"] and "Documents de sécurité" in r["answer"] and llm.prompts == []


def test_date_invalide(db, data):
    assert ask(db, "taux de conformité le 31/02")["answer"].startswith("La date indiquée n'existe pas")


# --- Rédaction par le LLM et contrôle des nombres ------------------------------------------------


def test_phrase_du_llm_acceptee(db, data):
    phrase = "Sur l'ensemble des analyses, 1 personne a été confirmée sans casque sur 9 (11 %), et 1 alerte attend."
    llm = ScriptedLLM(phrase)
    r = ask(db, "Combien de personnes ne portent pas de casque ?", llm)
    assert (r["answer"], r["phrased_by"], r["fallback_reason"]) == (phrase, "llm", None)
    assert "UNIQUEMENT les faits" in llm.prompts[0] and "1 sur 9 personnes" in llm.prompts[0]


def test_phrase_du_llm_avec_un_nombre_invente_refusee(db, data):
    r = ask(db, "Combien de personnes ne portent pas de casque ?", ScriptedLLM("3 personnes sans casque sur 9 (33 %)."))
    assert r["phrased_by"] == "template" and r["answer"].startswith("(toutes les données) Personnes sans casque")
    assert r["fallback_reason"] == "nombre absent des données dans la réponse du LLM : 3, 33"


def test_llm_indisponible(db, data):
    r = ask(db, "Quel est le taux de conformité ?", ScriptedLLM(LLMUnavailable("Ollama arrêté")))
    assert r["phrased_by"] == "template" and r["answer"].startswith("Taux de conformité (toutes les données) : 64 %")
    assert r["fallback_reason"] == "LLM indisponible : Ollama arrêté"


def test_mode_fake_phrase_modele_sans_llm(db, data):
    r = da.answer(db, "Quel est le taux de conformité ?", llm=FakeLLM(), now=NOW)
    assert r["phrased_by"] == "template" and r["fallback_reason"] is None


# --- Compréhension par le LLM en secours (liste fermée) ------------------------------------------


def test_question_libre_comprise_par_le_llm(db, data):
    understanding = 'Voici : {"intent": "ppe_persons", "zone_id": null, "ppe": "helmet", "period": "all"}'
    llm = ScriptedLLM(understanding, LLMUnavailable("délai dépassé"))
    r = ask(db, "Les gars sans protection sur la tête au chantier ?", llm)
    assert r["understood_by"] == "llm" and r["intent"] == "ppe_persons"
    assert r["filters"]["zone_id"] == "chantier" and r["filters"]["ppe"] == "helmet"   # zone des règles conservée
    assert r["data"]["ppe"][0]["persons_with_alert"] == 1
    assert "ppe_persons" in llm.prompts[0] and "chantier (Chantier - gros oeuvre)" in llm.prompts[0]


@pytest.mark.parametrize("reply", [
    '{"intent": "none"}',
    '{"intent": "delete_alerts", "zone_id": null, "ppe": null, "period": "all"}',      # hors liste fermée
    '{"intent": "alerts", "zone_id": "parking", "ppe": null, "period": "all"}',        # zone inconnue
    '{"intent": "alerts", "zone_id": null, "ppe": "gloves", "period": "all"}',         # EPI inconnu
    "Je ne sais pas.",
])
def test_choix_du_llm_hors_liste_refuse(db, data, reply):
    r = ask(db, "Quel temps fait-il demain ?", ScriptedLLM(reply))
    assert not r["understood"] and r["answer"].startswith("Je n'ai pas compris la question")
    assert r["data"] is None


def test_llm_indisponible_pour_comprendre(db, data):
    r = ask(db, "Quel temps fait-il demain ?", ScriptedLLM(LLMUnavailable("Ollama arrêté")))
    assert not r["understood"] and r["fallback_reason"] == "LLM indisponible : Ollama arrêté"


# --- Route POST /api/assistant/data --------------------------------------------------------------


@pytest.fixture
def client(db, monkeypatch):
    monkeypatch.delenv("SAFETY_LLM", raising=False)          # LLM factice : phrase modèle
    main.app.dependency_overrides[get_db] = lambda: db
    try:
        yield TestClient(main.app)
    finally:
        main.app.dependency_overrides.clear()


def test_route_data_assistant(client, data):
    question = {"question": "Quel EPI manque le plus ?"}
    assert client.post("/api/assistant/data", json=question).status_code == 401
    assert client.post("/api/auth/login", json={"username": "admin1", "password": PASSWORD}).status_code == 200
    assert client.post("/api/assistant/data", json=question).status_code == 403         # réservé au HSE
    assert client.post("/api/auth/login", json={"username": "hse1", "password": PASSWORD}).status_code == 200
    body = client.post("/api/assistant/data", json=question).json()
    assert body["intent"] == "missing_ppe" and body["understood_by"] == "rules" and body["phrased_by"] == "template"
    assert body["data"]["missing_ppe"][0] == {"ppe": "vest", "validated": 3, "pending": 1}
    assert client.post("/api/assistant/data", json={"question": "   "}).status_code == 422
    assert client.post("/api/assistant/data", json={"question": "x" * 501}).status_code == 422
