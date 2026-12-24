"""Record risk, how each decision was reached, and which evaluation runs were a first contact

Revision ID: 0003
Revises: 0002
"""

import hashlib

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects.postgresql import JSONB

revision = "0003"
down_revision = "0002"

# The risk table as it was when this ran. Later changes to review_policy.yaml apply to new runs only.
HIGH = "'safety_incident', 'health_incident', 'medical_harm', 'consent_or_privacy', 'legal_threat'"
LOW = "'mild_complaint', 'praise', 'no_content'"
NEVER_READ = '[{"code": "not_checked", "message": "This edit was saved before the AI check covered edits"}]'


def upgrade() -> None:
    op.add_column("review_analyses", sa.Column("risk_level", sa.Text))
    op.add_column("review_analyses", sa.Column("trace", JSONB, nullable=False, server_default="{}"))
    op.create_check_constraint(
        op.f("ck_review_analyses_risk_level_valid"), "review_analyses", "risk_level IN ('high', 'medium', 'low')"
    )
    op.execute(f"""
        UPDATE review_analyses SET risk_level = CASE
            WHEN intents && ARRAY[{HIGH}] THEN 'high'
            WHEN intents <> '{{}}' AND intents <@ ARRAY[{LOW}] THEN 'low'
            ELSE 'medium' END
    """)

    op.add_column("eval_runs", sa.Column("stage", sa.Text), schema="eval")
    op.add_column("eval_runs", sa.Column("label_version", sa.Text), schema="eval")
    op.create_check_constraint(
        op.f("ck_eval_runs_stage_valid"), "eval_runs", "stage IN ('first_contact', 'regression')", schema="eval"
    )
    op.execute("UPDATE eval.eval_runs SET stage = 'regression' WHERE suite IN ('practice', 'challenge')")
    op.execute("""
        UPDATE eval.eval_runs SET stage = 'first_contact' WHERE id =
            (SELECT id FROM eval.eval_runs WHERE suite = 'challenge' ORDER BY created_at LIMIT 1)
    """)
    op.create_index(
        "uq_eval_runs_first_contact",
        "eval_runs",
        ["suite"],
        unique=True,
        schema="eval",
        postgresql_where=sa.text("stage = 'first_contact'"),
    )
    _version_the_labels()

    # Until now an edited text lost its reading for meaning and looked as if it had passed.
    op.execute(
        sa.text("""
        UPDATE work_item_versions AS version SET problems = version.problems || CAST(:never_read AS jsonb)
        FROM work_items AS item
        WHERE item.id = version.work_item_id AND item.type <> 'listing_fix' AND version.created_by IS NOT NULL
        """).bindparams(never_read=NEVER_READ)
    )


def _version_the_labels() -> None:
    """The labels each old run was scored against are still in its results."""
    connection = op.get_bind()
    results = connection.execute(
        sa.text("SELECT eval_run_id, item_id, expected FROM eval.eval_results WHERE expected IS NOT NULL")
    )
    labels: dict[object, list[tuple[str, str]]] = {}
    for run_id, item_id, expected in results:
        labels.setdefault(run_id, []).append((item_id, expected))
    for run_id, rows in labels.items():
        version = hashlib.sha256(repr(sorted(map(str, rows))).encode()).hexdigest()[:12]
        connection.execute(
            sa.text("UPDATE eval.eval_runs SET label_version = :version WHERE id = :id"),
            {"version": version, "id": run_id},
        )


def downgrade() -> None:
    op.drop_index("uq_eval_runs_first_contact", "eval_runs", schema="eval")
    op.drop_column("eval_runs", "label_version", schema="eval")
    op.drop_column("eval_runs", "stage", schema="eval")
    op.drop_column("review_analyses", "trace")
    op.drop_column("review_analyses", "risk_level")
