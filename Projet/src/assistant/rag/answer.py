"""RAG — recherche des passages et réponse citée (contrat C5).

1. La question est encodée et comparée aux passages indexés (ChromaDB).
2. Seuls les passages dont la similarité cosinus dépasse `MIN_SIMILARITY` sont gardés.
3. Aucun passage pertinent → abstention, sans appeler le LLM.
4. Sinon, le LLM rédige une réponse en français à partir des seuls passages,
   en les citant [1], [2]… ; la réponse renvoie le document et la page de chaque source.
"""

from __future__ import annotations

import os
import re
from dataclasses import dataclass
from typing import Callable

from src.assistant.llm import LLM, get_llm

TOP_K = 4
# Calibré sur 13 questions (8 dans le corpus, 5 hors corpus) avec
# paraphrase-multilingual-mpnet-base-v2 : pire question du corpus 0,530,
# meilleure question hors corpus 0,396. À revalider lors de l'évaluation RAG.
MIN_SIMILARITY = float(os.getenv("SAFETY_RAG_MIN_SIMILARITY", "0.46"))
EXCERPT_CHARS = 300
NOT_FOUND = "Je n'ai pas trouvé cette information dans les documents indexés."

PROMPT_TEMPLATE = """Tu es l'assistant documentaire de Safety, une application de suivi des équipements de protection individuelle (EPI).
Réponds en français, uniquement à partir des passages ci-dessous. Certains passages sont en anglais : traduis l'information, sans inventer.
Cite chaque information avec le numéro du passage entre crochets, par exemple [1].
Si les passages ne permettent pas de répondre, réponds exactement : « {not_found} »

Passages :
{passages}

Question : {question}
Réponse :"""


@dataclass
class Passage:
    text: str
    document: str
    page: int
    similarity: float


Retriever = Callable[[str, int], list[Passage]]


def chroma_retriever(question: str, k: int = TOP_K) -> list[Passage]:
    from src.assistant.rag.index import embed, get_collection

    res = get_collection().query(query_embeddings=embed([question]), n_results=k)
    return [
        Passage(text=t, document=m["document"], page=int(m["page"]), similarity=1 - d)
        for t, m, d in zip(res["documents"][0], res["metadatas"][0], res["distances"][0])
    ]


def build_prompt(question: str, passages: list[Passage]) -> str:
    numbered = "\n\n".join(
        f"[{i}] ({p.document}, page {p.page})\n{p.text}" for i, p in enumerate(passages, start=1)
    )
    return PROMPT_TEMPLATE.format(not_found=NOT_FOUND, passages=numbered, question=question)


def excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    text = " ".join(text.split())
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def cited_indices(answer: str, n: int) -> list[int]:
    """Numéros [i] réellement cités dans la réponse, dans l'ordre, sans doublon."""
    seen = []
    for m in re.findall(r"\[(\d+)\]", answer):
        i = int(m)
        if 1 <= i <= n and i not in seen:
            seen.append(i)
    return seen


def answer_question(
    question: str,
    retriever: Retriever = chroma_retriever,
    llm: LLM | None = None,
    k: int = TOP_K,
    min_similarity: float = MIN_SIMILARITY,
) -> dict:
    """Renvoie `{answer, sources: [{document, page, excerpt}], found}` (format C5)."""
    passages = [p for p in retriever(question, k) if p.similarity >= min_similarity]
    if not passages:
        return {"answer": NOT_FOUND, "sources": [], "found": False}

    llm = llm or get_llm()
    answer = llm.generate(build_prompt(question, passages)).strip()
    if NOT_FOUND in answer:
        return {"answer": NOT_FOUND, "sources": [], "found": False}

    # On garde les passages cités ; si le LLM n'a rien cité (ex. FakeLLM), on renvoie tous les passages utilisés.
    used = cited_indices(answer, len(passages)) or list(range(1, len(passages) + 1))
    sources = [
        {"document": passages[i - 1].document, "page": passages[i - 1].page, "excerpt": excerpt(passages[i - 1].text)}
        for i in used
    ]
    return {"answer": answer, "sources": sources, "found": True}
