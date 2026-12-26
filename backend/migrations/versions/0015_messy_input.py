"""Keep unusual words for the status of a location, the rows an import set aside, and which part asked a question

Revision ID: 0015
Revises: 0014
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0015"
down_revision = "0014"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_locations_status_valid"), "locations", type_="check")
    op.add_column(
        "ingest_runs",
        sa.Column("set_aside", postgresql.JSONB(), server_default=sa.text("'[]'::jsonb"), nullable=False),
    )
    op.add_column("advisories", sa.Column("part", sa.Text(), server_default="content", nullable=False))
    # Until now only the listing named the audit as the one that asked.
    op.execute(
        "UPDATE advisories SET part = 'listings' WHERE listing_id IS NOT NULL OR topic = 'Google profile not linked'"
    )
    op.alter_column("advisories", "part", server_default=None)


def downgrade() -> None:
    op.drop_column("advisories", "part")
    op.drop_column("ingest_runs", "set_aside")
    # Before 0015 a location was either open or closed. Only a clear "open" may count as open.
    op.execute("UPDATE locations SET status = 'closed' WHERE status <> 'open'")
    op.create_check_constraint(op.f("ck_locations_status_valid"), "locations", "status IN ('open', 'closed')")
