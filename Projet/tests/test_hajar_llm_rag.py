"""Tests de la piste Hajar : interface LLM (C7) et ingestion RAG."""

import fitz
import pytest

from src.assistant.llm import FakeLLM, get_llm
from src.assistant.rag.ingest import chunk_pdf, clean_text, split_text


def test_fake_llm_is_deterministic_and_records_calls():
    llm = FakeLLM()
    a = llm.generate("Quels EPI sont obligatoires ?")
    b = llm.generate("Quels EPI sont obligatoires ?")
    assert a == b and a.startswith("[FakeLLM]")
    assert len(llm.calls) == 2


def test_fake_llm_fixed_reply():
    assert FakeLLM(reply="ok").generate("x") == "ok"


def test_get_llm_defaults_to_fake(monkeypatch):
    monkeypatch.delenv("SAFETY_LLM", raising=False)
    assert isinstance(get_llm(), FakeLLM)


def test_clean_text_joins_hyphenated_words_and_lines():
    assert clean_text("sécu-\nrité au\ntravail") == "sécurité au travail"


def test_split_text_overlap_and_coverage():
    text = " ".join(f"Phrase numéro {i} sur le port du casque." for i in range(200))
    chunks = split_text(text, size=500, overlap=100)
    assert len(chunks) > 1
    assert all(len(c) <= 500 for c in chunks)
    assert chunks[0][:30] == text[:30]
    assert text.rstrip()[-20:] in chunks[-1]


def test_split_text_keeps_short_page():
    assert split_text("Casque obligatoire.") == ["Casque obligatoire."]


def test_split_text_rejects_bad_overlap():
    with pytest.raises(ValueError):
        split_text("abc", size=100, overlap=100)


def test_chunk_pdf_keeps_page_numbers(tmp_path):
    pdf = tmp_path / "guide.pdf"
    doc = fitz.open()
    for n in (1, 2):
        page = doc.new_page()
        page.insert_text((72, 72), f"Page {n} : le port du gilet haute visibilite est obligatoire sur le chantier.")
    doc.save(pdf)

    chunks = chunk_pdf(pdf)
    assert {c.page for c in chunks} == {1, 2}
    assert all(c.document == "guide.pdf" for c in chunks)
    assert "Page 2" in next(c.text for c in chunks if c.page == 2)


def test_get_llm_ollama_and_unknown(monkeypatch):
    from src.assistant.llm import OllamaLLM

    monkeypatch.setenv("SAFETY_LLM", "ollama")
    assert isinstance(get_llm(), OllamaLLM)
    monkeypatch.setenv("SAFETY_LLM", "inconnu")
    with pytest.raises(ValueError):
        get_llm()


def test_ollama_unreachable_raises_llm_unavailable():
    from src.assistant.llm import LLMUnavailable, OllamaLLM

    llm = OllamaLLM(host="http://127.0.0.1:9", timeout=2)
    with pytest.raises(LLMUnavailable):
        llm.generate("bonjour")


def test_ollama_sends_chat_request_and_reads_reply(monkeypatch):
    import json

    import src.assistant.llm as llm_mod

    sent = {}

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, *a):
            return False

        def read(self, *a):
            return json.dumps({"message": {"content": "Le casque est obligatoire [1]."}}).encode()

    def fake_urlopen(request, timeout):
        sent["url"] = request.full_url
        sent["body"] = json.loads(request.data)
        return Response()

    monkeypatch.setattr(llm_mod.urllib.request, "urlopen", fake_urlopen)
    reply = llm_mod.OllamaLLM(model="m", host="http://h:1/").generate("question")
    assert reply == "Le casque est obligatoire [1]."
    assert sent["url"] == "http://h:1/api/chat"
    assert sent["body"]["model"] == "m" and sent["body"]["stream"] is False
    assert sent["body"]["options"]["temperature"] == 0
    assert sent["body"]["messages"] == [{"role": "user", "content": "question"}]
