"""Supprime les images justificatives plus anciennes que la durée de conservation (ADR 025).

Usage (depuis Projet/) :
    python -m src.business.purge_evidence

Durée : SAFETY_EVIDENCE_RETENTION_DAYS (défaut 365 jours). Les images mises sous conservation
pour incident ne sont jamais supprimées ; les alertes et leur historique sont toujours conservés.
À lancer à la main ou une fois par jour (Planificateur de tâches Windows, cron…).
"""

from __future__ import annotations

import sys

from sqlalchemy.orm import Session

from src.business.alerts import purge_evidence, retention_days
from src.business.db import get_engine


def main() -> int:
    days = retention_days()
    with Session(get_engine()) as db:
        count = purge_evidence(db, days=days)
    print(f"{count} image(s) justificative(s) supprimée(s) (conservation : {days} jours).")
    return 0


if __name__ == "__main__":
    sys.exit(main())
