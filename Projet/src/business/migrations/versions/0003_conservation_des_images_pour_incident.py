"""Conservation des images justificatives pour incident (ADR 025).

Ajoute à `alerts` le motif, l'auteur et la date de la mise sous conservation, ainsi que la date
de levée. Une image sous conservation est exclue de la purge, et la base refuse sa suppression.

Colonnes et clé étrangère générées avec `alembic revision --autogenerate` ; contraintes CHECK
ajoutées à la main (Alembic ne les compare pas).

Revision ID: 0003
Revises: 0002
Create Date: 2026-12-24
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "0003"
down_revision: str | Sequence[str] | None = "0002"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

CHECKS = {
    "hold_fields": "(evidence_hold_at IS NULL) = (evidence_hold_reason IS NULL) "
                   "AND (evidence_hold_at IS NULL) = (evidence_hold_by IS NULL)",
    "hold_reason": "evidence_hold_reason IS NULL OR char_length(btrim(evidence_hold_reason)) BETWEEN 1 AND 500",
    "hold_release": "evidence_hold_released_at IS NULL "
                    "OR (evidence_hold_at IS NOT NULL AND evidence_hold_released_at >= evidence_hold_at)",
    "no_delete_while_held": "evidence_deleted_at IS NULL OR evidence_hold_at IS NULL "
                            "OR evidence_hold_released_at IS NOT NULL",
}


def upgrade() -> None:
    op.add_column("alerts", sa.Column("evidence_hold_reason", sa.Text(), nullable=True))
    op.add_column("alerts", sa.Column("evidence_hold_by", sa.Integer(), nullable=True))
    op.add_column("alerts", sa.Column("evidence_hold_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("alerts", sa.Column("evidence_hold_released_at", sa.DateTime(timezone=True), nullable=True))
    op.create_foreign_key(op.f("fk_alerts_evidence_hold_by_users"), "alerts", "users", ["evidence_hold_by"], ["id"])
    for name, condition in CHECKS.items():
        op.create_check_constraint(op.f(f"ck_alerts_{name}"), "alerts", condition)


def downgrade() -> None:
    for name in CHECKS:
        op.drop_constraint(op.f(f"ck_alerts_{name}"), "alerts", type_="check")
    op.drop_constraint(op.f("fk_alerts_evidence_hold_by_users"), "alerts", type_="foreignkey")
    op.drop_column("alerts", "evidence_hold_released_at")
    op.drop_column("alerts", "evidence_hold_at")
    op.drop_column("alerts", "evidence_hold_by")
    op.drop_column("alerts", "evidence_hold_reason")
