"""Data Assistant : questions en langage naturel sur les résultats enregistrés (CDC §4, ADR 024).

Fonctionnement en trois étapes :

1. **Comprendre** la question : des règles (mots-clés français et anglais) repèrent l'intention et
   les filtres (zone, EPI, période). Si les règles ne reconnaissent aucune intention, le LLM choisit
   une intention **dans la liste fermée** ci-dessous ; sa réponse est vérifiée avant d'être utilisée.
2. **Interroger** la base avec une **requête prédéfinie en lecture seule** (`src/business/stats.py`) :
   les chiffres sont toujours ceux du dashboard, jamais calculés par le LLM.
3. **Répondre** : le LLM met en phrase les faits obtenus. Si sa phrase contient un nombre absent des
   faits, ou si le LLM ne répond pas, la phrase modèle (calculée par le code) est utilisée.

Sans données correspondantes, l'assistant le dit sans appeler le LLM. Une question sur les règles de
sécurité est renvoyée vers l'assistant documentaire (RAG, C5). Le LLM ne reçoit aucune image et ne
décide jamais de la conformité (C7).
"""

from __future__ import annotations

import json
import re
import unicodedata
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable

from sqlalchemy import select
from sqlalchemy.orm import Session

from src.assistant.llm import LLM, FakeLLM, LLMUnavailable, get_llm
from src.business import stats
from src.business.models import PPE, Zone

# --- Catalogue des intentions (liste fermée) ------------------------------------------------------

INTENTS: dict[str, dict[str, str]] = {
    "overview": {"fr": "bilan général", "en": "overall summary",
                 "llm": "bilan général : personnes, taux de conformité, alertes"},
    "persons": {"fr": "personnes détectées et conformité", "en": "people detected and compliance",
                "llm": "nombre de personnes détectées, conformes, non conformes, incertaines"},
    "compliance_rate": {"fr": "taux de conformité", "en": "compliance rate",
                        "llm": "taux de conformité global"},
    "ppe_persons": {"fr": "personnes sans un EPI", "en": "people without a PPE",
                    "llm": "personnes sans un EPI donné (casque ou gilet) et taux de non-conformité de cet EPI"},
    "missing_ppe": {"fr": "EPI les plus manquants", "en": "most missing PPE",
                    "llm": "quel EPI manque le plus"},
    "alerts": {"fr": "alertes par statut", "en": "alerts by status",
               "llm": "nombre d'alertes : validées, en attente, rejetées"},
    "pending": {"fr": "alertes en attente de validation", "en": "alerts awaiting validation",
                "llm": "alertes en attente de validation par le responsable HSE"},
    "false_alerts": {"fr": "fausses alertes", "en": "false alerts",
                     "llm": "fausses alertes (rejetées) et leurs motifs"},
    "zone_comparison": {"fr": "comparaison des zones", "en": "zone comparison",
                        "llm": "comparaison des zones, zone la plus ou la moins conforme"},
    "trend": {"fr": "évolution par jour", "en": "daily trend",
              "llm": "évolution des alertes jour par jour"},
}

# Ordre important : la première règle qui correspond l'emporte.
INTENT_RULES: list[tuple[str, str]] = [
    ("trend", r"\b(evolution|tendance|par jour|chaque jour|jour par jour|au fil|historique|trend|per day|each day|"
              r"daily|over time|day by day)\b"),
    ("zone_comparison", r"\b(quelles? zones?|par zone|chaque zone|compar\w*|which zones?|per zone|by zone|each zone|"
                        r"pire|meilleure?|worst|best)\b"),
    ("false_alerts", r"\b(fausses? alertes?|faux positifs?|rejetees?|rejets?|false (alerts?|alarms?|positives?)|"
                     r"rejected)\b"),
    ("pending", r"\b(en attente|a valider|non validees?|pas encore validees?|a traiter|pending|awaiting|"
                r"not (yet )?validated|unvalidated)\b"),
    ("missing_ppe", r"\b(quels? epi|epi (le |les )?plus|plus manquants?|manquent? le plus|le plus (souvent )?(manquant|oublie)|"
                    r"which ppe|most (often )?missing|missing (the )?most|most missed)\b"),
    ("alerts", r"\b(alertes?|alerts?)\b"),
    ("ppe_persons*", r"\b(sans|ne portent? pas|pas de|non portes?|manqu\w*|oubli\w*|without|not wearing|missing|forgot\w*)\b"),
    ("compliance_rate", r"\b(taux|pourcentage|rate|percentage)\b"),
    ("persons", r"\b(personnes?|travailleurs?|ouvriers?|employes?|salaries?|gens|people|persons?|workers?|employees?|"
                r"non[- ]?conformes?|conformes?|non[- ]?compliant|compliant|detecte\w*|detected)\b"),
    ("overview", r"\b(resume|bilan|synthese|situation|vue d'ensemble|statistiques|stats|summary|overview|status|"
                 r"report)\b"),
]
# Questions sur les règles de sécurité : à poser à l'assistant documentaire (RAG).
KNOWLEDGE_RULE = (r"\b(obligatoires?|loi|lois|legislation|reglementation|reglement|normes?|directive|code du travail|"
                  r"faut[- ]il|doit[- ]on|employeur|mandatory|laws?|regulations?|standards?|osha|employer|must)\b")

