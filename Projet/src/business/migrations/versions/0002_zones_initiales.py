"""Zones initiales : chantier et entrepot (reprises de config/zones_dev.yaml).

Critère du CDC : au moins deux zones aux règles différentes. Les valeurs sont écrites
ici (et non lues dans le YAML) pour que la migration donne toujours le même résultat.

Revision ID: 0002
Revises: 0001
Create Date: 2026-12-20
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision: str = "0002"
down_revision: str | Sequence[str] | None = "0001"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

zones = sa.table(
    "zones",
    sa.column("zone_id", sa.Text),
    sa.column("name", sa.Text),
    sa.column("required_ppe", postgresql.ARRAY(sa.Text)),
    sa.column("conf_threshold", sa.Double),
    sa.column("persistence_s", sa.Double),
    sa.column("cooldown_s", sa.Double),
)

INITIAL_ZONES = [
    {
        "zone_id": "chantier",
        "name": "Chantier - gros oeuvre",
        "required_ppe": ["helmet", "vest"],
        "conf_threshold": 0.40,
        "persistence_s": 2.0,
        "cooldown_s": 60.0,
    },
    {
        "zone_id": "entrepot",
        "name": "Entrepôt logistique",
        "required_ppe": ["vest"],
        "conf_threshold": 0.40,
        "persistence_s": 3.0,
        "cooldown_s": 120.0,
    },
]


def upgrade() -> None:
    op.bulk_insert(zones, INITIAL_ZONES)


def downgrade() -> None:
    # Ne supprime que les zones jamais utilisées : une zone qui a des sessions ou des
    # alertes est protégée par les clés étrangères (l'annulation échoue alors, volontairement).
    op.execute("DELETE FROM zones WHERE zone_id IN ('chantier', 'entrepot')")
