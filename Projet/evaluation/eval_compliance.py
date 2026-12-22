"""Évaluation de la conformité au niveau de la personne (CDC §6).

Compare les sorties du pipeline (résultats et alertes C2, produits par
`evaluation/run_pipeline.py`) aux annotations du jeu de test
(`docs/annotation_protocol.md`), pour une zone donnée.

Pour chaque situation annotée :
1. on retrouve la personne dans les résultats : à l'instant `t_ref_s` (vidéo) ou dans l'image,
   le `track_id` dont la boîte a le meilleur IoU (≥ 0,5) avec la boîte annotée ;
   sinon la situation est **manquée** (`missed`) ;
2. on en déduit l'état prédit, avec la règle C2 du résumé de session :
   `non_compliant` si la personne a déclenché une alerte pendant l'intervalle annoté,
   sinon l'état le plus fréquent sur ses frames de l'intervalle (image : l'état de l'image) ;
3. on le compare à l'état de référence, calculé à partir des EPI annotés et des EPI
   obligatoires de la zone (même règle que le module de conformité).

Mesures (classe positive : non conforme) :
- **Recall** = TP / (TP + FN) — métrique principale. Une situation non conforme prédite
  `uncertain`, `compliant` ou manquée compte comme FN ;
- précision, F1 ;
- matrice de confusion référence × prédiction (avec la colonne `missed`) ;
- taux d'incertains (prédits `uncertain`), comptés à part comme le demande le CDC ;
- rappel par EPI : parmi les EPI obligatoires annotés `absent`, part signalée par le pipeline.

Usage :
    python evaluation/eval_compliance.py evaluation/test_set/annotations_*.csv \\
        --pred baseline=evaluation/results/predictions_baseline_chantier.json \\
        --pred improved=evaluation/results/predictions_improved_chantier.json \\
        --zone chantier
"""

from __future__ import annotations

import argparse
import csv
import json
import sys
from collections import Counter
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from evaluation.check_annotations import check_file, load_required_ppe, reference_state  # noqa: E402

STATES = ("compliant", "non_compliant", "uncertain")
PRED_STATES = (*STATES, "missed")
MATCH_IOU = 0.5
# Écart maximal entre `t_ref_s` et la frame analysée la plus proche (résultats gardés 5 fois par seconde).
TIME_TOLERANCE_S = 0.5
# Une alerte arrive après `persistence_s` : on accepte celles émises juste après la fin de l'intervalle.
ALERT_MARGIN_S = 1.0
RECALL_GAIN_TARGET = 0.05  # CDC : +5 points de recall par rapport à la baseline


def iou(a: list[float], b: list[float]) -> float:
    ix = max(0.0, min(a[2], b[2]) - max(a[0], b[0]))
    iy = max(0.0, min(a[3], b[3]) - max(a[1], b[1]))
    inter = ix * iy
    union = (a[2] - a[0]) * (a[3] - a[1]) + (b[2] - b[0]) * (b[3] - b[1]) - inter
    return inter / union if union > 0 else 0.0


def load_annotations(paths: list[Path]) -> list[dict]:
    """Lit et vérifie les CSV d'annotations ; s'arrête à la première erreur."""
    rows = []
    for path in paths:
        errors, _ = check_file(path)
        if errors:
            raise ValueError(f"{path} : {errors[0]} (lancer check_annotations.py pour la liste complète)")
        with path.open(newline="", encoding="utf-8") as f:
            rows += list(csv.DictReader(f))
    return rows


def annotated_box(row: dict) -> list[float]:
    return [float(row[k]) for k in ("x1", "y1", "x2", "y2")]


def match_track(row: dict, results: list[dict]) -> int | None:
    """`track_id` de la personne annotée, ou None si elle n'est pas retrouvée."""
    if not results:
        return None
    if row["source_type"] == "video":
        t_ref = float(row["t_ref_s"])
        nearest = min(abs(r["video_time_s"] - t_ref) for r in results)
        if nearest > TIME_TOLERANCE_S:
            return None
        candidates = [r for r in results if abs(abs(r["video_time_s"] - t_ref) - nearest) < 1e-6]
    else:
        candidates = results
    box = annotated_box(row)
    best = max(candidates, key=lambda r: iou(r["bbox"], box))
    return best["track_id"] if iou(best["bbox"], box) >= MATCH_IOU else None


