"""RAG — recherche des passages et réponse citée (contrat C5).

1. La question est encodée et comparée aux passages indexés (ChromaDB) :
   les `N_CANDIDATES` plus proches sont retenus.
2. Un reranker multilingue (cross-encoder) relit chaque paire question/passage
   et garde les `TOP_K` meilleurs.
3. Si même le passage le plus proche a une similarité cosinus sous `MIN_SIMILARITY`,
   la question est hors corpus → abstention, sans appeler le LLM.
4. Sinon, le LLM rédige une réponse en français à partir des seuls passages,
   en les citant [1], [2]… ; la réponse renvoie le document et la page de chaque source.
5. Si le LLM est indisponible (Ollama arrêté, délai dépassé), mode de secours
   extractif : on renvoie les passages les plus pertinents, cités, sans reformulation.
"""

from __future__ import annotations

import os
import logging
import re
from dataclasses import dataclass
from functools import lru_cache
from typing import Callable

from src.assistant.llm import LLM, LLMUnavailable, get_llm

log = logging.getLogger(__name__)

TOP_K = 4
N_CANDIDATES = 20
RERANK_MODEL = os.getenv("SAFETY_RERANK_MODEL", "cross-encoder/mmarco-mMiniLMv2-L12-H384-v1")
USE_RERANK = os.getenv("SAFETY_RAG_RERANK", "1") != "0"
# Calibré sur 13 questions (8 dans le corpus, 5 hors corpus) avec
# paraphrase-multilingual-mpnet-base-v2 : pire question du corpus 0,530,
# meilleure question hors corpus 0,396. À revalider lors de l'évaluation RAG.
MIN_SIMILARITY = float(os.getenv("SAFETY_RAG_MIN_SIMILARITY", "0.46"))
EXCERPT_CHARS = 300
NOT_FOUND = "Je n'ai pas trouvé cette information dans les documents indexés."
EXTRACTIVE_K = 2
EXTRACTIVE_INTRO = (
    "Le modèle de langage n'est pas disponible pour le moment : "
    "voici les passages les plus pertinents des documents."
)

PROMPT_TEMPLATE = """Tu es l'assistant documentaire de Safety, une application de suivi des équipements de protection individuelle (EPI).
Réponds en français, uniquement à partir des passages ci-dessous. Certains passages sont en anglais : traduis l'information, sans inventer.
Réponds en 2 à 5 phrases, sans introduction. Cite chaque information avec le numéro du passage entre crochets, par exemple [1].
Les documents portent sur la réglementation de l'Union européenne, du Royaume-Uni et des États-Unis. Si la question nomme explicitement un autre pays, commence par dire que les documents indexés ne couvrent pas ce pays ; sinon, ne parle pas des pays non couverts.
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


@lru_cache(maxsize=1)
def get_reranker(model_name: str = RERANK_MODEL):
    from sentence_transformers import CrossEncoder

    return CrossEncoder(model_name, max_length=384)


def chroma_retriever(question: str, k: int = TOP_K, rerank: bool = USE_RERANK) -> list[Passage]:
    """Les `k` meilleurs passages, triés par le reranker (ou par similarité si `rerank=False`).

    Le passage le plus proche au sens de la similarité est toujours gardé, pour que
    l'abstention dépende de la question et pas de l'ordre du reranker.
    """
    from src.assistant.rag.index import embed, get_collection

    n = max(k, N_CANDIDATES) if rerank else k
    res = get_collection().query(query_embeddings=embed([question]), n_results=n)
    candidates = [
        Passage(text=t, document=m["document"], page=int(m["page"]), similarity=1 - d)
        for t, m, d in zip(res["documents"][0], res["metadatas"][0], res["distances"][0])
    ]
    if not rerank or len(candidates) <= 1:
        return candidates[:k]
    scores = get_reranker().predict([(question, p.text) for p in candidates])
    ranked = [p for _, p in sorted(zip(scores, candidates), key=lambda x: -x[0])][:k]
    closest = candidates[0]
    if closest not in ranked:
        ranked[-1] = closest
    return ranked


def warmup() -> None:
    """Charge l'index, le modèle d'embeddings et le reranker une fois, au démarrage du serveur
    (sinon la première question prend ~20 s sur CPU)."""
    from src.assistant.rag.index import embed, get_collection

    get_collection()
    embed(["warmup"])
    if USE_RERANK:
        get_reranker().predict([("warmup", "warmup")])
    llm = get_llm()
    if hasattr(llm, "warmup"):
        try:
            llm.warmup()
        except LLMUnavailable as e:
            log.warning("LLM indisponible au démarrage, le RAG passera en mode extractif : %s", e)


def build_prompt(question: str, passages: list[Passage]) -> str:
    numbered = "\n\n".join(
        f"[{i}] ({p.document}, page {p.page})\n{p.text}" for i, p in enumerate(passages, start=1)
    )
    return PROMPT_TEMPLATE.format(not_found=NOT_FOUND, passages=numbered, question=question)


def trim_partial_start(text: str, window: int = 150) -> str:
    """Les passages se chevauchent et peuvent commencer au milieu d'un mot ou d'une phrase :
    on repart du début de la phrase suivante (ou du mot suivant) quand c'est le cas."""
    if not text or not text[0].islower():
        return text
    m = re.search(r"[.!?:;]\s+(?=\S)", text[:window])
    if m:
        return text[m.end():]
    return text.split(" ", 1)[1] if " " in text else text


