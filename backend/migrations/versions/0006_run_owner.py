"""One worker owns a run, and a client has one active run at a time

Revision ID: 0006
Revises: 0005
"""

import sqlalchemy as sa
from alembic import op

revision = "0006"
down_revision = "0005"

ACTIVE = "status IN ('queued', 'running')"


def upgrade() -> None:
    op.add_column("workflow_runs", sa.Column("lease_owner", sa.Uuid))
    # The code already refused a second active run, so this should find nothing. It keeps the one furthest along.
    op.execute(f"""
        UPDATE workflow_runs SET status = 'cancelled', finished_at = now(), lease_until = NULL,
            error = 'Stopped, because another run for this client was active'
        WHERE id IN (SELECT id FROM (
            SELECT id, row_number() OVER (PARTITION BY client_id ORDER BY status DESC, created_at) AS place
            FROM workflow_runs WHERE {ACTIVE}) AS active WHERE place > 1)
    """)
    op.execute("""
        UPDATE workflow_steps SET status = 'cancelled' WHERE status IN ('pending', 'running')
            AND run_id IN (SELECT id FROM workflow_runs WHERE status = 'cancelled')
    """)
    op.create_index(
        "uq_workflow_runs_one_active", "workflow_runs", ["client_id"], unique=True, postgresql_where=sa.text(ACTIVE)
    )


def downgrade() -> None:
    op.drop_index("uq_workflow_runs_one_active", "workflow_runs")
    op.drop_column("workflow_runs", "lease_owner")
