"""Test de robustesse de la webcam : lumière, distance, mouvements, occultations, faux EPI.

Le CDC (§5, risques) attend, face à l'éclairage, aux mouvements et aux occultations, un état
« incertain » plutôt qu'une erreur. Le test se fait **sans EPI** : pour chaque condition,
« non conforme » est la bonne réponse, « incertain » un doute acceptable, et « conforme » une
**erreur** (non-conformité ratée, ce que le CDC veut éviter en priorité).

L'outil enchaîne les conditions. Pour chacune : aperçu de la webcam pour se mettre en place,
ESPACE pour lancer la mesure (30 s par défaut), S pour passer la condition, Q pour arrêter.
L'analyse est celle de l'application (mêmes modèles, suivi, règles et alertes), en local,
sans serveur ni base. Chaque condition repart de zéro (nouvelles pistes, nouvelles alertes).

Mesuré par condition : débit, part des images où une personne est trouvée, état de la
personne principale (la plus sûre de l'image), nombre de numéros différents, alertes et délai
de la première, motifs d'incertitude les plus fréquents.

Usage (depuis le dossier Projet/) :
    python tools/robustness_webcam.py                    # 9 conditions de 30 s, zone chantier
    python tools/robustness_webcam.py --seconds 20 --only reference sombre loin
Résultat : runs/robustness/<date>/rapport.json et 3 images annotées par condition
(non versionnées : on y voit les personnes filmées, avec leur accord).
"""

from __future__ import annotations

import argparse
import json
import re
import sys
import time
from collections import Counter
from datetime import datetime
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import cv2  # noqa: E402

from src.vision.compliance import ZONES_FILE, load_zones  # noqa: E402
from src.vision.detector import open_capture  # noqa: E402
from src.vision.draw import FONT, draw_persons, draw_ppe, draw_status  # noqa: E402
from src.vision.pipeline import FrameAnalyzer  # noqa: E402
from src.vision.session import VisionSession  # noqa: E402

OUT_DIR = Path("runs/robustness")
WINDOW = "Safety - test de robustesse"

CONDITIONS = [
    ("reference", "Reference : lumiere normale, assise face a la camera (~1 m)"),
    ("sombre", "Lumiere faible : eteins la lumiere de la piece (garde l'ecran allume)"),
    ("contre_jour", "Contre-jour : place-toi devant une fenetre ou une lampe allumee"),
    ("loin", "Loin : debout au fond de la piece, en entier dans l'image"),
    ("pres", "Tres pres : visage a ~40 cm de la camera"),
    ("mouvement", "Mouvements : marche de gauche a droite, tourne-toi, reste un peu de dos"),
    ("occultation", "Occultation : cache la moitie du corps (porte, chaise), puis le visage avec les mains"),
    ("faux_epi", "Faux EPI : casquette, bonnet ou capuche (ne doit PAS compter comme un casque)"),
    ("deux_personnes", "Deux personnes (avec son accord) : cote a cote, puis l'une derriere l'autre"),
]
# Seuils du verdict automatique (à relire avec les images annotées)
MAX_COMPLIANT_SHARE = 0.05   # au-delà : non-conformité ratée
MIN_FOUND_SHARE = 0.80       # en dessous : personne souvent perdue


def overlay(image, lines: list[str], color=(255, 255, 255)):
    """Consignes en bas de l'image, sur fond sombre."""
    h = image.shape[0]
    top = h - 24 * len(lines) - 8
    cv2.rectangle(image, (0, top), (image.shape[1], h), (30, 30, 30), -1)
    for i, text in enumerate(lines):
        cv2.putText(image, text, (10, top + 20 + 24 * i), FONT, 0.55, color, 1, cv2.LINE_AA)
    return image


def wait_ready(cap, index: int, total: int, text: str) -> str:
    """Aperçu sans analyse jusqu'à ESPACE (mesurer), S (passer) ou Q (arrêter)."""
    while True:
        ok, image = cap.read()
        if not ok:
            return "q"
        overlay(image, [f"Condition {index}/{total} : {text}",
                        "ESPACE : lancer la mesure   S : passer   Q : arreter"], (120, 230, 255))
        cv2.imshow(WINDOW, image)
        key = cv2.waitKey(1) & 0xFF
        if key in (ord(" "), ord("s"), ord("q")):
            return chr(key)


