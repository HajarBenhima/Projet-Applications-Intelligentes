"""Évaluation du RAG sur `evaluation/rag_questions.jsonl`.

Types de questions :
- `in`   : la réponse est dans le corpus, à une des pages attendues (`expected`) ;
- `out`  : hors sujet, l'assistant doit s'abstenir ;
- `near` : vocabulaire proche (casque, EPI) mais réponse absente du corpus : abstention attendue.

Mesures :
- recherche : hit@1 et hit@k (une page attendue parmi les k premiers passages) ;
- abstention : questions `in` rejetées à tort, questions `out`/`near` acceptées à tort ;
- avec `--with-llm` : la réponse complète (C5) cite-t-elle au moins une page attendue ?
  et, pour les questions `out`/`near` acceptées par la recherche, le LLM s'abstient-il ?
  Les réponses sont gardées dans `evaluation/results/rag_eval_llm.json` pour relecture.

Usage :
    python evaluation/eval_rag.py [--k 4] [--with-llm]
"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from src.assistant.rag.answer import MIN_SIMILARITY, TOP_K, Passage, answer_question  # noqa: E402

QUESTIONS = Path("evaluation/rag_questions.jsonl")


def is_expected(doc: str, page: int, expected: list[dict]) -> bool:
    return any(e["document"] == doc and e["page"] == page for e in expected)


def evaluate(questions: list[dict], retrieve, k: int = TOP_K, threshold: float = MIN_SIMILARITY, answer=None) -> dict:
    """`retrieve(question, k) -> list[Passage]` ; `answer(question) -> dict C5` (facultatif)."""
    details, counts = [], {"in": 0, "out": 0, "near": 0}
    hit1 = hitk = false_abstain = false_accept = cited_ok = final_accept = 0
    for q in questions:
        passages: list[Passage] = retrieve(q["question"], k)
        top = max((p.similarity for p in passages), default=0.0)
        accepted = top >= threshold
        counts[q["type"]] += 1
        row = {"id": q["id"], "type": q["type"], "top_similarity": round(top, 3), "accepted": accepted}
        if q["type"] == "in":
            ranks = [i for i, p in enumerate(passages, start=1) if is_expected(p.document, p.page, q["expected"])]
            row["rank"] = ranks[0] if ranks else None
            hit1 += bool(ranks and ranks[0] == 1)
            hitk += bool(ranks)
            false_abstain += not accepted
            if answer is not None:
                res = answer(q["question"])
                ok = res["found"] and any(is_expected(s["document"], s["page"], q["expected"]) for s in res["sources"])
                row["cited_expected_page"] = ok
                row["answer"] = res["answer"]
                cited_ok += ok
        else:
            false_accept += accepted
            if answer is not None and accepted:
                res = answer(q["question"])
                row["answer"] = res["answer"]
                final_accept += res["found"]
        details.append(row)

    n_in, n_rej = counts["in"], counts["out"] + counts["near"]
    summary = {
        "k": k,
        "threshold": threshold,
        "n_questions": len(questions),
        "counts": counts,
        "hit@1": round(hit1 / n_in, 3) if n_in else None,
        f"hit@{k}": round(hitk / n_in, 3) if n_in else None,
        "false_abstention_rate": round(false_abstain / n_in, 3) if n_in else None,
        "false_acceptance_rate": round(false_accept / n_rej, 3) if n_rej else None,
    }
    if answer is not None and n_in:
        summary["answers_citing_expected_page"] = round(cited_ok / n_in, 3)
    if answer is not None and n_rej:
        # Après le LLM : questions hors corpus qui reçoivent quand même une réponse (found=True).
        summary["false_acceptance_rate_after_llm"] = round(final_accept / n_rej, 3)
    return {"summary": summary, "details": details}


def main() -> None:
    from src.assistant.rag.answer import chroma_retriever

    ap = argparse.ArgumentParser()
    ap.add_argument("--k", type=int, default=TOP_K)
    ap.add_argument("--with-llm", action="store_true", help="évalue aussi la réponse complète (citations)")
    args = ap.parse_args()

    questions = [json.loads(l) for l in QUESTIONS.read_text(encoding="utf-8").splitlines() if l.strip()]
    result = evaluate(questions, chroma_retriever, args.k, answer=answer_question if args.with_llm else None)
    out = Path("evaluation/results/rag_eval_llm.json" if args.with_llm else "evaluation/results/rag_eval.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(json.dumps(result["summary"], indent=2))
    for d in result["details"]:
        flag = ""
        if d["type"] == "in" and (d["rank"] is None or not d["accepted"]):
            flag = "  ← page attendue absente" if d["rank"] is None else "  ← abstention à tort"
        if d["type"] != "in" and d["accepted"]:
            flag = "  ← aurait dû s'abstenir"
        print(f"{d['id']} {d['type']:4} sim={d['top_similarity']:.3f} rang={d.get('rank', '-')}{flag}")


if __name__ == "__main__":
    main()