PPE_RULES = {
    "helmet": r"\b(casques?|helmets?|hard ?hats?)\b",
    "vest": r"\b(gilets?|vests?|hi-?vis|haute visibilite)\b",
}
PPE_NAMES = {"fr": {"helmet": "casque", "vest": "gilet"}, "en": {"helmet": "helmet", "vest": "vest"}}
REJECT_REASONS = {
    "fr": {"ppe_worn_not_detected": "EPI porté mais non détecté", "wrong_association": "EPI attribué à la mauvaise personne",
           "not_a_person": "pas une personne", "other": "autre motif", None: "motif non précisé"},
    "en": {"ppe_worn_not_detected": "PPE worn but not detected", "wrong_association": "PPE assigned to the wrong person",
           "not_a_person": "not a person", "other": "other reason", None: "no reason given"},
}

FR_WORDS = {"combien", "quel", "quelle", "quels", "quelles", "est", "le", "la", "les", "des", "de", "du", "au", "aux",
            "personnes", "taux", "alertes", "aujourd'hui", "hier", "semaine", "mois", "sans", "porte", "attente",
            "fausses", "evolution", "par", "jour", "dans", "conformite", "donne", "moi", "il", "y", "a", "ce", "cette"}
EN_WORDS = {"how", "many", "what", "which", "is", "the", "are", "workers", "people", "rate", "most", "missing", "alerts",
            "today", "yesterday", "week", "month", "last", "per", "without", "wearing", "pending", "false", "show",
            "give", "trend", "compliance", "compliant", "of", "in", "this", "me", "there", "were", "was"}

MESSAGES = {
    "fr": {
        "not_understood": "Je n'ai pas compris la question. Je réponds aux questions sur les résultats d'analyse, par "
                          "exemple : « Quel est le taux de conformité cette semaine ? », « Quel EPI manque le plus ? », "
                          "« Combien de personnes ne portent pas de casque au chantier ? », « Combien d'alertes sont en "
                          "attente ? », « Quelle zone est la moins conforme ? ».",
        "knowledge": "Cette question porte sur les règles de sécurité : posez-la dans l'onglet « Documents de "
                     "sécurité ». Ici, je réponds aux questions sur les résultats d'analyse enregistrés.",
        "invalid_date": "La date indiquée n'existe pas. Exemple de date : 21/12 ou 21/12/2026.",
    },
    "en": {
        "not_understood": "I did not understand the question. I answer questions about the analysis results, for "
                          "example: \"What is the compliance rate this week?\", \"Which PPE is missing the most?\", "
                          "\"How many workers are not wearing a helmet?\", \"How many alerts are pending?\", "
                          "\"Which zone is the least compliant?\".",
        "knowledge": "This question is about safety rules: please ask it in the \"Safety documents\" tab. Here I "
                     "answer questions about the recorded analysis results.",
        "invalid_date": "This date does not exist. Date example: 21/12 or 21/12/2026.",
    },
}

PERIODS = ("all", "today", "yesterday", "this_week", "last_week", "this_month", "last_month", "last_7_days",
           "last_30_days")


# --- Étape 1 : comprendre la question -----------------------------------------------------------


def normalize(text: str) -> str:
    """Minuscules, sans accents, apostrophes droites, espaces simples."""
    text = unicodedata.normalize("NFKD", text.lower().replace("’", "'"))
    text = "".join(c for c in text if not unicodedata.combining(c))
    return " ".join(text.split())


def detect_language(text: str) -> str:
    words = re.findall(r"[a-z']+", normalize(text))
    return "en" if sum(w in EN_WORDS for w in words) > sum(w in FR_WORDS for w in words) else "fr"


@dataclass
class Period:
    key: str
    start: datetime | None = None   # UTC, inclus
    end: datetime | None = None     # UTC, exclu
    day: date | None = None         # pour une date précise
    days: int | None = None         # pour « les N derniers jours »

    def label(self, lang: str) -> str:
        if self.key == "date":
            return (f"le {self.day:%d/%m/%Y}" if lang == "fr" else f"on {self.day:%d/%m/%Y}")
        if self.key == "last_n_days":
            return f"les {self.days} derniers jours" if lang == "fr" else f"the last {self.days} days"
        return {
            "fr": {"all": "toutes les données", "today": "aujourd'hui", "yesterday": "hier",
                   "this_week": "cette semaine", "last_week": "la semaine dernière", "this_month": "ce mois-ci",
                   "last_month": "le mois dernier", "last_7_days": "les 7 derniers jours",
                   "last_30_days": "les 30 derniers jours"},
            "en": {"all": "all data", "today": "today", "yesterday": "yesterday", "this_week": "this week",
                   "last_week": "last week", "this_month": "this month", "last_month": "last month",
                   "last_7_days": "the last 7 days", "last_30_days": "the last 30 days"},
        }[lang][self.key]