def measure(cap, zone, analyzer: FrameAnalyzer, key: str, text: str, seconds: float, out: Path,
            snapshots: bool) -> dict | None:
    analyzer.reset()
    session = VisionSession(zone, "webcam", analyzer=analyzer, evidence_dir=out / "evidence" / key)
    main_states: Counter = Counter()
    reasons: Counter = Counter()
    ids: set[int] = set()
    found = frames = 0
    alerts: list[dict] = []
    shots = {round(seconds * f, 1) for f in (0.25, 0.5, 0.75)} if snapshots else set()
    saved: list[str] = []
    t0 = time.monotonic()
    while (now := time.monotonic() - t0) < seconds:
        ok, image = cap.read()
        if not ok:
            break
        processed = session.process(image, now, frames)
        persons = processed.analysis.persons
        frames += 1
        if persons:
            found += 1
            main = max(persons, key=lambda p: p["person_conf"])
            main_states[main["state"]] += 1
            if main["state"] == "uncertain":  # motif sans le score, pour regrouper les mêmes causes
                reasons[re.sub(r" \(\d+[.,]\d+\)", "", main["reason"])] += 1
        ids.update(p["track_id"] for p in persons)
        alerts += processed.alerts

        shown = draw_ppe(draw_persons(image, persons), processed.analysis.ppe, zone.conf_threshold)
        draw_status(shown, f"Analyse en cours - {key} - {seconds - now:4.1f} s - {len(alerts)} alerte(s)")
        overlay(shown, [text, "Q : arreter la condition"])
        for s in sorted(shots):
            if now >= s:
                path = out / f"{key}_{len(saved) + 1}.jpg"
                cv2.imwrite(str(path), shown)
                saved.append(path.as_posix())
                shots.discard(s)
        cv2.imshow(WINDOW, shown)
        if cv2.waitKey(1) & 0xFF == ord("q"):
            break
    elapsed = time.monotonic() - t0
    if frames == 0:
        return None

    share = {s: round(main_states[s] / found, 3) if found else 0.0
             for s in ("non_compliant", "uncertain", "compliant")}
    found_share = round(found / frames, 3)
    if share["compliant"] > MAX_COMPLIANT_SHARE:
        verdict = "erreur : conforme a tort"
    elif found_share < MIN_FOUND_SHARE:
        verdict = "personne souvent perdue"
    else:
        verdict = "ok"
    return {
        "condition": key, "consigne": text, "duree_s": round(elapsed, 1), "images": frames,
        "debit_img_s": round(frames / elapsed, 1), "personne_trouvee": found_share,
        "etat_personne_principale": share, "numeros_differents": len(ids),
        "alertes": [{"track_id": a["track_id"], "ppe": a["ppe"], "t_s": a["video_time_s"]} for a in alerts],
        "premiere_alerte_s": min((a["video_time_s"] for a in alerts), default=None),
        "motifs_incertain": [m for m, _ in reasons.most_common(3)],
        "verdict": verdict, "images_annotees": saved,
    }


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--camera", type=int, default=0)
    ap.add_argument("--zone", default="chantier", help="zone_id de config/zones_dev.yaml")
    ap.add_argument("--seconds", type=float, default=30.0, help="durée de mesure par condition")
    ap.add_argument("--only", nargs="+", choices=[k for k, _ in CONDITIONS], help="ne faire que ces conditions")
    ap.add_argument("--no-snapshots", action="store_true", help="n'enregistrer aucune image")
    args = ap.parse_args()

    zone = load_zones(ZONES_FILE)[args.zone]
    conditions = [(k, t) for k, t in CONDITIONS if not args.only or k in args.only]
    out = OUT_DIR / f"{datetime.now():%Y%m%d_%H%M%S}"
    out.mkdir(parents=True, exist_ok=True)

    print(f"Zone « {zone.name} » : {', '.join(zone.required_ppe)} · {len(conditions)} condition(s) "
          f"de {args.seconds:.0f} s · préparation des modèles…")
    analyzer = FrameAnalyzer(zone, image_mode=False)
    analyzer.warmup()
    cap = open_capture(args.camera)
    if not cap.isOpened():
        sys.exit("Webcam introuvable")

    rows = []
    try:
        for i, (key, text) in enumerate(conditions, 1):
            choice = wait_ready(cap, i, len(conditions), text)
            if choice == "q":
                break
            if choice == "s":
                print(f"  {key} : passée")
                continue
            row = measure(cap, zone, analyzer, key, text, args.seconds, out, not args.no_snapshots)
            if row:
                rows.append(row)
                st = row["etat_personne_principale"]
                print(f"  {key:<15} {row['debit_img_s']:>5} img/s · trouvée {row['personne_trouvee']:.0%} · "
                      f"non conforme {st['non_compliant']:.0%} · incertain {st['uncertain']:.0%} · "
                      f"conforme {st['compliant']:.0%} · {row['numeros_differents']} numéro(s) · "
                      f"{len(row['alertes'])} alerte(s) · {row['verdict']}")
    finally:
        cap.release()
        cv2.destroyAllWindows()

    report = {"date": datetime.now().isoformat(timespec="seconds"), "zone": args.zone,
              "secondes_par_condition": args.seconds, "conditions": rows}
    (out / "rapport.json").write_text(json.dumps(report, indent=2, ensure_ascii=False), encoding="utf-8")
    print(f"Rapport : {out / 'rapport.json'}")


if __name__ == "__main__":
    main()
