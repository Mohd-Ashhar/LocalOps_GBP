"""Let a later run close proposals that no longer apply

Revision ID: 0002
Revises: 0001
"""

from alembic import op

revision = "0002"
down_revision = "0001"

OLD = "'PENDING_REVIEW', 'CLARIFICATION', 'ESCALATED', 'APPROVED', 'REJECTED', 'PUBLISHED_SIMULATED'"


def _allow(values: str) -> None:
    op.drop_constraint(op.f("ck_work_items_status_valid"), "work_items", type_="check")
    op.create_check_constraint(op.f("ck_work_items_status_valid"), "work_items", f"status IN ({values})")


def upgrade() -> None:
    _allow(f"{OLD}, 'SUPERSEDED'")


def downgrade() -> None:
    _allow(OLD)
