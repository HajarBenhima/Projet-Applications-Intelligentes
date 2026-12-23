"""Contrôle croisé des annotations (voir `docs/annotation_protocol.md` §7).

1. `prepare` tire au hasard des situations déjà annotées et écrit une copie **sans les valeurs**
   ni les notes, pour qu'une autre personne les annote à l'aveugle avec l'outil de relecture ;
2. `compare` mesure l'accord entre les deux annotations (pourcentage et kappa de Cohen, par EPI
   et sur l'état de référence) et liste les désaccords, à trancher à trois.

Usage :
    python evaluation/cross_check.py prepare evaluation/test_set/annotations_sh17.csv --n 10
    python evaluation/review_annotations.py evaluation/test_set/crosscheck_sh17.csv --reviewer manal
    python evaluation/cross_check.py compare evaluation/test_set/annotations_sh17.csv
"""

from __future__ import annotations

import argparse
import csv
import json
import random
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.check_annotations import COLUMNS, PPE, TO_CHECK, load_required_ppe, reference_state  # noqa: E402

RESULTS = Path("evaluation/results")


def crosscheck_path(annotations: Path) -> Path:
    """annotations_sh17.csv → crosscheck_sh17.csv (même dossier)."""
    return annotations.with_name(annotations.name.replace("annotations_", "crosscheck_"))


def read(path: Path) -> list[dict]:
    with path.open(newline="", encoding="utf-8") as f:
        return list(csv.DictReader(f))


def blind_copy(rows: list[dict], n: int, seed: int) -> list[dict]:
    """`n` situations tirées au hasard, valeurs et notes effacées (l'ordre est mélangé aussi)."""
    chosen = random.Random(seed).sample(rows, min(n, len(rows)))
    return [{**r, **{p: "" for p in PPE}, "notes": TO_CHECK} for r in chosen]


def cohen_kappa(a: list[str], b: list[str]) -> float | None:
    n = len(a)
    if n == 0:
        return None
    observed = sum(x == y for x, y in zip(a, b)) / n
    ca, cb = Counter(a), Counter(b)
    expected = sum(ca[k] * cb[k] for k in set(a) | set(b)) / (n * n)
    if expected == 1:
        return 1.0 if observed == 1 else 0.0
    return round((observed - expected) / (1 - expected), 3)


def compare(reference: list[dict], second: list[dict], required_ppe: list[str]) -> dict:
    by_id = {r["situation_id"]: r for r in reference}
    pending = [r["situation_id"] for r in second if TO_CHECK in r["notes"] or not all(r[p] for p in PPE)]
    if pending:
        raise ValueError(f"{len(pending)} situation(s) pas encore annotée(s) dans le contrôle croisé, ex. {pending[0]}")
    pairs = [(by_id[r["situation_id"]], r) for r in second]
    summary, disagreements = {"n": len(pairs)}, []
    for key in (*PPE, "reference_state"):
        if key == "reference_state":
            a = [reference_state(x, required_ppe) for x, _ in pairs]
            b = [reference_state(y, required_ppe) for _, y in pairs]
        else:
            a = [x[key] for x, _ in pairs]
            b = [y[key] for _, y in pairs]
        agree = sum(x == y for x, y in zip(a, b))
        summary[key] = {"agreement": round(agree / len(pairs), 3), "kappa": cohen_kappa(a, b)}
    for x, y in pairs:
        diff = {p: [x[p], y[p]] for p in PPE if x[p] != y[p]}
        if diff:
            disagreements.append({"situation_id": x["situation_id"], **diff})
    return {"summary": summary, "disagreements": disagreements}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("action", choices=("prepare", "compare"))
    ap.add_argument("annotations", type=Path, help="fichier d'annotations de référence (déjà relu)")
    ap.add_argument("--n", type=int, default=10)
    ap.add_argument("--seed", type=int, default=7)
    ap.add_argument("--zone", default="chantier")
    args = ap.parse_args()
    target = crosscheck_path(args.annotations)

    if args.action == "prepare":
        if target.exists():
            sys.exit(f"{target} existe déjà : ne pas refaire le tirage.")
        rows = read(args.annotations)
        if any(TO_CHECK in r["notes"] for r in rows):
            sys.exit("Le fichier de référence n'est pas entièrement relu.")
        with target.open("w", newline="", encoding="utf-8") as f:
            writer = csv.DictWriter(f, fieldnames=COLUMNS)
            writer.writeheader()
            writer.writerows(blind_copy(rows, args.n, args.seed))
        print(f"✅ {min(args.n, len(rows))} situations à annoter à l'aveugle → {target}")
        return

    result = compare(read(args.annotations), read(target), load_required_ppe()[args.zone])
    s = result["summary"]
    print(f"Contrôle croisé · {s['n']} situations · zone {args.zone}")
    for key, label in (("helmet", "casque"), ("vest", "gilet"), ("reference_state", "état de référence")):
        print(f"  {label:18} accord {s[key]['agreement']:.0%} · kappa {s[key]['kappa']}")
    for d in result["disagreements"]:
        detail = " · ".join(f"{p} : {v[0]} / {v[1]}" for p, v in d.items() if p != "situation_id")
        print(f"  ⚠️ {d['situation_id']} — {detail}")
    if not result["disagreements"]:
        print("  Aucun désaccord.")
    RESULTS.mkdir(parents=True, exist_ok=True)
    out = RESULTS / f"{target.stem}.json"
    out.write_text(json.dumps(result, indent=2, ensure_ascii=False))
    print(f"Résultats : {out}")


if __name__ == "__main__":
    main()
