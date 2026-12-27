"""Tests de l'association EPI/personne et de la conformité, sur boîtes synthétiques."""

from pathlib import Path

import pytest

from src.vision.association import associate, model_scale, region_visibility
from src.vision.compliance import Zone, check_frame, load_zones

ZONES_FILE = Path(__file__).resolve().parents[1] / "config" / "zones_dev.yaml"

CHANTIER = Zone("chantier", "Chantier", ("helmet", "vest"), 0.40, 2.0, 60)
ENTREPOT = Zone("entrepot", "Entrepôt", ("vest",), 0.40, 3.0, 120)

# Personne debout : 100 px de large, 300 px de haut.
P1 = [100, 100, 200, 400]


def person(bbox, track_id=1, conf=0.9):
    return {"class": "person", "bbox": bbox, "conf": conf, "track_id": track_id}


def ppe(cls, bbox, conf=0.8):
    return {"class": cls, "bbox": bbox, "conf": conf}


def helmet_on(b, conf=0.8):
    x1, y1, x2, _ = b
    w = x2 - x1
    return ppe("helmet", [x1 + 0.3 * w, y1 - 10, x1 + 0.7 * w, y1 + 25], conf)


def vest_on(b, conf=0.8):
    x1, y1, x2, y2 = b
    h = y2 - y1
    return ppe("vest", [x1 + 10, y1 + 0.25 * h, x2 - 10, y1 + 0.6 * h], conf)


def test_fully_equipped_person_is_compliant():
    [r] = check_frame([person(P1)], [helmet_on(P1), vest_on(P1)], CHANTIER)
    assert r["state"] == "compliant"
    assert {d["ppe"] for d in r["ppe_detected"]} == {"helmet", "vest"}
    assert r["ppe_missing"] == [] and r["ppe_uncertain"] == []


def test_missing_helmet_with_visible_head_is_non_compliant():
    [r] = check_frame([person(P1)], [vest_on(P1)], CHANTIER)
    assert r["state"] == "non_compliant" and r["ppe_missing"] == ["helmet"]
    assert "casque absent" in r["reason"]


def test_helmet_held_at_feet_is_not_associated():
    [r] = check_frame([person(P1)], [ppe("helmet", [130, 370, 170, 400]), vest_on(P1)], CHANTIER)
    assert r["ppe_missing"] == ["helmet"]


def test_zone_rules_change_the_result():
    persons, dets = [person(P1)], [vest_on(P1)]
    assert check_frame(persons, dets, CHANTIER)[0]["state"] == "non_compliant"
    assert check_frame(persons, dets, ENTREPOT)[0]["state"] == "compliant"


def test_head_cut_by_image_border_is_uncertain():
    cut = [100, 0, 200, 300]
    assert region_visibility(cut) == {"head": False, "torso": True}
    [r] = check_frame([person(cut)], [vest_on(cut)], CHANTIER)
    assert r["state"] == "uncertain" and r["ppe_uncertain"] == ["helmet"]


def test_border_margin_is_measured_in_model_pixels():
    # 4K réduite à 640 px (scale 1/6) : 15 px du bord = 2,5 px pour le modèle → tête coupée
    near_top = [600, 15, 1800, 2100]
    assert region_visibility(near_top, scale=1 / 6)["head"] is False
    # même boîte plus bas : 120 px = 20 px pour le modèle → tête visible
    lower = [600, 120, 1800, 2100]
    assert region_visibility(lower, scale=1 / 6)["head"] is True


def test_too_small_person_is_uncertain():
    tiny = [10, 10, 25, 50]
    [r] = check_frame([person(tiny)], [], CHANTIER)
    assert r["state"] == "uncertain" and set(r["ppe_uncertain"]) == {"helmet", "vest"}


def test_small_person_in_large_image_is_uncertain_not_non_compliant():
    # Vue aérienne 2048 px réduite à 640 px pour le modèle : un ouvrier de 150 px n'en fait plus que 47.
    worker = [500, 500, 550, 650]
    scale = model_scale((1360, 2048, 3), 640)
    assert scale == 0.3125
    [r] = check_frame([person(worker)], [], CHANTIER, scale)
    assert r["state"] == "uncertain"
    assert "trop petite" in r["reason"]
    # La même personne sur une image déjà à la taille du modèle serait jugée.
    assert check_frame([person(worker)], [], CHANTIER, 1.0)[0]["state"] == "non_compliant"


def test_model_scale_never_enlarges():
    assert model_scale((480, 640, 3), 640) == 1.0
    assert model_scale((240, 320, 3), 640) == 1.0


def test_low_confidence_helmet_is_uncertain_not_missing():
    [r] = check_frame([person(P1)], [helmet_on(P1, conf=0.2), vest_on(P1)], CHANTIER)
    assert r["state"] == "uncertain" and r["ppe_uncertain"] == ["helmet"]
    assert "peu sûr" in r["reason"]


def test_low_confidence_person_is_never_non_compliant():
    [r] = check_frame([person(P1, conf=0.3)], [], CHANTIER)
    assert r["state"] == "uncertain"


def test_each_person_gets_their_own_ppe_side_by_side():
    p2 = [300, 100, 400, 400]
    out = check_frame(
        [person(P1, 1), person(p2, 2)], [helmet_on(P1), vest_on(P1), vest_on(p2)], CHANTIER
    )
    assert [r["state"] for r in out] == ["compliant", "non_compliant"]


def test_helmet_between_two_heads_is_ambiguous():
    p2 = [175, 100, 275, 400]  # recouvre P1 sur 25 % seulement : pas masquée
    helmet = ppe("helmet", [175, 95, 205, 125])
    [a, b] = associate([person(P1, 1), person(p2, 2)], [helmet])
    assert a.matches == {} and b.matches == {}
    assert "helmet" in a.ambiguous and "helmet" in b.ambiguous
    out = check_frame([person(P1, 1), person(p2, 2)], [helmet, vest_on(P1), vest_on(p2)], CHANTIER)
    assert all(r["state"] == "uncertain" for r in out)


def test_occluded_person_is_uncertain():
    behind = [120, 100, 220, 400]  # recouverte à 80 % par P1
    out = check_frame([person(P1, 1), person(behind, 2)], [helmet_on(P1), vest_on(P1)], CHANTIER)
    assert out[1]["state"] == "uncertain"
    assert "masquée" in out[1]["reason"]


def test_best_confidence_kept_when_two_helmets_match():
    pp = associate([person(P1)], [helmet_on(P1, 0.5), helmet_on(P1, 0.9)])[0]
    assert pp.matches["helmet"].conf == 0.9


def test_dev_zones_file_has_two_different_zones():
    zones = load_zones(ZONES_FILE)
    assert set(zones) == {"chantier", "entrepot"}
    assert zones["chantier"].required_ppe != zones["entrepot"].required_ppe


@pytest.mark.parametrize(
    "change",
    [{"required_ppe": ["gloves"]}, {"required_ppe": []}, {"conf_threshold": 1.5}, {"cooldown_s": -1}],
)
def test_invalid_zone_is_rejected(change):
    base = {"zone_id": "z", "name": "Z", "required_ppe": ["helmet"], "conf_threshold": 0.4,
            "persistence_s": 2, "cooldown_s": 60}
    with pytest.raises(ValueError):
        Zone.from_dict({**base, **change})
