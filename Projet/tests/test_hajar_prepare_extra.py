"""Ajout de RF100 au jeu d'entraînement (run v1) : classes, doublons, test intact."""

import json
import sys

from PIL import Image, ImageDraw

from training import prepare_extra as pe


def make_image(path, seed, size=(320, 240)):
    img = Image.new("RGB", size, (seed * 40 % 255, 90, 160))
    draw = ImageDraw.Draw(img)
    for i in range(6):
        x = (seed * 37 + i * 53) % size[0]
        draw.rectangle([x, i * 30, x + 40, i * 30 + 60], fill=(255, (seed * 70 + i * 30) % 255, 0))
    path.parent.mkdir(parents=True, exist_ok=True)
    img.save(path)
    return path


def test_remap_keeps_three_classes_and_drops_no_classes():
    text = "0 .5 .5 .1 .1\n1 .2 .2 .1 .1\n2 .3 .3 .2 .4\n3 .3 .5 .3 .8\n4 .6 .5 .2 .3\n"
    out, counts = pe.remap_label(text)
    assert out.splitlines() == ["1 .5 .5 .1 .1", "0 .3 .5 .3 .8", "2 .6 .5 .2 .3"]
    assert counts == {"helmet": 1, "person": 1, "vest": 1, "retirées": 2}


def test_dhash_finds_stretched_copy_but_not_other_image(tmp_path):
    a = make_image(tmp_path / "a.jpg", 1)
    stretched = tmp_path / "a_640.jpg"
    Image.open(a).resize((640, 640)).save(stretched)
    b = make_image(tmp_path / "b.jpg", 4)
    assert pe.is_near(pe.dhash(stretched), [pe.dhash(a)])
    assert not pe.is_near(pe.dhash(b), [pe.dhash(a)])


def test_main_adds_splits_skips_leaks_and_keeps_test(tmp_path, monkeypatch):
    src, dst, sh17 = tmp_path / "rf100", tmp_path / "ds", tmp_path / "sh17"
    make_image(dst / "images" / "test" / "t1.jpg", 9)
    make_image(sh17 / "sh17_001.jpg", 2)
    for split, seed in (("train", 1), ("test", 3), ("valid", 5)):
        make_image(src / split / "images" / f"{split}.jpg", seed)
        (src / split / "labels").mkdir(parents=True)
        (src / split / "labels" / f"{split}.txt").write_text("3 .5 .5 .3 .8\n2 .5 .5 .2 .3\n")
    # copie étirée d'une image SH17 : doit être écartée
    Image.open(sh17 / "sh17_001.jpg").resize((640, 640)).save(src / "train" / "images" / "leak.jpg")
    (src / "train" / "labels" / "leak.txt").write_text("3 .5 .5 .3 .8\n")
    make_image(src / "train" / "images" / "nolabel.jpg", 7)

    monkeypatch.setattr(sys, "argv", ["prepare_extra", str(src), str(dst), "--exclude", str(sh17), "--copy"])
    pe.main()

    summary = json.loads((dst / "extra_summary.json").read_text())
    assert summary["added"] == {"train": 2, "val": 1}
    assert summary["near_duplicates_dropped"] == 1
    assert summary["missing_label"] == 1
    assert sorted(p.name for p in (dst / "images" / "test").iterdir()) == ["t1.jpg"]
    assert (dst / "labels" / "val" / "rf100-valid.txt").read_text() == "0 .5 .5 .3 .8\n"


def test_known_sh17_duplicates_are_dropped_without_exclude(tmp_path, monkeypatch):
    src, dst = tmp_path / "rf100", tmp_path / "ds"
    make_image(dst / "images" / "test" / "t1.jpg", 9)
    (src / "train" / "labels").mkdir(parents=True)
    for stem, seed in (("ppe_0366_jpg.rf.abc", 1), ("ppe_0001_jpg.rf.def", 3)):
        make_image(src / "train" / "images" / f"{stem}.jpg", seed)
        (src / "train" / "labels" / f"{stem}.txt").write_text("3 .5 .5 .3 .8\n")
    monkeypatch.setattr(sys, "argv", ["prepare_extra", str(src), str(dst)])
    pe.main()
    summary = json.loads((dst / "extra_summary.json").read_text())
    assert summary["added"] == {"train": 1}
    assert summary["near_duplicates_dropped"] == 1
