"""Analyse temporelle : quand une non-conformité devient-elle une alerte ?

Vidéo et webcam (CDC §4) : une alerte n'est générée qu'en cas de non-conformité
PERSISTANTE, une seule fois par personne et par EPI.
- Persistance : sur les `persistence_s` dernières secondes, l'EPI est « manquant »
  dans au moins 80 % des frames analysées (une détection qui clignote ne l'empêche pas).
  Les frames « incertaines » ne comptent pas comme manquantes : dans le doute, pas d'alerte.
- Une seule fois : après une alerte, le couple (personne, EPI) n'alerte plus,
  sauf si l'EPI est remis (présent dans au moins 80 % des frames pendant REARM_S
  secondes), puis de nouveau retiré, et au plus tôt `cooldown_s` secondes après la
  précédente alerte. REARM_S est plus long que la persistance : sur la webcam, des
  mains posées sur la tête ont été prises pour un casque pendant 2 à 5 s, ce qui
  produisait une nouvelle alerte pour la même infraction.

Image fixe : pas de persistance possible, donc on exige une confiance plus élevée ;
sinon la personne est affichée « incertaine », sans alerte.

Les alertes produites ici sont des candidates ; `alerts.py` leur ajoutera
l'identifiant, la date et l'image justificative (contrat C2).
"""

from __future__ import annotations

import math
from collections import deque
from dataclasses import dataclass, field

from src.vision.compliance import Zone

MIN_MISSING_RATIO = 0.8        # part des frames de la fenêtre où l'EPI doit manquer
MIN_OBSERVATIONS = 3           # nombre minimal de frames dans la fenêtre
REARM_S = 10.0                 # durée pendant laquelle l'EPI doit être vu pour être considéré comme remis
STILL_IMAGE_CONF_MARGIN = 0.10  # image fixe : confiance de la personne ≥ seuil de zone + 0,10
FORGET_AFTER_S = 60.0          # oubli de l'historique d'une personne absente depuis 60 s


def ppe_status(person: dict, ppe: str) -> str:
    if ppe in person["ppe_missing"]:
        return "missing"
    if ppe in person["ppe_uncertain"]:
        return "uncertain"
    return "ok"


@dataclass
class PPEHistory:
    first_seen: float
    last_seen: float
    window: deque = field(default_factory=deque)  # (instant, statut, confiance de la personne)
    worn: deque = field(default_factory=deque)    # (instant, EPI vu ?) sur les REARM_S dernières secondes
    alerted: bool = False
    last_alert: float = -math.inf


class TemporalAnalyzer:
    """Une instance par session vidéo ou webcam."""

    def __init__(self, zone: Zone) -> None:
        self.zone = zone
        self.history: dict[tuple[int, str], PPEHistory] = {}

    def update(self, persons: list[dict], time_s: float, frame_idx: int = 0) -> list[dict]:
        """Ajoute les résultats d'une frame (sortie de `check_frame`) ; renvoie les nouvelles alertes."""
        z = self.zone
        min_obs = MIN_OBSERVATIONS if z.persistence_s > 0 else 1
        alerts = []
        for p in persons:
            for ppe in z.required_ppe:
                key = (p["track_id"], ppe)
                h = self.history.setdefault(key, PPEHistory(first_seen=time_s, last_seen=time_s))
                h.last_seen = time_s
                h.window.append((time_s, ppe_status(p, ppe), p["person_conf"]))
                while h.window and h.window[0][0] < time_s - z.persistence_s:
                    h.window.popleft()

                n = len(h.window)
                missing = [c for _, s, c in h.window if s == "missing"]
                enough = n >= min_obs and time_s - h.first_seen >= z.persistence_s

                if h.alerted:
                    h.worn.append((time_s, ppe_status(p, ppe) == "ok"))
                    while h.worn and h.worn[0][0] < time_s - REARM_S:
                        h.worn.popleft()
                    # la fenêtre doit couvrir (presque) toute la durée, pas seulement quelques frames
                    covered = len(h.worn) >= min_obs and time_s - h.worn[0][0] >= 0.9 * REARM_S
                    if covered and sum(w for _, w in h.worn) / len(h.worn) >= MIN_MISSING_RATIO:
                        h.alerted = False  # EPI remis de façon durable : une nouvelle absence pourra alerter
                        h.worn.clear()
                persistent = enough and len(missing) / n >= MIN_MISSING_RATIO
                if persistent and not h.alerted and time_s - h.last_alert >= z.cooldown_s:
                    h.alerted, h.last_alert = True, time_s
                    alerts.append(_candidate(p, ppe, sum(missing) / len(missing), time_s, frame_idx))
        self._forget(time_s)
        return alerts

    def reset(self) -> None:
        self.history.clear()

    def _forget(self, time_s: float) -> None:
        for key in [k for k, h in self.history.items() if time_s - h.last_seen > FORGET_AFTER_S]:
            del self.history[key]


def still_image_alerts(persons: list[dict], zone: Zone, frame_idx: int = 0) -> tuple[list[dict], list[dict]]:
    """Règle des images fixes : alerte si la non-conformité est clairement visible.

    Renvoie (résultats éventuellement corrigés, alertes). Une personne non conforme
    dont la confiance est insuffisante devient incertaine, sans alerte.
    """
    min_conf = zone.conf_threshold + STILL_IMAGE_CONF_MARGIN
    out, alerts = [], []
    for p in persons:
        if p["state"] == "non_compliant" and p["person_conf"] < min_conf:
            p = {
                **p,
                "state": "uncertain",
                "ppe_uncertain": p["ppe_uncertain"] + p["ppe_missing"],
                "ppe_missing": [],
                "reason": f"{p['reason']} ; image fixe : confiance trop faible pour alerter ({p['person_conf']:.2f})",
            }
        for ppe in p["ppe_missing"]:
            alerts.append(_candidate(p, ppe, p["person_conf"], 0.0, frame_idx))
        out.append(p)
    return out, alerts


def _candidate(person: dict, ppe: str, confidence: float, time_s: float, frame_idx: int) -> dict:
    return {
        "track_id": person["track_id"],
        "ppe": ppe,
        "confidence": round(confidence, 3),
        "video_time_s": round(time_s, 2),
        "frame_idx": frame_idx,
        "bbox": person["bbox"],
    }
