"""Tests de l'évaluation de la conformité (piste Hajar), sur annotations et prédictions fictives."""

import csv
import json

import pytest

from evaluation.check_annotations import COLUMNS
from evaluation.eval_compliance import (
    compare,
    evaluate,
    iou,
    load_annotations,
    match_track,
    predict_situation,
)
from evaluation.run_pipeline import annotated_files, media_path

CHANTIER = ["helmet", "vest"]
BOX = [100.0, 50.0, 200.0, 350.0]


def ann(sid, file, helmet, vest, source="image", t=("", "", ""), box=BOX):
    return {
        "situation_id": sid, "file": file, "source_type": source,
        "t_start_s": t[0], "t_end_s": t[1], "t_ref_s": t[2],
        "x1": str(box[0]), "y1": str(box[1]), "x2": str(box[2]), "y2": str(box[3]),
        "helmet": helmet, "vest": vest, "consent": "yes", "notes": "",
    }


def res(track_id, state, time_s=0.0, box=BOX, missing=()):
    return {"track_id": track_id, "state": state, "video_time_s": time_s, "bbox": list(box),
            "ppe_missing": list(missing), "ppe_uncertain": []}


def test_iou():
    assert iou([0, 0, 10, 10], [0, 0, 10, 10]) == 1.0
    assert iou([0, 0, 10, 10], [20, 20, 30, 30]) == 0.0
    assert iou([0, 0, 10, 10], [5, 0, 15, 10]) == pytest.approx(1 / 3)


def test_image_matching_picks_best_iou_and_rejects_far_boxes():
    other = [400, 50, 500, 350]
    results = [res(1, "compliant", box=other), res(2, "non_compliant")]
    assert match_track(ann("hajar_001_p1", "hajar_001.jpg", "absent", "worn"), results) == 2
    far = ann("hajar_001_p2", "hajar_001.jpg", "worn", "worn", box=[700, 50, 800, 350])
    assert match_track(far, results) is None


def test_video_uses_alert_in_interval_then_majority_state():
    row = ann("hajar_002_p1", "hajar_002.mp4", "absent", "worn", "video", ("0", "10", "2"))
    results = [res(1, "compliant", t) for t in (0.0, 0.2, 2.0, 4.0)] + [res(1, "non_compliant", 6.0, missing=["helmet"])]
    # Sans alerte : état le plus fréquent (conforme).
    assert predict_situation(row, {"results": results, "alerts": []})["state"] == "compliant"
    # Une alerte pendant l'intervalle suffit : non conforme, EPI signalé.
    alert = {"track_id": 1, "ppe": "helmet", "video_time_s": 7.5}
    pred = predict_situation(row, {"results": results, "alerts": [alert]})
    assert pred == {"state": "non_compliant", "flagged_ppe": ["helmet"], "track_id": 1}
    # Une alerte d'une autre personne ou hors de l'intervalle ne compte pas.
    late = {"track_id": 1, "ppe": "helmet", "video_time_s": 30.0}
    other = {"track_id": 2, "ppe": "helmet", "video_time_s": 5.0}
    assert predict_situation(row, {"results": results, "alerts": [late, other]})["state"] == "compliant"


def test_video_not_found_when_no_frame_near_reference_time():
    row = ann("hajar_003_p1", "hajar_003.mp4", "worn", "worn", "video", ("0", "20", "15"))
    assert match_track(row, [res(1, "compliant", 2.0)]) is None


def test_missing_file_or_person_is_missed():
    row = ann("hajar_004_p1", "hajar_004.jpg", "absent", "absent")
    assert predict_situation(row, None)["state"] == "missed"
    assert predict_situation(row, {"results": [], "alerts": []})["state"] == "missed"


