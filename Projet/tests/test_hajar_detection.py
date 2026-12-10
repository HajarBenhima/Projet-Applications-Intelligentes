"""Tests de la piste Hajar : format C1, calcul du mAP et préparation du dataset."""

from types import SimpleNamespace

import numpy as np
import pytest

from evaluation.eval_detection import average_precision, evaluate, iou_matrix, load_ground_truth
from training.baseline_predict import persons_to_c1, to_c1
from training.c1_format import c1_errors
from training.prepare_dataset import remap_label

# ---------- format C1 ----------

GOOD = [{"class": "person", "bbox": [10.0, 20.0, 110.0, 300.0], "conf": 0.9}]


def test_valid_c1_output_has_no_errors():
    assert c1_errors(GOOD, width=640, height=480) == []
    assert c1_errors([]) == []


@pytest.mark.parametrize("bad, message", [
    ({"class": "person", "bbox": [0, 0, 1, 1]}, "clés attendues"),
    ({"class": "Hardhat", "bbox": [0, 0, 1, 1], "conf": 0.5}, "classe inconnue"),
    ({"class": "vest", "bbox": [0, 0, 1, 1], "conf": 1.5}, "conf"),
    ({"class": "vest", "bbox": [0, 0, 1], "conf": 0.5}, "bbox doit être"),
    ({"class": "vest", "bbox": [50, 0, 10, 10], "conf": 0.5}, "x1 > x2"),
    ({"class": "vest", "bbox": [0, 0, 700, 10], "conf": 0.5}, "hors de l'image"),
])
def test_invalid_c1_outputs_are_reported(bad, message):
    errors = c1_errors([bad], width=640, height=480)
    assert errors and message in errors[0]


def test_c1_output_must_be_a_list():
    assert c1_errors({"class": "person"}) == ["la sortie doit être une liste"]


def fake_result(names, cls, boxes, confs):
    t = lambda v: SimpleNamespace(tolist=lambda: v)  # noqa: E731
    return SimpleNamespace(names=names, boxes=SimpleNamespace(cls=t(cls), xyxy=t(boxes), conf=t(confs)))


def test_baseline_converters_produce_c1():
    sv = fake_result({3: "Hardhat", 11: "Person", 12: "Safety Vest", 7: "NO-Hardhat"},
                     [3, 11, 12, 7], [[1, 2, 3, 4]] * 4, [0.9, 0.8, 0.7, 0.6])
    coco = fake_result({0: "person", 2: "car"}, [0, 2], [[5, 5, 50, 90], [0, 0, 9, 9]], [0.95, 0.9])

    ppe = to_c1(sv)
    persons = persons_to_c1(coco)
    assert [d["class"] for d in ppe] == ["helmet", "vest"]   # Person et NO-* de SafetyVision ignorés
    assert [d["class"] for d in persons] == ["person"]       # seule la classe COCO 0 est gardée
    assert c1_errors(ppe + persons) == []


# ---------- calcul du mAP ----------

def test_iou_matrix():
    a = np.array([[0, 0, 10, 10]])
    b = np.array([[0, 0, 10, 10], [5, 0, 15, 10], [20, 20, 30, 30]])
    assert iou_matrix(a, b)[0] == pytest.approx([1.0, 1 / 3, 0.0], abs=1e-6)


def test_perfect_predictions_give_map_1():
    gt = {"a.jpg": [{"class": c, "bbox": [0, 0, 100, 100]} for c in ("person", "helmet", "vest")]}
    preds = {"a.jpg": [{**d, "conf": 0.9} for d in gt["a.jpg"]]}
    res = evaluate(preds, gt)
    assert res["mAP50"] == 1.0 and res["mAP50_95"] == 1.0


def test_wrong_class_and_missing_predictions_lower_map():
    gt = {"a.jpg": [{"class": "person", "bbox": [0, 0, 100, 100]}, {"class": "vest", "bbox": [0, 0, 50, 50]}]}
    preds = {"a.jpg": [{"class": "helmet", "bbox": [0, 0, 100, 100], "conf": 0.9}]}
    res = evaluate(preds, gt)
    assert res["per_class"]["person"]["mAP50"] == 0.0
    assert res["per_class"]["vest"]["recall"] == 0.0


def test_half_recall_gives_ap_about_half():
    gt = {"a.jpg": [{"class": "person", "bbox": [0, 0, 10, 10]}, {"class": "person", "bbox": [50, 50, 60, 60]}]}
    preds = {"a.jpg": [{"class": "person", "bbox": [0, 0, 10, 10], "conf": 0.9}]}
    ap = evaluate(preds, gt)["per_class"]["person"]["mAP50"]
    assert ap == pytest.approx(51 / 101, abs=1e-3)   # précision 1 sur les 51 points de rappel ≤ 0,5


def test_average_precision_without_ground_truth_is_nan():
    assert np.isnan(average_precision(np.zeros((0, 10), dtype=bool), np.zeros(0), 0)).all()


def test_load_ground_truth_converts_yolo_to_pixels(tmp_path):
    label = tmp_path / "a.txt"
    label.write_text("2 0.5 0.5 0.2 0.4\n")
    assert load_ground_truth(label, 100, 50) == [{"class": "vest", "bbox": [40.0, 15.0, 60.0, 35.0]}]


# ---------- préparation du dataset ----------

def test_remap_label_keeps_only_person_helmet_vest():
    # source : 0 helmet, 2 vest, 5 Person, 6 no_helmet, 10 forklift
    text, counts = remap_label("0 .5 .5 .1 .1\n2 .5 .5 .1 .1\n5 .5 .5 .1 .1\n6 .5 .5 .1 .1\n10 .5 .5 .1 .1\n")
    assert text.splitlines() == ["1 .5 .5 .1 .1", "2 .5 .5 .1 .1", "0 .5 .5 .1 .1"]
    assert counts == {"helmet": 1, "vest": 1, "person": 1}


def test_remap_label_empty():
    assert remap_label("6 .5 .5 .1 .1\n") == ("", {})