def track_frames(row: dict, results: list[dict], track_id: int) -> list[dict]:
    frames = [r for r in results if r["track_id"] == track_id]
    if row["source_type"] == "video":
        t0, t1 = float(row["t_start_s"]), float(row["t_end_s"])
        frames = [r for r in frames if t0 <= r["video_time_s"] <= t1]
    return frames


def track_alerts(row: dict, alerts: list[dict], track_id: int) -> list[dict]:
    found = [a for a in alerts if a["track_id"] == track_id]
    if row["source_type"] == "video":
        t0, t1 = float(row["t_start_s"]), float(row["t_end_s"]) + ALERT_MARGIN_S
        found = [a for a in found if t0 <= a["video_time_s"] <= t1]
    return found


def predict_situation(row: dict, prediction: dict | None) -> dict:
    """État prédit et EPI signalés pour une situation : `{state, flagged_ppe, track_id}`."""
    if prediction is None:
        return {"state": "missed", "flagged_ppe": [], "track_id": None}
    results, alerts = prediction.get("results", []), prediction.get("alerts", [])
    track_id = match_track(row, results)
    if track_id is None:
        return {"state": "missed", "flagged_ppe": [], "track_id": None}
    frames = track_frames(row, results, track_id) or [
        r for r in results if r["track_id"] == track_id
    ]
    raised = track_alerts(row, alerts, track_id)
    if raised:
        state = "non_compliant"
        flagged = sorted({a["ppe"] for a in raised})
    else:
        state = Counter(r["state"] for r in frames).most_common(1)[0][0]
        # EPI signalé absent sur au moins la moitié des frames de l'intervalle.
        missing = Counter(p for r in frames for p in r.get("ppe_missing", []))
        flagged = sorted(p for p, n in missing.items() if n * 2 >= len(frames)) if state == "non_compliant" else []
    return {"state": state, "flagged_ppe": flagged, "track_id": track_id}


def ratio(num: int, den: int) -> float | None:
    return round(num / den, 3) if den else None


def evaluate(annotations: list[dict], predictions: dict[str, dict], required_ppe: list[str]) -> dict:
    """`predictions` : {nom de fichier: {"source_type", "results": [C2], "alerts": [C2]}}."""
    confusion = {ref: dict.fromkeys(PRED_STATES, 0) for ref in STATES}
    ppe_absent = Counter()
    ppe_flagged = Counter()
    details = []
    for row in annotations:
        ref = reference_state(row, required_ppe)
        pred = predict_situation(row, predictions.get(row["file"]))
        confusion[ref][pred["state"]] += 1
        for p in required_ppe:
            if row[p] == "absent":
                ppe_absent[p] += 1
                ppe_flagged[p] += p in pred["flagged_ppe"]
        details.append({"situation_id": row["situation_id"], "reference": ref, **pred})

    n = len(annotations)
    tp = confusion["non_compliant"]["non_compliant"]
    fn = sum(confusion["non_compliant"].values()) - tp
    fp = confusion["compliant"]["non_compliant"] + confusion["uncertain"]["non_compliant"]
    recall, precision = ratio(tp, tp + fn), ratio(tp, tp + fp)
    f1 = round(2 * recall * precision / (recall + precision), 3) if recall and precision else None
    n_uncertain = sum(confusion[ref]["uncertain"] for ref in STATES)
    n_missed = sum(confusion[ref]["missed"] for ref in STATES)
    summary = {
        "n_situations": n,
        "reference": {ref: sum(confusion[ref].values()) for ref in STATES},
        "recall": recall,
        "precision": precision,
        "f1": f1,
        "tp": tp, "fn": fn, "fp": fp,
        "uncertain_rate": ratio(n_uncertain, n),
        "missed_rate": ratio(n_missed, n),
        "ppe_recall": {p: ratio(ppe_flagged[p], ppe_absent[p]) for p in required_ppe},
        "confusion": confusion,
    }
    return {"summary": summary, "details": details}


