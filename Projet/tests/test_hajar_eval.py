"""Tests de la piste Hajar : évaluation RAG et vérification des annotations du jeu de test."""

import csv

from evaluation.check_annotations import COLUMNS, check_file, reference_state, row_errors
from evaluation.eval_rag import evaluate
from src.assistant.llm import FakeLLM
from src.assistant.rag.answer import Passage, answer_question

# ---------- évaluation RAG ----------

QUESTIONS = [
    {"id": "q1", "question": "casque", "type": "in", "expected": [{"document": "a.pdf", "page": 2}]},
    {"id": "q2", "question": "gilet", "type": "in", "expected": [{"document": "b.pdf", "page": 5}]},
    {"id": "q3", "question": "couscous", "type": "out", "expected": []},
]
INDEX = {
    "casque": [Passage("x", "a.pdf", 2, 0.8), Passage("y", "b.pdf", 1, 0.7)],
    "gilet": [Passage("x", "a.pdf", 9, 0.6), Passage("y", "b.pdf", 5, 0.55)],
    "couscous": [Passage("z", "a.pdf", 1, 0.2)],
}


def retrieve(question, k):
    return INDEX[question][:k]


def test_rag_eval_retrieval_and_abstention():
    s = evaluate(QUESTIONS, retrieve, k=2, threshold=0.46)["summary"]
    assert s["hit@1"] == 0.5          # q1 au rang 1, q2 au rang 2
    assert s["hit@2"] == 1.0
    assert s["false_abstention_rate"] == 0.0
    assert s["false_acceptance_rate"] == 0.0


def test_rag_eval_detects_wrong_acceptance_and_abstention():
    s = evaluate(QUESTIONS, retrieve, k=2, threshold=0.65)["summary"]
    assert s["false_abstention_rate"] == 0.5   # q2 (0,6) passe sous le seuil
    s = evaluate(QUESTIONS, retrieve, k=2, threshold=0.1)["summary"]
    assert s["false_acceptance_rate"] == 1.0   # « couscous » accepté


def test_rag_eval_checks_citations_with_llm():
    answer = lambda q: answer_question(q, retriever=retrieve, llm=FakeLLM(reply="Réponse [1]."), k=2)  # noqa: E731
    s = evaluate(QUESTIONS, retrieve, k=2, threshold=0.46, answer=answer)["summary"]
    assert s["answers_citing_expected_page"] == 0.5   # q1 cite a.pdf p2 ; q2 cite a.pdf p9


# ---------- annotations du jeu de test ----------

def row(**kw):
    base = dict.fromkeys(COLUMNS, "")
    base.update(situation_id="hajar_001_p1", file="hajar_001.jpg", source_type="image",
                x1="10", y1="20", x2="200", y2="400", helmet="worn", vest="worn", consent="yes")
    base.update(kw)
    return base


def test_reference_state_depends_on_zone():
    r = row(helmet="absent", vest="worn")
    assert reference_state(r, ["helmet", "vest"]) == "non_compliant"
    assert reference_state(r, ["vest"]) == "compliant"
    assert reference_state(row(helmet="not_visible"), ["helmet", "vest"]) == "uncertain"
    assert reference_state(row(helmet="not_visible", vest="absent"), ["helmet", "vest"]) == "non_compliant"


def test_valid_image_and_video_rows():
    assert row_errors(row()) == []
    video = row(situation_id="hajar_002_p1", file="hajar_002.mp4", source_type="video",
                t_start_s="0", t_end_s="12.5", t_ref_s="4")
    assert row_errors(video) == []


def test_invalid_rows_are_reported():
    assert any("situation_id" in e for e in row_errors(row(situation_id="h1")))
    assert any("worn, absent" in e for e in row_errors(row(helmet="maybe")))
    assert any("consent" in e for e in row_errors(row(consent="")))
    assert any("boîte" in e for e in row_errors(row(x2="5")))
    assert any("vides pour une image" in e for e in row_errors(row(t_ref_s="3")))
    video = row(file="hajar_001.mp4", source_type="video", t_start_s="5", t_end_s="2", t_ref_s="3")
    assert any("t_start_s ≤ t_ref_s" in e for e in row_errors(video))


def test_check_file_counts_states_per_zone_and_duplicates(tmp_path):
    path = tmp_path / "annotations_hajar.csv"
    rows = [row(), row(situation_id="hajar_001_p2", helmet="absent"), row(situation_id="hajar_001_p3", vest="not_visible")]
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)
    errors, stats = check_file(path, zones={"chantier": ["helmet", "vest"], "entrepot": ["vest"]})
    assert errors == []
    assert stats["chantier"] == {"compliant": 1, "non_compliant": 1, "uncertain": 1}
    assert stats["entrepot"] == {"compliant": 2, "uncertain": 1}

    with path.open("a", newline="", encoding="utf-8") as f:
        csv.DictWriter(f, fieldnames=COLUMNS).writerow(row())
    errors, _ = check_file(path)
    assert any("en double" in e for e in errors)
