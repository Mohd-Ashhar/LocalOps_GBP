"""Google's daily figures, and which saved AI answers quote a review from Google

Revision ID: 0011
Revises: 0010
"""

import sqlalchemy as sa
from alembic import op

revision = "0011"
down_revision = "0010"


def upgrade() -> None:
    op.create_table(
        "google_metrics",
        sa.Column("google_location_id", sa.Uuid(), nullable=False),
        sa.Column("day", sa.Date(), nullable=False),
        sa.Column("metric", sa.Text(), nullable=False),
        sa.Column("value", sa.BigInteger(), nullable=False),
        sa.Column("synced_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.ForeignKeyConstraint(
            ["google_location_id"],
            ["google_locations.id"],
            name=op.f("fk_google_metrics_google_location_id"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("google_location_id", "day", "metric", name=op.f("pk_google_metrics")),
    )
    op.add_column("analysis_cache", sa.Column("google_client_id", sa.Text(), nullable=True))
    op.create_foreign_key(
        op.f("fk_analysis_cache_google_client_id"),
        "analysis_cache",
        "clients",
        ["google_client_id"],
        ["client_id"],
    )


def downgrade() -> None:
    op.drop_column("analysis_cache", "google_client_id")
    op.drop_table("google_metrics")
