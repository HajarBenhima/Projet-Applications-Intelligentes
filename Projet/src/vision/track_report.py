"""Stabilité du tracking : pour chaque nouvel identifiant, est-ce un retour ou un changement d'identifiant ?

Sans vérité terrain, on ne peut pas calculer IDF1 ou HOTA. On peut en revanche
classer chaque apparition d'un nouvel identifiant :
- « retour » : aucune personne n'était visible juste avant (ou l'écart dépasse la
  mémoire du tracker) → la personne est probablement sortie du champ ;
- « changement d'identifiant probable » : un autre identifiant a disparu moins de
  `SWITCH_GAP_S` secondes avant → la même personne a sans doute été renumérotée.
"""

from __future__ import annotations

from dataclasses import dataclass

SWITCH_GAP_S = 1.0


@dataclass
class Span:
    track_id: int
    first: float
    last: float


class TrackReport:
    def __init__(self) -> None:
        self.spans: dict[int, Span] = {}

    def update(self, persons: list[dict], time_s: float) -> None:
        for p in persons:
            span = self.spans.get(p["track_id"])
            if span is None:
                self.spans[p["track_id"]] = Span(p["track_id"], time_s, time_s)
            else:
                span.last = time_s

    def events(self) -> list[dict]:
        """Un événement par identifiant apparu après le premier."""
        spans = sorted(self.spans.values(), key=lambda s: s.first)
        out = []
        for i, s in enumerate(spans[1:], start=1):
            # identifiants déjà terminés au moment où celui-ci apparaît
            ended = [o for o in spans[:i] if o.last < s.first]
            visible = [o for o in spans[:i] if o.last >= s.first]
            prev = max(ended, key=lambda o: o.last) if ended else None
            gap = s.first - prev.last if prev else None
            switch = prev is not None and gap <= SWITCH_GAP_S
            out.append({
                "track_id": s.track_id,
                "first_s": round(s.first, 1),
                "previous_id": prev.track_id if prev else None,
                "gap_s": round(gap, 1) if gap is not None else None,
                "others_visible": [o.track_id for o in visible],
                "kind": "switch" if switch else "new",
            })
        return out

    def summary_lines(self) -> list[str]:
        lines = []
        for e in self.events():
            if e["kind"] == "switch":
                lines.append(f"  Person {e['track_id']} apparue à {e['first_s']} s : CHANGEMENT D'IDENTIFIANT probable "
                             f"(Person {e['previous_id']} perdue {e['gap_s']} s avant)")
            elif e["previous_id"] is None:
                lines.append(f"  Person {e['track_id']} apparue à {e['first_s']} s : nouvelle personne "
                             f"(déjà visibles : {e['others_visible']})")
            else:
                lines.append(f"  Person {e['track_id']} apparue à {e['first_s']} s : retour ou nouvelle personne "
                             f"(Person {e['previous_id']} perdue {e['gap_s']} s avant)")
        n_switch = sum(e["kind"] == "switch" for e in self.events())
        lines.append(f"  → {len(self.spans)} identifiant(s), dont {n_switch} changement(s) d'identifiant probable(s)")
        return lines