def compare(summaries: dict[str, dict], baseline: str = "baseline", improved: str = "improved") -> dict | None:
    """Écart de recall entre l'approche améliorée et la baseline, et objectif du CDC."""
    if baseline not in summaries or improved not in summaries:
        return None
    rb, ri = summaries[baseline]["recall"], summaries[improved]["recall"]
    if rb is None or ri is None:
        return None
    gain = round(ri - rb, 3)
    return {"recall_gain": gain, "target": RECALL_GAIN_TARGET, "target_met": gain >= RECALL_GAIN_TARGET}


def fmt(v) -> str:
    return "—" if v is None else f"{v:.3f}"


def print_report(zone: str, results: dict[str, dict], comparison: dict | None) -> None:
    names = list(results)
    print(f"Zone {zone} · {results[names[0]]['summary']['n_situations']} situations · "
          f"référence {results[names[0]]['summary']['reference']}")
    print(f"\n{'':22}" + "".join(f"{n:>12}" for n in names))
    for key in ("recall", "precision", "f1", "uncertain_rate", "missed_rate"):
        print(f"{key:22}" + "".join(f"{fmt(results[n]['summary'][key]):>12}" for n in names))
    for p in results[names[0]]["summary"]["ppe_recall"]:
        print(f"{'recall ' + p:22}" + "".join(f"{fmt(results[n]['summary']['ppe_recall'][p]):>12}" for n in names))
    for n in names:
        print(f"\nMatrice ({n}) — lignes : référence, colonnes : prédiction")
        print(f"{'':16}" + "".join(f"{s:>15}" for s in PRED_STATES))
        for ref, row in results[n]["summary"]["confusion"].items():
            print(f"{ref:16}" + "".join(f"{row[s]:>15}" for s in PRED_STATES))
    if comparison:
        ok = "✅ atteint" if comparison["target_met"] else "❌ non atteint"
        print(f"\nGain de recall amélioré − baseline : {comparison['recall_gain']:+.3f} "
              f"(objectif +{comparison['target']:.2f}) {ok}")


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("annotations", type=Path, nargs="+", help="un ou plusieurs annotations_<membre>.csv")
    ap.add_argument("--pred", action="append", required=True, metavar="NOM=FICHIER",
                    help="prédictions d'une approche (run_pipeline.py), ex. improved=…json ; répétable")
    ap.add_argument("--zone", default="chantier")
    ap.add_argument("--out", type=Path, help="JSON de sortie (défaut : evaluation/results/compliance_<zone>.json)")
    args = ap.parse_args()

    zones = load_required_ppe()
    if args.zone not in zones:
        sys.exit(f"Zone inconnue : {args.zone} ({', '.join(zones)})")
    annotations = load_annotations(args.annotations)

    results = {}
    for spec in args.pred:
        name, _, path = spec.partition("=")
        if not path:
            sys.exit(f"--pred attend NOM=FICHIER, reçu : {spec}")
        predictions = json.loads(Path(path).read_text(encoding="utf-8"))
        if predictions.get("zone_id") not in (None, args.zone):
            sys.exit(f"{path} a été produit pour la zone {predictions['zone_id']}, pas {args.zone}")
        results[name] = evaluate(annotations, predictions["files"], zones[args.zone])

    comparison = compare({n: r["summary"] for n, r in results.items()})
    out = args.out or Path(f"evaluation/results/compliance_{args.zone}.json")
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(json.dumps({"zone": args.zone, "results": results, "comparison": comparison},
                              indent=2, ensure_ascii=False))
    print_report(args.zone, results, comparison)
    print(f"\nRésultats : {out}")


if __name__ == "__main__":
    main()