def make_period(key: str, now_local: datetime, day: date | None = None, days: int | None = None) -> Period:
    """Bornes d'une période en journées locales (fuseau `SAFETY_TIMEZONE`), converties en UTC."""
    tz = now_local.tzinfo
    today = now_local.date()

    def midnight(d: date) -> datetime:
        return datetime.combine(d, time(), tzinfo=tz).astimezone(timezone.utc)

    tomorrow = today + timedelta(days=1)
    monday = today - timedelta(days=today.weekday())
    first = today.replace(day=1)
    bounds: dict[str, tuple[date | None, date | None]] = {
        "all": (None, None),
        "today": (today, tomorrow),
        "yesterday": (today - timedelta(days=1), today),
        "this_week": (monday, tomorrow),
        "last_week": (monday - timedelta(days=7), monday),
        "this_month": (first, tomorrow),
        "last_month": ((first - timedelta(days=1)).replace(day=1), first),
        "last_7_days": (today - timedelta(days=6), tomorrow),
        "last_30_days": (today - timedelta(days=29), tomorrow),
    }
    if key == "date":
        start_day, end_day = day, day + timedelta(days=1)
    elif key == "last_n_days":
        start_day, end_day = today - timedelta(days=days - 1), tomorrow
    else:
        start_day, end_day = bounds[key]
    return Period(key, midnight(start_day) if start_day else None, midnight(end_day) if end_day else None,
                  day=day, days=days)


def parse_period(text: str, now_local: datetime) -> Period | str:
    """Période trouvée dans la question normalisée (« all » par défaut), ou « invalid_date »."""
    rules = [
        ("today", r"\b(aujourd'hui|aujourdhui|today)\b"),
        ("yesterday", r"\b(hier|yesterday)\b"),
        ("last_week", r"\b(semaine (derniere|passee)|last week)\b"),
        ("this_week", r"\b(cette semaine|this week)\b"),
        ("last_month", r"\b(mois (dernier|passe)|last month)\b"),
        ("this_month", r"\b(ce mois|this month)\b"),
    ]
    for key, pattern in rules:
        if re.search(pattern, text):
            return make_period(key, now_local)
    m = re.search(r"\b(\d{1,3}) (derniers jours|dernieres? jours)\b|\b(?:last|past) (\d{1,3}) days\b", text)
    if m:
        days = int(m.group(1) or m.group(3))
        if 1 <= days <= 366:
            return make_period("last_n_days", now_local, days=days)
    m = re.search(r"\b(\d{1,2})/(\d{1,2})(?:/(\d{2}|\d{4}))?\b", text)
    if m:
        year = int(m.group(3)) if m.group(3) else now_local.year
        year = year + 2000 if year < 100 else year
        try:
            return make_period("date", now_local, day=date(year, int(m.group(2)), int(m.group(1))))
        except ValueError:
            return "invalid_date"
    return make_period("all", now_local)


def find_zones(text: str, zones: list[tuple[str, str]]) -> list[str]:
    """Zones citées : identifiant ou mot significatif (≥ 5 lettres) de leur nom, lus dans la base."""
    found = []
    for zone_id, name in zones:
        words = {normalize(zone_id)} | {w for w in re.findall(r"[a-z]+", normalize(name)) if len(w) >= 5}
        if any(re.search(rf"\b{re.escape(w)}s?\b", text) for w in words):
            found.append(zone_id)
    return found


@dataclass
class Parsed:
    language: str
    intent: str | None
    period: Period | None
    zone_ids: list[str]
    ppe: list[str]
    knowledge: bool = False
    invalid_date: bool = False


def parse_question(question: str, zones: list[tuple[str, str]], now_local: datetime) -> Parsed:
    """Analyse par règles : intention, zones, EPI et période (sans LLM, < 1 ms)."""
    text = normalize(question)
    language = detect_language(question)
    ppe = [p for p, pattern in PPE_RULES.items() if re.search(pattern, text)]
    period = parse_period(text, now_local)
    intent = None
    for name, pattern in INTENT_RULES:
        if name == "ppe_persons*":
            if ppe and re.search(pattern, text):
                intent = "ppe_persons"
                break
            continue
        if re.search(pattern, text):
            intent = name
            break
    if intent in ("compliance_rate", "persons") and ppe:
        intent = "ppe_persons"          # « taux de conformité du casque » : indicateur de l'EPI
    zone_ids = find_zones(text, zones)
    if len(zone_ids) > 1 and intent is not None:
        intent = "zone_comparison"      # « chantier et entrepôt » : comparer les zones citées
    knowledge = intent is None and bool(re.search(KNOWLEDGE_RULE, text))
    if period == "invalid_date":
        return Parsed(language, intent, None, zone_ids, ppe, knowledge, invalid_date=True)
    return Parsed(language, intent, period, zone_ids, ppe, knowledge)


