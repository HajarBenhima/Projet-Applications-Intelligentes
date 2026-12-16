"""Route FastAPI du RAG (contrat C5).

À inclure dans l'application principale :

    from src.assistant.rag.answer import warmup as rag_warmup
    from src.assistant.rag.api import router as knowledge_router

    app.include_router(knowledge_router)
    rag_warmup()   # au démarrage : charge les modèles une seule fois (~20 s)
"""

from __future__ import annotations

from fastapi import APIRouter
from pydantic import BaseModel, Field, field_validator

from src.assistant.rag.answer import answer_question

router = APIRouter(prefix="/api/assistant", tags=["assistant"])


class KnowledgeQuestion(BaseModel):
    question: str = Field(..., max_length=1000)

    @field_validator("question")
    @classmethod
    def not_blank(cls, v: str) -> str:
        v = v.strip()
        if not v:
            raise ValueError("la question est vide")
        return v


class Source(BaseModel):
    document: str
    page: int
    excerpt: str


class KnowledgeAnswer(BaseModel):
    answer: str
    sources: list[Source]
    found: bool


@router.post("/knowledge", response_model=KnowledgeAnswer)
def ask_knowledge(body: KnowledgeQuestion) -> dict:
    return answer_question(body.question)
