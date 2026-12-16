"""Tests de la réponse RAG citée (C5) et de la route FastAPI, sans modèle ni base."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

import src.assistant.rag.api as api
from src.assistant.llm import FakeLLM
from src.assistant.rag.answer import NOT_FOUND, Passage, answer_question, build_prompt, cited_indices

PASSAGES = [
    Passage("Hard hats must be worn where there is a risk of falling objects.", "HSE_L25.pdf", 23, 0.71),
    Passage("L'employeur fournit gratuitement les EPI.", "directive.pdf", 3, 0.55),
    Passage("Texte sans rapport.", "OSHA.pdf", 40, 0.30),
]


def retriever(question, k):
    return PASSAGES[:k]


def test_abstains_without_calling_llm_when_nothing_relevant():
    llm = FakeLLM()
    out = answer_question("Capitale du Japon ?", retriever=lambda q, k: [PASSAGES[2]], llm=llm)
    assert out == {"answer": NOT_FOUND, "sources": [], "found": False}
    assert llm.calls == []


def test_keeps_only_cited_sources():
    llm = FakeLLM(reply="Le casque est obligatoire en cas de chute d'objets [1].")
    out = answer_question("Quand porter un casque ?", retriever=retriever, llm=llm)
    assert out["found"] is True
    assert out["sources"] == [{"document": "HSE_L25.pdf", "page": 23, "excerpt": PASSAGES[0].text}]


def test_threshold_applies_to_the_question_not_to_each_passage():
    # Le reranker peut garder un passage moins proche : la question passe le seuil
    # grâce à son meilleur passage, et tous les passages retenus vont au LLM.
    llm = FakeLLM()
    answer_question("Quand porter un casque ?", retriever=retriever, llm=llm)
    assert "Texte sans rapport" in llm.calls[0]
    # Si le meilleur passage est sous le seuil, abstention.
    low = [Passage("a", "x.pdf", 1, 0.40), Passage("b", "y.pdf", 2, 0.30)]
    assert answer_question("?", retriever=lambda q, k: low, llm=llm)["found"] is False


def test_prompt_mentions_jurisdictions_covered():
    assert "Union européenne" in build_prompt("Q ?", PASSAGES[:1])


def test_returns_all_used_passages_when_llm_cites_nothing():
    out = answer_question("Qui paie les EPI ?", retriever=retriever, llm=FakeLLM())
    assert [s["page"] for s in out["sources"]] == [23, 3, 40]


def test_llm_abstention_is_propagated():
    out = answer_question("x", retriever=retriever, llm=FakeLLM(reply=f"« {NOT_FOUND} »"))
    assert out["found"] is False and out["sources"] == []


def test_cited_indices_ignores_out_of_range_and_duplicates():
    assert cited_indices("a [2] b [1] c [2] d [9]", 3) == [2, 1]


def test_prompt_contains_document_and_page():
    prompt = build_prompt("Q ?", PASSAGES[:1])
    assert "[1] (HSE_L25.pdf, page 23)" in prompt and "Question : Q ?" in prompt


def make_client(monkeypatch):
    monkeypatch.setattr(
        api, "answer_question", lambda q: answer_question(q, retriever=retriever, llm=FakeLLM(reply="Oui [2]."))
    )
    app = FastAPI()
    app.include_router(api.router)
    return TestClient(app)


def test_knowledge_endpoint_c5_format(monkeypatch):
    r = make_client(monkeypatch).post("/api/assistant/knowledge", json={"question": "Qui paie les EPI ?"})
    assert r.status_code == 200
    body = r.json()
    assert body["found"] is True
    assert body["sources"] == [{"document": "directive.pdf", "page": 3, "excerpt": PASSAGES[1].text}]


def test_knowledge_endpoint_rejects_blank_question(monkeypatch):
    r = make_client(monkeypatch).post("/api/assistant/knowledge", json={"question": "   "})
    assert r.status_code == 422
