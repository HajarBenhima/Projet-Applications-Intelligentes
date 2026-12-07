"""Tests du détecteur EPI et du pipeline par frame, sans charger de vrai modèle."""

from types import SimpleNamespace

import pytest

from src.vision.compliance import Zone
from src.vision.detector import PersonDetector
from src.vision.pipeline import FrameAnalyzer
from src.vision.ppe import PPEDetector, ppe_class_map
from tests.test_vision_detection import fake_result

# Extrait des classes de SafetyVision v2 (ids réels sans importance ici)
SAFETYVISION_NAMES = {0: "Gloves", 3: "Hardhat", 5: "NO-Hardhat", 11: "Person", 12: "Safety Vest", 13: "NO-Safety Vest"}
CHANTIER = Zone("chantier", "Chantier", ("helmet", "vest"), 0.40, 2.0, 60)


class FakeYOLO:
    def __init__(self, names, rows):
        self.names, self.rows, self.kwargs = names, rows, None

    def predict(self, image, **kwargs):
        self.kwargs = kwargs
        return [fake_result(self.rows)]


def test_backend_can_be_forced_to_pytorch(monkeypatch):
    from src.vision.detector import use_openvino

    monkeypatch.setenv("SAFETY_VISION_BACKEND", "pytorch")
    assert use_openvino() is False


def test_class_map_keeps_only_helmet_and_vest():
    assert ppe_class_map(SAFETYVISION_NAMES) == {3: "helmet", 12: "vest"}
    assert ppe_class_map({0: "person", 1: "helmet", 2: "vest"}) == {1: "helmet", 2: "vest"}  # modèle C1


def test_ppe_detector_outputs_c1_names():
    model = FakeYOLO(SAFETYVISION_NAMES, [(3, [10, 0, 30, 20], 0.7), (12, [5, 30, 40, 80], 0.6)])
    dets = PPEDetector(model).detect(None)
    assert [d["class"] for d in dets] == ["helmet", "vest"]
    assert sorted(model.kwargs["classes"]) == [3, 12]


def test_ppe_detector_rejects_model_without_vest():
    with pytest.raises(ValueError):
        PPEDetector(FakeYOLO({0: "Hardhat", 1: "Person"}, []))


def test_person_detector_ignores_ghost_persons_on_images():
    model = FakeYOLO({0: "person"}, [(0, [0, 0, 50, 150], 0.8), (0, [100, 0, 150, 150], 0.12)])
    assert len(PersonDetector(model).detect(None)) == 1


def test_frame_analyzer_chains_detection_association_and_compliance():
    persons = SimpleNamespace(update=lambda img, t=None: [
        {"class": "person", "bbox": [100, 100, 200, 400], "conf": 0.9, "track_id": 1}])
    ppe = SimpleNamespace(detect=lambda img: [{"class": "vest", "bbox": [110, 175, 190, 280], "conf": 0.8}])
    result = FrameAnalyzer(CHANTIER, person_source=persons, ppe_detector=ppe).analyze(None)
    assert result.persons[0]["state"] == "non_compliant"
    assert result.persons[0]["ppe_missing"] == ["helmet"]
    assert result.ppe[0]["class"] == "vest"
    assert result.person_detections[0]["conf"] == 0.9  # pour rejouer la conformité avec une autre zone
