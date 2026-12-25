"""Data Assistant : questions en langage naturel sur les résultats enregistrés (CDC §4, ADR 024).

- `POST /api/assistant/data` : réponse, requête utilisée, filtres compris et données

Réservé au responsable HSE (CDC §2). La logique est dans `src/business/data_assistant.py` ; les chiffres
viennent des requêtes prédéfinies de `src/business/stats.py` (les mêmes que le dashboard). L'assistant
documentaire (RAG, C5) est à côté : `POST /api/assistant/knowledge`.
"""

from __future__ import annotations

from typing import Any, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict, Field, field_validator
from sqlalchemy.orm import Session

from src.business import data_assistant as service
from src.business.auth import require_hse
from src.business.db import get_db
from src.business.models import User

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

EXAMPLE = {
    "question": "Combien de personnes ne portent pas de casque au chantier ?",
    "answer": "Sur l'ensemble des analyses de la zone Chantier, 1 personne a été confirmée sans casque sur 9 "
              "personnes analysées (11 %) ; 1 autre alerte casque attend la validation du responsable HSE.",
    "understood": True, "out_of_scope": False,
    "intent": "ppe_persons", "intent_label": "personnes sans un EPI",
    "understood_by": "rules", "phrased_by": "llm", "fallback_reason": None,
    "filters": {"period": "all", "period_label": "toutes les données", "start": None, "end": None,
                "zone_id": "chantier", "zone_name": "Chantier - gros oeuvre", "ppe": "helmet"},
    "data": {"ppe": [{"ppe": "helmet", "persons_with_alert": 1, "persons_analysed": 9,
                      "non_compliance_rate": 0.1111, "pending": 1}]},
}


class DataQuestion(BaseModel):
    """Question sur les résultats d'analyse, en français ou en anglais."""

    question: str = Field(..., max_length=500, description="Question en langage naturel (1 à 500 caractères).")

    model_config = ConfigDict(json_schema_extra={"examples": [{"question": "Quel EPI manque le plus cette semaine ?"}]})

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("la question est vide")
        return v


class DataFilters(BaseModel):
    period: str = Field(..., description="Période comprise : all, today, yesterday, this_week, last_week, "
                                         "this_month, last_month, last_7_days, last_30_days, last_n_days, date.")
    period_label: str = Field(..., description="Période en clair, dans la langue de la question.")
    start: str | None = Field(..., description="Début (UTC, inclus) ; vide pour toutes les données.")
    end: str | None = Field(..., description="Fin (UTC, exclue).")
    zone_id: str | None
    zone_name: str | None
    ppe: Literal["helmet", "vest"] | None


class DataAnswer(BaseModel):
    question: str
    answer: str = Field(..., description="Réponse dans la langue de la question.")
    understood: bool = Field(..., description="Faux si la question n'a pas été comprise (exemples proposés).")
    out_of_scope: bool = Field(..., description="Vrai si la question ne porte pas sur les résultats "
                                                "(question sur les règles : renvoyée vers l'onglet Documents).")
    intent: str | None = Field(..., description="Requête prédéfinie utilisée.")
    intent_label: str | None
    understood_by: Literal["rules", "llm"] | None = Field(..., description="Question comprise par les règles, ou par le LLM en secours.")
    phrased_by: Literal["llm", "template"] = Field(..., description="Phrase rédigée par le LLM, ou phrase modèle calculée par le code.")
    fallback_reason: str | None = Field(..., description="Pourquoi la phrase modèle a remplacé celle du LLM (LLM indisponible, nombre non vérifié).")
    filters: DataFilters | None
    data: dict[str, Any] | None = Field(..., description="Résultat de la requête (pour un tableau dans la page).")

    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE]})


@router.post(
    "/data",
    response_model=DataAnswer,
    summary="Poser une question sur les résultats d'analyse (Data Assistant)",
    description=(
        "Comprend la question (règles en français et en anglais, puis LLM en secours), exécute une **requête "
        "prédéfinie en lecture seule** (mêmes chiffres que le dashboard) et rédige la réponse.\n\n"
        "- **Contrôle** : si la phrase du LLM contient un nombre absent des données, ou si le LLM ne répond pas, "
        "la phrase modèle est renvoyée (`phrased_by = template`, motif dans `fallback_reason`).\n"
        "- **Sans données** : l'assistant le dit, sans appeler le LLM.\n"
        "- **Question sur les règles de sécurité** : `out_of_scope = true`, renvoi vers `/api/assistant/knowledge`.\n"
        "- **Temps de réponse** sur CPU : ~30–40 s avec le LLM local ; < 100 ms sans LLM ou sans données."
    ),
    responses={
        401: {"description": "Non connecté."},
        403: {"description": "Réservé au responsable HSE."},
        422: {"description": "Question vide ou de plus de 500 caractères."},
        503: {"description": "Base de données indisponible (PostgreSQL arrêté)."},
    },
)
def ask_data(body: DataQuestion, db: Session = Depends(get_db), _: User = Depends(require_hse)) -> dict:
    return service.answer(db, body.question)
