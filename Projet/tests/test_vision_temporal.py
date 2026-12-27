"""Tests de l'analyse temporelle, de la règle des images fixes et de la mémoire du tracker."""

from types import SimpleNamespace

from src.vision.compliance import Zone
from src.vision.temporal import TemporalAnalyzer, still_image_alerts
from src.vision.track_report import TrackReport
from src.vision.tracker import TRACK_MEMORY_S, PersonTracker
from tests.test_vision_detection import FakeModel, fake_result

CHANTIER = Zone("chantier", "Chantier", ("helmet", "vest"), 0.40, persistence_s=2.0, cooldown_s=60)
FPS = 5


def person(track_id=1, missing=(), uncertain=(), conf=0.8):
    required = ("helmet", "vest")
    state = "non_compliant" if missing else "uncertain" if uncertain else "compliant"
    return {
        "track_id": track_id, "bbox": [0, 0, 100, 300], "person_conf": conf, "state": state,
        "ppe_detected": [{"ppe": p, "conf": 0.9} for p in required if p not in missing and p not in uncertain],
        "ppe_missing": list(missing), "ppe_uncertain": list(uncertain), "reason": "",
    }


def run(analyzer, frames, start=0.0):
    """frames : liste de listes de personnes, une par frame à 5 img/s ; renvoie [(instant, alerte)]."""
    out = []
    for i, persons in enumerate(frames):
        t = start + i / FPS
        out += [(t, a) for a in analyzer.update(persons, t, frame_idx=i)]
    return out


def test_no_alert_before_persistence_then_exactly_one():
    alerts = run(TemporalAnalyzer(CHANTIER), [[person(missing=["helmet"])]] * (30 * FPS))
    assert len(alerts) == 1  # 30 s sans casque : une seule alerte
    t, a = alerts[0]
    assert 2.0 <= t < 2.5 and a["ppe"] == "helmet" and a["track_id"] == 1


def test_short_non_compliance_does_not_alert():
    frames = [[person(missing=["helmet"])]] * 7 + [[person()]] * 20  # 1,4 s seulement
    assert run(TemporalAnalyzer(CHANTIER), frames) == []


def test_flickering_detection_still_alerts():
    # Le casque est « vu » une frame sur dix (fausse détection) : l'absence reste persistante.
    frames = [[person() if i % 10 == 5 else person(missing=["helmet"])] for i in range(40)]
    assert len(run(TemporalAnalyzer(CHANTIER), frames)) == 1


def test_uncertain_frames_never_count_as_missing():
    frames = [[person(missing=["helmet"]) if i % 2 else person(uncertain=["helmet"])] for i in range(60)]
    assert run(TemporalAnalyzer(CHANTIER), frames) == []


def test_one_alert_per_person_and_per_ppe():
    frames = [[person(1, missing=["helmet", "vest"]), person(2, missing=["vest"])]] * (5 * FPS)
    alerts = run(TemporalAnalyzer(CHANTIER), frames)
    assert sorted((a["track_id"], a["ppe"]) for _, a in alerts) == [(1, "helmet"), (1, "vest"), (2, "vest")]


def test_new_alert_only_if_ppe_put_back_then_removed_after_cooldown():
    removed, worn = [person(missing=["helmet"])], [person()]
    # 0-10 s sans casque (alerte vers 2 s), 10-20 s casque remis, puis retiré de nouveau.
    frames = [removed] * (10 * FPS) + [worn] * (10 * FPS) + [removed] * (80 * FPS)
    times = [t for t, _ in run(TemporalAnalyzer(CHANTIER), frames)]
    assert len(times) == 2
    assert times[1] - times[0] >= CHANTIER.cooldown_s  # la 2e attend la fin du délai de 60 s


def test_hands_on_head_seen_as_helmet_for_a_few_seconds_do_not_realert():
    # Webcam du 27 décembre : des mains sur la tête prises pour un casque pendant 2 à 5 s.
    removed, hands = [person(missing=["helmet"])], [person()]
    frames = ([removed] * (10 * FPS) + [hands] * (5 * FPS) + [removed] * (70 * FPS)
              + [hands] * (3 * FPS) + [removed] * (70 * FPS))
    assert len(run(TemporalAnalyzer(CHANTIER), frames)) == 1


def test_alert_confidence_is_mean_person_confidence():
    frames = [[person(missing=["vest"], conf=0.6 + 0.1 * (i % 2))] for i in range(15)]
    [(_, a)] = run(TemporalAnalyzer(CHANTIER), frames)
    assert 0.6 <= a["confidence"] <= 0.7


def test_reset_forgets_alerts():
    analyzer = TemporalAnalyzer(CHANTIER)
    frames = [[person(missing=["helmet"])]] * (5 * FPS)
    assert len(run(analyzer, frames)) == 1
    analyzer.reset()
    assert len(run(analyzer, frames, start=100)) == 1


def test_still_image_alerts_when_clearly_visible():
    persons, alerts = still_image_alerts([person(missing=["helmet", "vest"], conf=0.85)], CHANTIER)
    assert persons[0]["state"] == "non_compliant"
    assert [a["ppe"] for a in alerts] == ["helmet", "vest"]


def test_still_image_low_confidence_becomes_uncertain_without_alert():
    persons, alerts = still_image_alerts([person(missing=["helmet"], conf=0.45)], CHANTIER)
    assert alerts == []
    assert persons[0]["state"] == "uncertain" and persons[0]["ppe_uncertain"] == ["helmet"]
    assert "image fixe" in persons[0]["reason"]