def understanding_prompt(question: str, zones: list[tuple[str, str]]) -> str:
    intents = "\n".join(f"- {name} : {d['llm']}" for name, d in INTENTS.items())
    zone_list = ", ".join(f"{z} ({n})" for z, n in zones) or "aucune"
    return (
        "Tu analyses une question posée à l'assistant de données d'un responsable HSE (sécurité au travail).\n"
        "Choisis UNE requête dans cette liste, ou \"none\" si la question ne porte pas sur les résultats "
        f"d'analyse enregistrés :\n{intents}\n"
        f"Zones possibles : {zone_list}. EPI possibles : helmet (casque), vest (gilet).\n"
        f"Périodes possibles : {', '.join(PERIODS)}.\n"
        "Réponds uniquement par un objet JSON, sans texte autour, par exemple :\n"
        '{"intent": "ppe_persons", "zone_id": null, "ppe": "helmet", "period": "all"}\n'
        f"Question : {question}"
    )


def llm_understanding(text: str, zones: list[tuple[str, str]]) -> dict[str, Any] | None:
    """Réponse JSON du LLM validée contre la liste fermée ; None si invalide ou « none »."""
    m = re.search(r"\{.*?\}", text, re.S)
    if not m:
        return None
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return None
    if not isinstance(data, dict) or data.get("intent") not in INTENTS:
        return None
    zone_id = data.get("zone_id")
    ppe = data.get("ppe")
    period = data.get("period") or "all"
    if zone_id not in {z for z, _ in zones} | {None} or ppe not in set(PPE) | {None} or period not in PERIODS:
        return None
    return {"intent": data["intent"], "zone_id": zone_id, "ppe": ppe, "period": period}


# --- Étapes 2 et 3 : requête prédéfinie et phrase modèle ------------------------------------------


def _pct(rate: float | None, lang: str) -> str:
    if rate is None:
        return "—"
    value = round(rate * 100)
    return f"{value} %" if lang == "fr" else f"{value}%"


def _n(n: int, singular: str, plural: str) -> str:
    return f"{n} {singular if n <= 1 else plural}"


@dataclass
class Context:
    lang: str
    filters: stats.StatsFilters
    scope: str          # « toutes les données, zone Chantier - gros oeuvre »
    zone_name: str | None


def _ppe_list(ctx: Context, ppe: list[str]) -> list[str]:
    return ppe or list(PPE)


def q_overview(db: Session, ctx: Context, ppe: list[str]) -> tuple[dict, str | None]:
    people = stats.people_summary(db, ctx.filters)
    alerts = stats.alert_counts(db, ctx.filters)
    missing = stats.missing_ppe(db, ctx.filters)
    data = {"people": people, "alerts": alerts, "missing_ppe": missing}
    if people["sessions"] == 0 and alerts["total"] == 0:
        return data, None
    top = missing[0] if missing and missing[0]["validated"] else None
    if ctx.lang == "fr":
        text = (f"Bilan ({ctx.scope}) : {_n(people['sessions'], 'session', 'sessions')} d'analyse, "
                f"{_n(people['persons'], 'personne détectée', 'personnes détectées')}, dont {_n(people['compliant'], 'conforme', 'conformes')}, "
                f"{_n(people['non_compliant'], 'non conforme', 'non conformes')} et {_n(people['uncertain'], 'incertaine', 'incertaines')}. "
                f"Taux de conformité : {_pct(people['compliance_rate'], 'fr')}. "
                f"Alertes : {_n(alerts['validated'], 'non-conformité validée', 'non-conformités validées')} "
                f"(concernant {_n(alerts['persons_validated'], 'personne', 'personnes')}), "
                f"{alerts['pending']} en attente de validation, {_n(alerts['rejected'], 'fausse alerte', 'fausses alertes')}.")
        if top:
            text += f" EPI le plus manquant : {PPE_NAMES['fr'][top['ppe']]} ({_n(top['validated'], 'validée', 'validées')})."
    else:
        text = (f"Summary ({ctx.scope}): {_n(people['sessions'], 'analysis session', 'analysis sessions')}, "
                f"{_n(people['persons'], 'person detected', 'people detected')}: {people['compliant']} compliant, "
                f"{people['non_compliant']} non-compliant and {people['uncertain']} uncertain. "
                f"Compliance rate: {_pct(people['compliance_rate'], 'en')}. "
                f"Alerts: {_n(alerts['validated'], 'validated non-compliance', 'validated non-compliances')} "
                f"(involving {_n(alerts['persons_validated'], 'person', 'people')}), "
                f"{alerts['pending']} awaiting validation, {_n(alerts['rejected'], 'false alert', 'false alerts')}.")
        if top:
            text += f" Most missing PPE: {PPE_NAMES['en'][top['ppe']]} ({top['validated']} validated)."
    return data, text


