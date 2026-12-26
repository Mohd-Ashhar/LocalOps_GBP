"""Requests that are really sent to Google

Revision ID: 0010
Revises: 0009
"""

import sqlalchemy as sa
from alembic import op

revision = "0010"
down_revision = "0009"

ITEMS = ["PENDING_REVIEW", "CLARIFICATION", "ESCALATED", "APPROVED", "REJECTED", "PUBLISHED_SIMULATED", "SUPERSEDED"]
NEW_ITEMS = ["PUBLISHING", "PUBLISHED", "PUBLISH_FAILED"]
JOBS = ["simulated", "waiting", "sending", "sent", "live", "refused", "failed", "unclear", "withdrawn"]
MOMENTS = ("next_try_at", "lease_until", "sent_at", "finished_at")


def _one_of(column: str, values: list[str]) -> str:
    return f"{column} IN ({', '.join(repr(value) for value in values)})"


def upgrade() -> None:
    op.drop_constraint(op.f("ck_work_items_status_valid"), "work_items", type_="check")
    op.create_check_constraint(op.f("ck_work_items_status_valid"), "work_items", _one_of("status", ITEMS + NEW_ITEMS))

    op.drop_constraint(op.f("uq_publish_jobs_work_item_id"), "publish_jobs", type_="unique")
    op.drop_constraint(op.f("ck_publish_jobs_simulated_only"), "publish_jobs", type_="check")
    op.alter_column("publish_jobs", "status", server_default=None)
    op.add_column("publish_jobs", sa.Column("mode", sa.Text(), nullable=False, server_default="simulated"))
    for name in ("replaces", "google_name", "problem"):
        op.add_column("publish_jobs", sa.Column(name, sa.Text()))
    op.add_column("publish_jobs", sa.Column("tries", sa.Integer(), nullable=False, server_default="0"))
    for name in MOMENTS:
        op.add_column("publish_jobs", sa.Column(name, sa.DateTime(timezone=True)))
    op.add_column("publish_jobs", sa.Column("lease_owner", sa.Uuid()))
    op.create_check_constraint(op.f("ck_publish_jobs_status_valid"), "publish_jobs", _one_of("status", JOBS))
    op.create_check_constraint(
        op.f("ck_publish_jobs_mode_valid"), "publish_jobs", "mode IN ('simulated', 'mock', 'live')"
    )
    op.create_check_constraint(
        op.f("ck_publish_jobs_simulated_is_never_sent"),
        "publish_jobs",
        "(mode = 'simulated') = (status = 'simulated')",
    )
    op.create_index(op.f("ix_publish_jobs_work_item_id"), "publish_jobs", ["work_item_id"])
    op.create_index(
        "uq_publish_jobs_one_at_a_time",
        "publish_jobs",
        ["work_item_id"],
        unique=True,
        postgresql_where=sa.text("status NOT IN ('refused', 'failed', 'unclear', 'withdrawn')"),
    )
    op.create_index(
        "ix_publish_jobs_due", "publish_jobs", ["next_try_at"], postgresql_where=sa.text("next_try_at IS NOT NULL")
    )

    op.create_table(
        "publish_attempts",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("job_id", sa.Uuid(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("step", sa.Text(), nullable=False),
        sa.Column("result", sa.Text(), nullable=False),
        sa.ForeignKeyConstraint(
            ["job_id"], ["publish_jobs.id"], name=op.f("fk_publish_attempts_job_id"), ondelete="CASCADE"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_publish_attempts")),
    )
    op.create_index(op.f("ix_publish_attempts_job_id"), "publish_attempts", ["job_id"])
    op.execute("""
        CREATE TRIGGER keep_history BEFORE UPDATE OR DELETE ON publish_attempts
        FOR EACH ROW EXECUTE FUNCTION refuse_to_change_history()
    """)


def downgrade() -> None:
    """Works only while nothing has been sent: what is on Google must not be forgotten here."""
    op.drop_table("publish_attempts")
    op.drop_index("ix_publish_jobs_due", table_name="publish_jobs")
    op.drop_index("uq_publish_jobs_one_at_a_time", table_name="publish_jobs")
    op.drop_index(op.f("ix_publish_jobs_work_item_id"), table_name="publish_jobs")
    for name in ("simulated_is_never_sent", "mode_valid", "status_valid"):
        op.drop_constraint(op.f(f"ck_publish_jobs_{name}"), "publish_jobs", type_="check")
    op.create_check_constraint(op.f("ck_publish_jobs_simulated_only"), "publish_jobs", "status = 'simulated'")
    op.create_unique_constraint(op.f("uq_publish_jobs_work_item_id"), "publish_jobs", ["work_item_id"])
    op.alter_column("publish_jobs", "status", server_default="simulated")
    for name in ("mode", "replaces", "google_name", "problem", "tries", *MOMENTS, "lease_owner"):
        op.drop_column("publish_jobs", name)
    op.drop_constraint(op.f("ck_work_items_status_valid"), "work_items", type_="check")
    op.create_check_constraint(op.f("ck_work_items_status_valid"), "work_items", _one_of("status", ITEMS))