def test_track_report_distinguishes_switch_from_return():
    report = TrackReport()
    for t in range(0, 50):  # Person 1 de 0 à 4,9 s
        report.update([{"track_id": 1}], t / 10)
    report.update([{"track_id": 2}], 5.2)  # 0,3 s après : changement d'identifiant probable
    report.update([{"track_id": 2}], 6.0)
    report.update([{"track_id": 3}], 15.0)  # 9 s après : retour après sortie du champ
    kinds = {e["track_id"]: e["kind"] for e in report.events()}
    assert kinds == {2: "switch", 3: "new"}
    assert "1 changement(s)" in report.summary_lines()[-1]


def test_tracker_stitches_new_id_appearing_where_a_person_was_just_lost():
    # ByteTrack change d'identifiant (7 → 9) au même endroit : on garde « Person 1 ».
    model = FakeModel([
        fake_result([(0, [100, 100, 300, 500], 0.9)], ids=[7]),
        fake_result([(0, [110, 105, 310, 500], 0.9)], ids=[9]),     # 0,1 s plus tard, au même endroit
        fake_result([(0, [900, 100, 1100, 500], 0.9)], ids=[11]),   # loin : vraie nouvelle personne
    ])
    tracker = PersonTracker(model)
    assert tracker.update(None, 0.0)[0]["track_id"] == 1
    assert tracker.update(None, 0.1)[0]["track_id"] == 1
    assert tracker.update(None, 0.2)[0]["track_id"] == 2


def test_tracker_does_not_stitch_after_memory_or_to_a_visible_person():
    model = FakeModel([
        fake_result([(0, [100, 100, 300, 500], 0.9)], ids=[1]),
        fake_result([(0, [100, 100, 300, 500], 0.9)], ids=[2]),  # 10 s après : mémoire dépassée
        fake_result([(0, [100, 100, 300, 500], 0.9), (0, [120, 100, 320, 500], 0.8)], ids=[2, 3]),
    ])
    tracker = PersonTracker(model)
    tracker.update(None, 0.0)
    assert tracker.update(None, 10.0)[0]["track_id"] == 2
    # Person 2 est visible : la nouvelle piste voisine ne peut pas lui être recollée.
    assert [p["track_id"] for p in tracker.update(None, 10.1)] == [2, 3]


def test_tracker_never_shows_the_same_number_twice_when_an_old_track_comes_back():
    # Session webcam du 27 déc. : la piste 7 se perd, la piste 9 est recollée sur « Person 1 »,
    # puis ByteTrack retrouve la piste 7 → deux boîtes « Person 1 » sur la même image.
    model = FakeModel([
        fake_result([(0, [100, 100, 300, 500], 0.9)], ids=[7]),
        fake_result([(0, [110, 105, 310, 500], 0.9)], ids=[9]),                                  # recollée
        fake_result([(0, [110, 105, 310, 500], 0.9), (0, [500, 100, 700, 500], 0.5)], ids=[9, 7]),  # 7 revient
    ])
    tracker = PersonTracker(model)
    tracker.update(None, 0.0)
    assert tracker.update(None, 0.1)[0]["track_id"] == 1
    ids = [p["track_id"] for p in tracker.update(None, 0.2)]
    assert ids[0] == 1 and len(set(ids)) == 2   # la piste retrouvée prend un autre numéro


def test_tracker_ignores_part_of_body_box_and_keeps_the_number():
    # Boîtes relevées sur la webcam (27 décembre) : la personne très près de l'objectif, et une
    # deuxième boîte sur la moitié droite de son corps, de même hauteur, contenue dans la première.
    body, part = [94, 0, 640, 473], [415, 4, 638, 474]
    model = FakeModel([
        fake_result([(0, body, 0.9)], ids=[1]),
        fake_result([(0, body, 0.9), (0, part, 0.6)], ids=[1, 2]),
        fake_result([(0, part, 0.7)], ids=[2]),  # la vraie piste se perd, seul le morceau reste
    ])
    tracker = PersonTracker(model)
    assert [p["track_id"] for p in tracker.update(None, 0.0)] == [1]
    assert [p["track_id"] for p in tracker.update(None, 0.1)] == [1]   # pas de « Person 2 »
    assert [p["track_id"] for p in tracker.update(None, 0.2)] == [1]   # recollée : même numéro
    assert tracker.n_tracks == 1


def test_tracker_keeps_a_real_person_standing_behind():
    # Une personne au fond de la pièce, plus petite, dans le cadre de la personne au premier plan.
    model = FakeModel([fake_result([(0, [94, 0, 640, 473], 0.9), (0, [300, 120, 380, 330], 0.8)], ids=[1, 2])])
    assert [p["track_id"] for p in PersonTracker(model).update(None, 0.0)] == [1, 2]


def test_tracker_memory_is_converted_from_seconds_to_frames():
    model = FakeModel([fake_result([(0, [0, 0, 10, 10], 0.9)], ids=[1])] * 3)
    bytetrack = SimpleNamespace(reset=lambda: None, max_frames_lost=30)
    model.predictor = SimpleNamespace(trackers=[bytetrack])
    tracker = PersonTracker(model)
    for t in (0.0, 0.05, 0.10):  # 20 img/s
        tracker.update(None, t)
    assert round(tracker.fps) == 20
    assert bytetrack.max_frames_lost == round(TRACK_MEMORY_S * 20)  # 6 s = 120 frames