def test_metrics_recall_precision_confusion():
    annotations = [
        ann("hajar_001_p1", "a.jpg", "absent", "worn"),       # NC → prédit NC (TP)
        ann("hajar_002_p1", "b.jpg", "worn", "absent"),       # NC → prédit incertain (FN)
        ann("hajar_003_p1", "c.jpg", "absent", "absent"),     # NC → manqué (FN)
        ann("hajar_004_p1", "d.jpg", "worn", "worn"),         # conforme → prédit NC (FP)
        ann("hajar_005_p1", "e.jpg", "worn", "worn"),         # conforme → conforme
        ann("hajar_006_p1", "f.jpg", "not_visible", "worn"),  # incertain → incertain
    ]
    predictions = {
        "a.jpg": {"results": [res(1, "non_compliant", missing=["helmet"])]},
        "b.jpg": {"results": [res(1, "uncertain")]},
        "d.jpg": {"results": [res(1, "non_compliant", missing=["vest"])]},
        "e.jpg": {"results": [res(1, "compliant")]},
        "f.jpg": {"results": [res(1, "uncertain")]},
    }
    s = evaluate(annotations, predictions, CHANTIER)["summary"]
    assert (s["tp"], s["fn"], s["fp"]) == (1, 2, 1)
    assert s["recall"] == 0.333 and s["precision"] == 0.5 and s["f1"] == 0.4
    assert s["reference"] == {"compliant": 2, "non_compliant": 3, "uncertain": 1}
    assert s["confusion"]["non_compliant"] == {"compliant": 0, "non_compliant": 1, "uncertain": 1, "missed": 1}
    assert s["uncertain_rate"] == 0.333 and s["missed_rate"] == 0.167
    # Casques absents : a (signalé) et c (manqué) ; gilets absents : b (non signalé) et c.
    assert s["ppe_recall"] == {"helmet": 0.5, "vest": 0.0}


def test_reference_depends_on_zone():
    annotations = [ann("hajar_001_p1", "a.jpg", "absent", "worn")]
    predictions = {"a.jpg": {"results": [res(1, "compliant")]}}
    assert evaluate(annotations, predictions, ["vest"])["summary"]["reference"]["compliant"] == 1
    assert evaluate(annotations, predictions, CHANTIER)["summary"]["reference"]["non_compliant"] == 1


def test_compare_checks_five_point_target():
    assert compare({"baseline": {"recall": 0.80}, "improved": {"recall": 0.86}})["target_met"] is True
    assert compare({"baseline": {"recall": 0.80}, "improved": {"recall": 0.83}})["target_met"] is False
    assert compare({"improved": {"recall": 0.9}}) is None


def write_csv(path, rows):
    with path.open("w", newline="", encoding="utf-8") as f:
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)


def test_load_annotations_validates_files(tmp_path):
    good = tmp_path / "annotations_hajar.csv"
    write_csv(good, [ann("hajar_001_p1", "hajar_001.jpg", "absent", "worn")])
    assert len(load_annotations([good])) == 1
    bad = tmp_path / "annotations_manal.csv"
    write_csv(bad, [ann("manal_001_p1", "manal_001.jpg", "porté", "worn")])
    with pytest.raises(ValueError):
        load_annotations([bad])


def test_run_pipeline_helpers(tmp_path):
    csv_path = tmp_path / "annotations_hajar.csv"
    write_csv(csv_path, [
        ann("hajar_001_p1", "hajar_001.jpg", "worn", "worn"),
        ann("hajar_001_p2", "hajar_001.jpg", "absent", "worn"),
        ann("hajar_002_p1", "hajar_002.mp4", "worn", "worn", "video", ("0", "5", "1")),
    ])
    assert annotated_files([csv_path]) == {"hajar_001.jpg": "image", "hajar_002.mp4": "video"}
    (tmp_path / "hajar").mkdir()
    (tmp_path / "hajar" / "hajar_001.jpg").write_bytes(b"")
    assert media_path(tmp_path, "hajar_001.jpg") == tmp_path / "hajar" / "hajar_001.jpg"
    assert media_path(tmp_path, "hajar_009.jpg") == tmp_path / "hajar_009.jpg"