def q_persons(db: Session, ctx: Context, ppe: list[str]) -> tuple[dict, str | None]:
    people = stats.people_summary(db, ctx.filters)
    if people["sessions"] == 0:
        return people, None
    if ctx.lang == "fr":
        text = (f"Sur {ctx.scope} : {_n(people['persons'], 'personne détectée', 'personnes détectées')} "
                f"({_n(people['sessions'], 'session', 'sessions')} d'analyse), {_n(people['compliant'], 'conforme', 'conformes')}, "
                f"{_n(people['non_compliant'], 'non conforme', 'non conformes')} et "
                f"{_n(people['uncertain'], 'incertaine (non comptée', 'incertaines (non comptées')} dans le taux). "
                f"Taux de conformité : {_pct(people['compliance_rate'], 'fr')}.")
    else:
        text = (f"For {ctx.scope}: {_n(people['persons'], 'person detected', 'people detected')} "
                f"({_n(people['sessions'], 'analysis session', 'analysis sessions')}), {people['compliant']} compliant, "
                f"{people['non_compliant']} non-compliant and {people['uncertain']} uncertain (not counted in the rate). "
                f"Compliance rate: {_pct(people['compliance_rate'], 'en')}.")
    return people, text


def q_compliance_rate(db: Session, ctx: Context, ppe: list[str]) -> tuple[dict, str | None]:
    people = stats.people_summary(db, ctx.filters)
    if people["sessions"] == 0:
        return people, None
    classified = people["compliant"] + people["non_compliant"]
    if ctx.lang == "fr":
        text = (f"Taux de conformité ({ctx.scope}) : {_pct(people['compliance_rate'], 'fr')}, soit "
                f"{_n(people['compliant'], 'personne conforme', 'personnes conformes')} sur "
                f"{_n(classified, 'personne classée', 'personnes classées')}. "
                f"{_n(people['uncertain'], 'personne incertaine non comptée', 'personnes incertaines non comptées')} dans le taux.")
    else:
        text = (f"Compliance rate ({ctx.scope}): {_pct(people['compliance_rate'], 'en')}, i.e. "
                f"{people['compliant']} compliant out of {_n(classified, 'classified person', 'classified people')}. "
                f"{_n(people['uncertain'], 'uncertain person', 'uncertain people')} not counted in the rate.")
    return people, text


def q_ppe_persons(db: Session, ctx: Context, ppe: list[str]) -> tuple[dict, str | None]:
    sessions = stats.people_summary(db, ctx.filters)["sessions"]
    rows = []
    for p in _ppe_list(ctx, ppe):
        f = stats.StatsFilters(ctx.filters.start, ctx.filters.end, ctx.filters.zone_id, p)
        row = stats.ppe_non_compliance(db, f)[0]
        row["pending"] = stats.missing_ppe(db, f)[0]["pending"]
        rows.append(row)
    data = {"ppe": rows}
    if sessions == 0:
        return data, None
    parts = []
    for r in rows:
        name = PPE_NAMES[ctx.lang][r["ppe"]]
        if r["persons_analysed"] == 0:
            parts.append(f"Aucune personne analysée dans une zone où le {name} est obligatoire." if ctx.lang == "fr"
                         else f"Nobody was analysed in a zone where the {name} is required.")
        elif ctx.lang == "fr":
            parts.append(f"Personnes sans {name} confirmées par le responsable HSE : {r['persons_with_alert']} sur "
                         f"{_n(r['persons_analysed'], 'personne analysée', 'personnes analysées')} dans les zones où le {name} est obligatoire "
                         f"({_pct(r['non_compliance_rate'], 'fr')}). Alertes {name} en attente de validation : {r['pending']}.")
        else:
            parts.append(f"People confirmed without a {name} by the HSE officer: {r['persons_with_alert']} out of "
                         f"{_n(r['persons_analysed'], 'person analysed', 'people analysed')} in zones where the {name} is required "
                         f"({_pct(r['non_compliance_rate'], 'en')}). {name.capitalize()} alerts awaiting validation: {r['pending']}.")
    prefix = f"({ctx.scope}) " if ctx.lang == "fr" else f"({ctx.scope}) "
    return data, prefix + " ".join(parts)


def q_missing_ppe(db: Session, ctx: Context, ppe: list[str]) -> tuple[dict, str | None]:
    f = stats.StatsFilters(ctx.filters.start, ctx.filters.end, ctx.filters.zone_id, None)
    rows = stats.missing_ppe(db, f)
    data = {"missing_ppe": rows}
    if all(r["validated"] == 0 and r["pending"] == 0 for r in rows):
        return data, None
    names = PPE_NAMES[ctx.lang]
    if ctx.lang == "fr":
        detail = " ; ".join(f"{names[r['ppe']]} : {_n(r['validated'], 'validée', 'validées')}, {r['pending']} en attente" for r in rows)
        head = (f"EPI le plus manquant ({ctx.scope}) : {names[rows[0]['ppe']]}, avec "
                f"{_n(rows[0]['validated'], 'non-conformité validée', 'non-conformités validées')}." if rows[0]["validated"] else
                f"Aucune non-conformité validée pour le moment ({ctx.scope}).")
        return data, f"{head} Détail : {detail}."
    detail = "; ".join(f"{names[r['ppe']]}: {r['validated']} validated, {r['pending']} pending" for r in rows)
    head = (f"Most missing PPE ({ctx.scope}): {names[rows[0]['ppe']]}, with "
            f"{_n(rows[0]['validated'], 'validated non-compliance', 'validated non-compliances')}." if rows[0]["validated"] else f"No validated non-compliance yet ({ctx.scope}).")
    return data, f"{head} Details: {detail}."


