"""Route FastAPI du RAG (contrat C5).

À inclure dans l'application principale :

    from src.assistant.rag.answer import warmup as rag_warmup
    from src.assistant.rag.api import router as knowledge_router

    app.include_router(knowledge_router)
    rag_warmup()   # au démarrage : charge les modèles une seule fois (~20 s)

La documentation interactive (entrées, réponses, codes d'erreur) est générée par FastAPI
dans `/docs` à partir des modèles et des exemples ci-dessous.
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, ConfigDict, Field, field_validator

from src.assistant.rag.answer import NOT_FOUND, answer_question

router = APIRouter(prefix="/api/assistant", tags=["assistant"])

EXAMPLE_FOUND = {
    "answer": "L'employeur doit fournir gratuitement les EPI aux travailleurs [1] ; au Royaume-Uni, "
              "il ne peut pas leur en faire payer le coût [2].",
    "sources": [
        {"document": "OSHA_3151_PPE_2023.pdf", "page": 7,
         "excerpt": "A final rule on payment for PPE, published in November 2007, requires that all PPE, "
                    "with a few exceptions, will be provided by the employer at no cost to the employee."},
        {"document": "HSE_L25_PPE_at_work_2022.pdf", "page": 12,
         "excerpt": "An employer cannot ask for money from an employee for PPE…"},
    ],
    "found": True,
}
EXAMPLE_NOT_FOUND = {"answer": NOT_FOUND, "sources": [], "found": False}


class KnowledgeQuestion(BaseModel):
    """Question posée à l'assistant documentaire (en français de préférence)."""

    question: str = Field(..., max_length=1000, description="Question en langage naturel (1 à 1000 caractères).")

    model_config = ConfigDict(json_schema_extra={"examples": [{"question": "L'employeur peut-il faire payer les EPI ?"}]})

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("la question est vide")
        return v


class Source(BaseModel):
    document: str = Field(..., description="Nom du PDF indexé.")
    page: int = Field(..., description="Page du PDF (à partir de 1), pas le numéro imprimé.")
    excerpt: str = Field(..., description="Extrait du passage cité (300 caractères au plus).")


class KnowledgeAnswer(BaseModel):
    answer: str = Field(..., description="Réponse en français, avec des renvois [n] vers `sources`.")
    sources: list[Source] = Field(..., description="Passages réellement cités ; vide si `found` est faux.")
    found: bool = Field(..., description="Faux si les documents ne contiennent pas l'information (abstention).")

    model_config = ConfigDict(json_schema_extra={"examples": [EXAMPLE_FOUND, EXAMPLE_NOT_FOUND]})


@router.post(
    "/knowledge",
    response_model=KnowledgeAnswer,
    summary="Poser une question sur les documents de sécurité (RAG)",
    description=(
        "Recherche les passages les plus proches dans les PDF indexés (directive 89/656/CEE, HSE L25, "
        "OSHA 3151), les reclasse, puis fait rédiger une réponse citée par le LLM local.\n\n"
        "- **Abstention** : si aucun passage n'est assez proche (similarité < 0,46), ou si le LLM indique "
        "que l'information n'est pas dans les documents, `found = false` et `sources = []`, sans réponse inventée.\n"
        "- **Mode de secours** : si le LLM ne répond pas, la réponse donne les 2 meilleurs extraits "
        "(même format, `found = true`).\n"
        "- **Temps de réponse** sur CPU : ~30–40 s avec le LLM, < 2 s en cas d'abstention."
    ),
    responses={
        200: {
            "description": "Réponse citée, ou abstention (`found = false`).",
            "content": {"application/json": {"examples": {
                "trouvé": {"summary": "Réponse citée", "value": EXAMPLE_FOUND},
                "abstention": {"summary": "Information absente des documents", "value": EXAMPLE_NOT_FOUND},
            }}},
        },
        422: {"description": "Question vide, absente ou de plus de 1000 caractères."},
        500: {"description": "Index RAG introuvable : lancer `python -m training.reproduce --steps rag`."},
    },
)
def ask_knowledge(body: KnowledgeQuestion) -> dict:
    return answer_question(body.question)