def test_eval_cli_end_to_end(tmp_path, monkeypatch, capsys):
    import sys

    import evaluation.eval_compliance as ec

    csv_path = tmp_path / "annotations_hajar.csv"
    write_csv(csv_path, [ann("hajar_001_p1", "hajar_001.jpg", "absent", "worn")])
    preds = {}
    for name, state in (("baseline", "uncertain"), ("improved", "non_compliant")):
        p = tmp_path / f"{name}.json"
        p.write_text(json.dumps({"approach": name, "zone_id": "chantier",
                                 "files": {"hajar_001.jpg": {"results": [res(1, state)], "alerts": []}}}))
        preds[name] = p
    out = tmp_path / "out.json"
    monkeypatch.setattr(sys, "argv", ["eval_compliance.py", str(csv_path), "--pred", f"baseline={preds['baseline']}",
                                      "--pred", f"improved={preds['improved']}", "--out", str(out)])
    ec.main()
    report = json.loads(out.read_text())
    assert report["comparison"] == {"recall_gain": 1.0, "target": 0.05, "target_met": True}
    assert "atteint" in capsys.readouterr().out


def test_sh17_pre_annotation_rules():
    from evaluation.prepare_sh17_test import case_of, pre_annotate

    person = [0.3, 0.1, 0.6, 0.9]                       # personne vue en entier
    helmet = ("helmet", [0.40, 0.10, 0.50, 0.18])
    head = ("head", [0.40, 0.11, 0.50, 0.19])
    vest = ("safety-vest", [0.32, 0.30, 0.58, 0.55])
    low_helmet = ("helmet", [0.40, 0.80, 0.50, 0.88])  # casque tenu à la main, pas sur la tête
    assert pre_annotate(person, [helmet, vest]) == ("worn", "worn")
    assert pre_annotate(person, [head, vest]) == ("absent", "worn")
    assert pre_annotate(person, [head, low_helmet]) == ("absent", "absent")
    assert pre_annotate(person, []) == ("not_visible", "not_visible")
    assert pre_annotate([0.3, 0.1, 0.6, 0.5], [head]) == ("absent", "not_visible")  # buste seulement
    assert case_of("absent", "worn") == "no_helmet" and case_of("worn", "not_visible") == "uncertain"


def test_checker_public_source_rules():
    from evaluation.check_annotations import row_errors

    row = ann("sh17_001_p1", "sh17_001.jpg", "absent", "worn")
    row["consent"] = "public"
    assert row_errors(row) == []
    row["notes"] = "à vérifier ; cas proposé : no_helmet"
    assert any("vérifiée" in e for e in row_errors(row))
    member = ann("hajar_001_p1", "hajar_001.jpg", "worn", "worn")
    member["consent"] = "public"
    assert any("consent" in e for e in row_errors(member))


def test_review_notes_and_selection():
    from evaluation.review_annotations import apply_review, clean_notes, select

    notes = "à vérifier ; cas proposé : no_helmet ; 3 personnes sur l'image"
    assert clean_notes(notes, "hajar") == "cas proposé : no_helmet ; 3 personnes sur l'image ; relu : hajar"
    assert clean_notes("cas proposé : x ; relu : manal", "hajar") == "cas proposé : x ; relu : hajar"
    assert "boîte douteuse" in clean_notes(notes, None, doubtful=True)
    row = ann("sh17_001_p1", "sh17_001.jpg", "worn", "worn")
    out = apply_review({**row, "notes": notes}, "absent", "worn", "hajar")
    assert (out["helmet"], out["vest"]) == ("absent", "worn") and "à vérifier" not in out["notes"]
    rows = [{**row, "situation_id": f"sh17_00{i}_p1", "notes": "à vérifier" if i != 2 else "ok"} for i in (1, 2, 3)]
    assert select(rows, None, None, include_done=False) == [0, 2]
    assert select(rows, "sh17_002_p1", "sh17_003_p1", include_done=True) == [1, 2]


