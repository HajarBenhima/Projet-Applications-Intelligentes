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