def q_alerts(db: Session, ctx: Context, ppe: list[str]) -> tuple[dict, str | None]:
    counts = stats.alert_counts(db, ctx.filters)
    if counts["total"] == 0:
        return counts, None
    if ctx.lang == "fr":
        text = (f"Alertes ({ctx.scope}) : {counts['total']} au total. "
                f"{_n(counts['validated'], 'non-conformité validée', 'non-conformités validées')} "
                f"({_n(counts['confirmed'], 'confirmée', 'confirmées')}, {_n(counts['corrected'], 'corrigée', 'corrigées')}) concernant "
                f"{_n(counts['persons_validated'], 'personne', 'personnes')}, {counts['pending']} en attente de "
                f"validation et {_n(counts['rejected'], 'fausse alerte', 'fausses alertes')}.")
    else:
        text = (f"Alerts ({ctx.scope}): {counts['total']} in total. "
                f"{_n(counts['validated'], 'validated non-compliance', 'validated non-compliances')} "
                f"({counts['confirmed']} confirmed, {counts['corrected']} corrected) involving "
                f"{_n(counts['persons_validated'], 'person', 'people')}, {counts['pending']} awaiting validation "
                f"and {_n(counts['rejected'], 'false alert', 'false alerts')}.")
    return counts, text


def q_pending(db: Session, ctx: Context, ppe: list[str]) -> tuple[dict, str | None]:
    counts = stats.alert_counts(db, ctx.filters)
    by_ppe = stats.missing_ppe(db, ctx.filters)
    data = {"pending": counts["pending"], "by_ppe": [{"ppe": r["ppe"], "pending": r["pending"]} for r in by_ppe]}
    if counts["total"] == 0:
        return data, None
    names = PPE_NAMES[ctx.lang]
    if ctx.lang == "fr":
        detail = ", ".join(f"{names[r['ppe']]} : {r['pending']}" for r in by_ppe)
        return data, (f"Alertes en attente de validation ({ctx.scope}) : {counts['pending']} ({detail}). "
                      "Elles ne sont pas encore comptées comme des non-conformités.")
    detail = ", ".join(f"{names[r['ppe']]}: {r['pending']}" for r in by_ppe)
    return data, (f"Alerts awaiting validation ({ctx.scope}): {counts['pending']} ({detail}). "
                  "They are not yet counted as non-compliances.")


def q_false_alerts(db: Session, ctx: Context, ppe: list[str]) -> tuple[dict, str | None]:
    counts = stats.alert_counts(db, ctx.filters)
    reasons = stats.false_alerts(db, ctx.filters)
    checked = counts["validated"] + counts["rejected"]
    rate = round(counts["rejected"] / checked, 4) if checked else None
    data = {"rejected": counts["rejected"], "checked": checked, "false_alert_rate": rate, "by_reason": reasons}
    if counts["total"] == 0:
        return data, None
    zone_names = dict(db.execute(select(Zone.zone_id, Zone.name)).tuples().all())
    labels = REJECT_REASONS[ctx.lang]
    detail = " ; ".join(f"{labels.get(r['reject_reason'], r['reject_reason'])} : {r['count']} ({zone_names.get(r['zone_id'], r['zone_id'])})"
                        for r in reasons) if ctx.lang == "fr" else \
        "; ".join(f"{labels.get(r['reject_reason'], r['reject_reason'])}: {r['count']} ({zone_names.get(r['zone_id'], r['zone_id'])})"
                  for r in reasons)
    if ctx.lang == "fr":
        text = (f"Fausses alertes ({ctx.scope}) : {counts['rejected']} sur "
                f"{_n(checked, 'alerte déjà vérifiée', 'alertes déjà vérifiées')} par le responsable HSE ({_pct(rate, 'fr')}).")
        return data, text + (f" Motifs : {detail}." if reasons else "")
    text = (f"False alerts ({ctx.scope}): {counts['rejected']} out of "
            f"{_n(checked, 'alert already checked', 'alerts already checked')} by the HSE officer ({_pct(rate, 'en')}).")
    return data, text + (f" Reasons: {detail}." if reasons else "")