def test_review_loop_with_simulated_keys(tmp_path, monkeypatch):
    import cv2
    import numpy as np

    import evaluation.review_annotations as ra

    media = tmp_path / "sh17"
    media.mkdir()
    rows = []
    for i in (1, 2, 3):
        cv2.imwrite(str(media / f"sh17_00{i}.jpg"), np.zeros((400, 300, 3), np.uint8))
        r = ann(f"sh17_00{i}_p1", f"sh17_00{i}.jpg", "worn", "worn", box=[10, 10, 200, 380])
        r["consent"], r["notes"] = "public", "à vérifier ; cas proposé : compliant"
        rows.append(r)
    path = tmp_path / "annotations_sh17.csv"
    write_csv(path, rows)
    # 1re : casque absent, gilet gardé · 2e : boîte douteuse · 3e : casque n, puis retour, puis quitter.
    keys = iter([ord("a"), 13, ord("x"), ord("n"), ord("b"), ord("q")])
    monkeypatch.setattr(cv2, "imshow", lambda *a: None)
    monkeypatch.setattr(cv2, "namedWindow", lambda *a: None)
    monkeypatch.setattr(cv2, "destroyAllWindows", lambda: None)
    monkeypatch.setattr(cv2, "waitKey", lambda *a: next(keys, ord("q")))
    done = ra.review(path, tmp_path, "hajar", [0, 1, 2])
    out = ra.read_rows(path)
    assert done == 2
    assert (out[0]["helmet"], out[0]["vest"]) == ("absent", "worn") and out[0]["notes"].endswith("relu : hajar")
    assert (out[1]["helmet"], out[1]["vest"]) == ("not_visible", "not_visible") and "boîte douteuse" in out[1]["notes"]
    assert out[2]["notes"].startswith("à vérifier") and out[2]["helmet"] == "worn"  # quittée avant d'être enregistrée


def test_cross_check_blind_copy_and_agreement():
    from evaluation.cross_check import blind_copy, cohen_kappa, compare

    ref = [ann(f"sh17_00{i}_p1", f"sh17_00{i}.jpg", h, v)
           for i, (h, v) in enumerate([("worn", "worn"), ("absent", "worn"), ("worn", "absent"), ("absent", "absent")], 1)]
    for r in ref:
        r["notes"] = "relu : hajar ; casque de moto"
    blind = blind_copy(ref, 3, seed=1)
    assert len(blind) == 3 and all(b["helmet"] == "" and b["vest"] == "" and b["notes"] == "à vérifier" for b in blind)
    with pytest.raises(ValueError):
        compare(ref, blind, CHANTIER)
    second = [{**r, "notes": "relu : manal"} for r in ref]
    second[1] = {**second[1], "vest": "absent"}  # un désaccord sur le gilet
    res = compare(ref, second, CHANTIER)
    assert res["summary"]["helmet"] == {"agreement": 1.0, "kappa": 1.0}
    assert res["summary"]["vest"]["agreement"] == 0.75
    assert res["summary"]["reference_state"]["agreement"] == 1.0  # non conforme dans les deux cas
    assert res["disagreements"] == [{"situation_id": "sh17_002_p1", "vest": ["worn", "absent"]}]
    assert cohen_kappa(["a", "b"], ["a", "b"]) == 1.0


def test_review_blank_values_require_a_choice(tmp_path, monkeypatch):
    import cv2
    import numpy as np

    import evaluation.review_annotations as ra

    (tmp_path / "sh17").mkdir()
    cv2.imwrite(str(tmp_path / "sh17" / "sh17_001.jpg"), np.zeros((200, 200, 3), np.uint8))
    r = {**ann("sh17_001_p1", "sh17_001.jpg", "", "", box=[10, 10, 150, 190]), "consent": "public", "notes": "à vérifier"}
    path = tmp_path / "crosscheck_sh17.csv"
    write_csv(path, [r])
    keys = iter([13, ord("w"), 13, ord("a")])  # Entrée ignorée tant qu'aucune valeur n'est choisie
    for name in ("imshow", "namedWindow"):
        monkeypatch.setattr(cv2, name, lambda *a: None)
    monkeypatch.setattr(cv2, "destroyAllWindows", lambda: None)
    monkeypatch.setattr(cv2, "waitKey", lambda *a: next(keys, ord("q")))
    assert ra.review(path, tmp_path, "manal", [0]) == 1
    out = ra.read_rows(path)[0]
    assert (out["helmet"], out["vest"], out["notes"]) == ("worn", "absent", "relu : manal")
