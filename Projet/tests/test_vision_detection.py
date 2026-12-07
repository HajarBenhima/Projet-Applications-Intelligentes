"""Tests de la détection et du suivi des personnes, sans charger de vrai modèle."""

from types import SimpleNamespace

import cv2
import numpy as np

from src.vision.detector import PersonDetector, iter_frames, result_to_c1
from src.vision.draw import draw_persons
from src.vision.tracker import PersonTracker, person_label


class FakeBoxes:
    def __init__(self, rows, ids=None):
        # rows : (classe, [x1, y1, x2, y2], conf)
        self.cls = np.array([r[0] for r in rows], dtype=float)
        self.xyxy = np.array([r[1] for r in rows], dtype=float).reshape(-1, 4)
        self.conf = np.array([r[2] for r in rows], dtype=float)
        self.id = None if ids is None else np.array(ids, dtype=float)

    def __len__(self):
        return len(self.cls)


def fake_result(rows, ids=None):
    return SimpleNamespace(boxes=FakeBoxes(rows, ids))


class FakeModel:
    """Renvoie à chaque appel le résultat suivant de la liste."""

    def __init__(self, results):
        self.results = list(results)
        self.predictor = SimpleNamespace(trackers=[SimpleNamespace(reset=lambda: None)])

    def track(self, image, **kwargs):
        return [self.results.pop(0)]

    predict = track


def test_result_to_c1_keeps_only_persons():
    res = fake_result([(0, [10, 20, 110, 220.04], 0.9123), (2, [0, 0, 5, 5], 0.8)])
    assert result_to_c1(res) == [{"class": "person", "bbox": [10.0, 20.0, 110.0, 220.0], "conf": 0.912}]


def test_result_to_c1_empty_and_track_id():
    assert result_to_c1(fake_result([])) == []
    out = result_to_c1(fake_result([(0, [0, 0, 10, 10], 0.5)], ids=[7]))
    assert out[0]["track_id"] == 7


def test_tracker_renumbers_ids_in_order_of_appearance():
    model = FakeModel([
        fake_result([(0, [0, 0, 10, 10], 0.9), (0, [50, 0, 60, 10], 0.8)], ids=[7, 3]),
        fake_result([(0, [52, 0, 62, 10], 0.8), (0, [90, 0, 99, 10], 0.7)], ids=[3, 12]),
    ])
    tracker = PersonTracker(model)
    assert [p["track_id"] for p in tracker.update(None)] == [1, 2]
    assert [p["track_id"] for p in tracker.update(None)] == [2, 3]
    assert tracker.n_tracks == 3


def test_tracker_ignores_unconfirmed_detections():
    # ByteTrack n'a confirmé aucune piste : pas d'identifiant, donc rien n'est renvoyé.
    model = FakeModel([fake_result([(0, [0, 0, 10, 10], 0.9)], ids=None)])
    assert PersonTracker(model).update(None) == []


def test_tracker_reset_restarts_numbering():
    model = FakeModel([
        fake_result([(0, [0, 0, 10, 10], 0.9)], ids=[5]),
        fake_result([(0, [0, 0, 10, 10], 0.9)], ids=[9]),
    ])
    tracker = PersonTracker(model)
    tracker.update(None)
    tracker.reset()
    assert tracker.update(None)[0]["track_id"] == 1
    assert tracker.n_tracks == 1


def test_detector_numbers_persons_left_to_right():
    model = FakeModel([fake_result([(0, [300, 0, 350, 90], 0.9), (0, [20, 0, 80, 90], 0.6)])])
    persons = PersonDetector(model).detect(None)
    assert [(p["track_id"], p["bbox"][0]) for p in persons] == [(1, 20.0), (2, 300.0)]


def test_person_label():
    assert person_label(2) == "Person 2"


def make_video(path, n_frames=30, fps=25.0):
    writer = cv2.VideoWriter(str(path), cv2.VideoWriter_fourcc(*"MJPG"), fps, (64, 48))
    for i in range(n_frames):
        writer.write(np.full((48, 64, 3), i * 8, dtype=np.uint8))
    writer.release()


def test_iter_frames_samples_video_at_target_fps(tmp_path):
    video = tmp_path / "clip.avi"
    make_video(video)
    frames = list(iter_frames(str(video), target_fps=5))
    assert [f.idx for f in frames] == [0, 5, 10, 15, 20, 25]
    assert frames[1].time_s == 0.2
    assert len(list(iter_frames(str(video), target_fps=None))) == 30


def test_iter_frames_image(tmp_path):
    img = tmp_path / "photo.png"
    cv2.imwrite(str(img), np.zeros((10, 20, 3), dtype=np.uint8))
    frames = list(iter_frames(str(img)))
    assert len(frames) == 1 and frames[0].image.shape == (10, 20, 3)


def test_draw_persons_returns_annotated_copy():
    image = np.zeros((100, 100, 3), dtype=np.uint8)
    out = draw_persons(image, [{"bbox": [10, 30, 60, 90], "track_id": 1, "state": "non_compliant"}])
    assert image.sum() == 0 and out.sum() > 0