def q_zone_comparison(db: Session, ctx: Context, ppe: list[str], zone_ids: list[str] | None = None) -> tuple[dict, str | None]:
    f = stats.StatsFilters(ctx.filters.start, ctx.filters.end, None, ctx.filters.ppe)
    rows = [z for z in stats.per_zone(db, f) if not zone_ids or z["zone_id"] in zone_ids]
    data = {"zones": rows}
    if not rows:
        return data, None
    if ctx.lang == "fr":
        parts = [f"{z['name']} : taux de conformité {_pct(z['compliance_rate'], 'fr')} "
                 f"({_n(z['persons'], 'personne', 'personnes')}), {_n(z['alerts_total'], 'alerte', 'alertes')} dont "
                 f"{_n(z['alerts_validated'], 'validée', 'validées')} et {z['alerts_pending']} en attente" for z in rows]
        text = f"Comparaison des zones ({ctx.scope}) : " + " ; ".join(parts) + "."
    else:
        parts = [f"{z['name']}: compliance rate {_pct(z['compliance_rate'], 'en')} "
                 f"({_n(z['persons'], 'person', 'people')}), {_n(z['alerts_total'], 'alert', 'alerts')} including "
                 f"{z['alerts_validated']} validated and {z['alerts_pending']} pending" for z in rows]
        text = f"Zone comparison ({ctx.scope}): " + "; ".join(parts) + "."
    rated = [z for z in rows if z["compliance_rate"] is not None]
    if len(rated) >= 2:
        worst = min(rated, key=lambda z: (z["compliance_rate"], z["zone_id"]))
        text += (f" Zone la moins conforme : {worst['name']}." if ctx.lang == "fr"
                 else f" Least compliant zone: {worst['name']}.")
    return data, text


MAX_DAYS_IN_TEXT = 14


def q_trend(db: Session, ctx: Context, ppe: list[str]) -> tuple[dict, str | None]:
    days = stats.alerts_per_day(db, ctx.filters)
    data = {"days": days, "timezone": stats.timezone_name()}
    if not days:
        return data, None
    shown = days[-MAX_DAYS_IN_TEXT:]
    busiest = max(days, key=lambda d: (d["total"], d["day"]))

    def dm(iso: str) -> str:
        return f"{iso[8:10]}/{iso[5:7]}"

    if ctx.lang == "fr":
        parts = [f"{dm(d['day'])} : {d['total']} ({_n(d['validated'], 'validée', 'validées')}, {d['pending']} en attente, "
                 f"{_n(d['rejected'], 'rejetée', 'rejetées')})" for d in shown]
        text = f"Alertes par jour ({ctx.scope}) : " + " ; ".join(parts) + "."
        if len(days) > len(shown):
            text += f" Seuls les {len(shown)} derniers jours sont détaillés."
        text += f" Jour le plus chargé : {dm(busiest['day'])} ({_n(busiest['total'], 'alerte', 'alertes')})."
    else:
        parts = [f"{dm(d['day'])}: {d['total']} ({d['validated']} validated, {d['pending']} pending, "
                 f"{d['rejected']} rejected)" for d in shown]
        text = f"Alerts per day ({ctx.scope}): " + "; ".join(parts) + "."
        if len(days) > len(shown):
            text += f" Only the last {len(shown)} days are detailed."
        text += f" Busiest day: {dm(busiest['day'])} ({_n(busiest['total'], 'alert', 'alerts')})."
    return data, text


QUERIES: dict[str, Callable[..., tuple[dict, str | None]]] = {
    "overview": q_overview, "persons": q_persons, "compliance_rate": q_compliance_rate,
    "ppe_persons": q_ppe_persons, "missing_ppe": q_missing_ppe, "alerts": q_alerts, "pending": q_pending,
    "false_alerts": q_false_alerts, "zone_comparison": q_zone_comparison, "trend": q_trend,
}
assert set(QUERIES) == set(INTENTS)


def no_data_message(ctx: Context, intent: str) -> str:
    alerts_based = intent in ("missing_ppe", "alerts", "pending", "false_alerts", "trend")
    if ctx.lang == "fr":
        return (f"Aucune alerte enregistrée ({ctx.scope})." if alerts_based
                else f"Aucune session d'analyse terminée ({ctx.scope}) : je ne peux pas répondre sans données.")
    return (f"No alert recorded ({ctx.scope})." if alerts_based
            else f"No completed analysis session ({ctx.scope}): I cannot answer without data.")


# --- Rédaction par le LLM et contrôle des nombres -----------------------------------------------


def phrasing_prompt(question: str, facts: str, lang: str) -> str:
    language = "français" if lang == "fr" else "anglais"
    return (
        "Tu es l'assistant de données d'un responsable HSE (sécurité au travail). Réponds à la question en "
        f"{language}, en 1 à 3 phrases, en utilisant UNIQUEMENT les faits ci-dessous. N'ajoute aucun chiffre, "
        "aucune explication et aucun conseil qui ne figurent pas dans les faits. Les alertes en attente ne sont "
        "pas des non-conformités confirmées.\n"
        f"Question : {question}\nFaits : {facts}\nRéponse :"
    )