def excerpt(text: str, limit: int = EXCERPT_CHARS) -> str:
    text = trim_partial_start(" ".join(text.split()))
    return text if len(text) <= limit else text[: limit - 1].rsplit(" ", 1)[0] + "…"


def cited_indices(answer: str, n: int) -> list[int]:
    """Numéros [i] réellement cités dans la réponse, dans l'ordre, sans doublon."""
    seen = []
    for m in re.findall(r"\[(\d+)\]", answer):
        i = int(m)
        if 1 <= i <= n and i not in seen:
            seen.append(i)
    return seen


def is_reworded_abstention(answer: str, n: int) -> bool:
    """Le LLM reformule parfois la phrase d'abstention : sans aucune citation [n],
    une réponse qui dit « pas trouvé » est traitée comme une abstention."""
    return not cited_indices(answer, n) and "pas trouvé" in answer.lower()


def source(p: Passage) -> dict:
    return {"document": p.document, "page": p.page, "excerpt": excerpt(p.text)}


def extractive_answer(passages: list[Passage], n: int = EXTRACTIVE_K) -> dict:
    """Mode de secours sans LLM : les `n` meilleurs passages, numérotés comme les sources."""
    kept = passages[:n]
    lines = [f"[{i}] {excerpt(p.text)} ({p.document}, page {p.page})" for i, p in enumerate(kept, start=1)]
    return {"answer": "\n\n".join([EXTRACTIVE_INTRO, *lines]), "sources": [source(p) for p in kept], "found": True}


def answer_question(
    question: str,
    retriever: Retriever = chroma_retriever,
    llm: LLM | None = None,
    k: int = TOP_K,
    min_similarity: float = MIN_SIMILARITY,
) -> dict:
    """Renvoie `{answer, sources: [{document, page, excerpt}], found}` (format C5)."""
    passages = retriever(question, k)
    if not passages or max(p.similarity for p in passages) < min_similarity:
        return {"answer": NOT_FOUND, "sources": [], "found": False}

    llm = llm or get_llm()
    try:
        answer = llm.generate(build_prompt(question, passages)).strip()
    except LLMUnavailable as e:
        log.warning("LLM indisponible, réponse extractive : %s", e)
        return extractive_answer(passages)
    if NOT_FOUND in answer:
        return {"answer": NOT_FOUND, "sources": [], "found": False}
    if is_reworded_abstention(answer, len(passages)):
        # Ex. « Les documents ne couvrent pas la loi marocaine… je n'ai pas trouvé… » :
        # on garde l'explication du LLM, sans sources.
        return {"answer": answer, "sources": [], "found": False}

    # On garde les passages cités ; si le LLM n'a rien cité (ex. FakeLLM), on renvoie tous les passages utilisés.
    used = cited_indices(answer, len(passages)) or list(range(1, len(passages) + 1))
    sources = [source(passages[i - 1]) for i in used]
    return {"answer": answer, "sources": sources, "found": True}