def _numbers(text: str) -> set[str]:
    out = set()
    for raw in re.findall(r"\d+(?:[.,]\d+)?", text):
        value = float(raw.replace(",", "."))
        out.add(f"{value:g}")
    return out


def check_phrase(answer: str, facts: str, question: str) -> str | None:
    """Motif de refus de la phrase du LLM, ou None si elle est acceptable."""
    answer = answer.strip()
    if not answer or len(answer) > 1000 or "{" in answer or answer.startswith("[FakeLLM]"):
        return "réponse du LLM vide ou mal formée"
    unknown = _numbers(answer) - _numbers(facts) - _numbers(question)
    if unknown:
        return f"nombre absent des données dans la réponse du LLM : {', '.join(sorted(unknown))}"
    return None


# --- Point d'entrée -----------------------------------------------------------------------------


def _uses_llm(llm: LLM) -> bool:
    # En mode `fake` (développement, défaut de SAFETY_LLM), aucune vraie rédaction : phrase modèle.
    return not (isinstance(llm, FakeLLM) and llm.reply is None)


def answer(db: Session, question: str, llm: LLM | None = None, now: datetime | None = None) -> dict[str, Any]:
    """Répond à une question sur les résultats enregistrés (lecture seule)."""
    llm = llm if llm is not None else get_llm()
    use_llm = _uses_llm(llm)
    now = now or datetime.now(timezone.utc)
    now_local = now.astimezone(stats.local_zone())
    zones = db.execute(select(Zone.zone_id, Zone.name).order_by(Zone.zone_id)).tuples().all()
    parsed = parse_question(question, zones, now_local)
    lang = parsed.language
    result: dict[str, Any] = {"question": question, "answer": "", "understood": False, "out_of_scope": False,
                              "intent": None, "intent_label": None, "understood_by": None, "phrased_by": "template",
                              "fallback_reason": None, "filters": None, "data": None}

    if parsed.invalid_date:
        result["answer"] = MESSAGES[lang]["invalid_date"]
        return result
    if parsed.knowledge:
        result.update(answer=MESSAGES[lang]["knowledge"], out_of_scope=True)
        return result

    intent, zone_ids, ppe, period = parsed.intent, parsed.zone_ids, parsed.ppe, parsed.period
    understood_by = "rules"
    if intent is None:
        if not use_llm:
            result["answer"] = MESSAGES[lang]["not_understood"]
            return result
        try:
            choice = llm_understanding(llm.generate(understanding_prompt(question, zones)), zones)
        except LLMUnavailable as e:
            result.update(answer=MESSAGES[lang]["not_understood"], fallback_reason=f"LLM indisponible : {e}")
            return result
        if choice is None:
            result.update(answer=MESSAGES[lang]["not_understood"], out_of_scope=True)
            return result
        intent, understood_by = choice["intent"], "llm"
        zone_ids = zone_ids or ([choice["zone_id"]] if choice["zone_id"] else [])
        ppe = ppe or ([choice["ppe"]] if choice["ppe"] else [])
        if period.key == "all" and choice["period"] != "all":
            period = make_period(choice["period"], now_local)

    zone_id = zone_ids[0] if len(zone_ids) == 1 else None
    zone_name = dict(zones).get(zone_id) if zone_id else None
    ppe_filter = ppe[0] if len(ppe) == 1 and intent not in ("missing_ppe",) else None
    scope = period.label(lang)
    if zone_name:
        scope += f", zone {zone_name}"
    if ppe_filter and intent in ("alerts", "pending", "false_alerts", "trend", "zone_comparison"):
        scope += f", {PPE_NAMES[lang][ppe_filter]}"
    ctx = Context(lang, stats.StatsFilters(period.start, period.end, zone_id, ppe_filter), scope, zone_name)

    query = QUERIES[intent]
    data, facts = (query(db, ctx, ppe, zone_ids) if intent == "zone_comparison" else query(db, ctx, ppe))
    result.update(
        understood=True, intent=intent, intent_label=INTENTS[intent][lang], understood_by=understood_by, data=data,
        filters={"period": period.key, "period_label": period.label(lang),
                 "start": period.start.isoformat() if period.start else None,
                 "end": period.end.isoformat() if period.end else None,
                 "zone_id": zone_id, "zone_name": zone_name, "ppe": ppe[0] if len(ppe) == 1 else None},
    )
    if facts is None:                       # aucune donnée : on le dit, sans appeler le LLM
        result["answer"] = no_data_message(ctx, intent)
        return result
    result["answer"] = facts
    if not use_llm:
        return result
    try:
        phrase = llm.generate(phrasing_prompt(question, facts, lang))
    except LLMUnavailable as e:
        result["fallback_reason"] = f"LLM indisponible : {e}"
        return result
    refused = check_phrase(phrase, facts, question)
    if refused:
        result["fallback_reason"] = refused
        return result
    result.update(answer=phrase.strip(), phrased_by="llm")
    return result
