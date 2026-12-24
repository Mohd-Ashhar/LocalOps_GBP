"""Sessions that can be ended, and history that cannot be changed

Revision ID: 0007
Revises: 0006
"""

import sqlalchemy as sa
from alembic import op

revision = "0007"
down_revision = "0006"

HISTORY = ("work_item_versions", "work_item_events", "audit_events")


def upgrade() -> None:
    now = sa.text("now()")
    op.add_column(
        "sessions", sa.Column("last_seen_at", sa.DateTime(timezone=True), nullable=False, server_default=now)
    )
    op.add_column("sessions", sa.Column("revoked_at", sa.DateTime(timezone=True)))
    op.add_column("sessions", sa.Column("device_hash", sa.Text))

    # A later migration that must correct old rows has to switch these triggers off by name, in plain sight.
    op.execute("""
        CREATE FUNCTION refuse_to_change_history() RETURNS trigger LANGUAGE plpgsql AS $$
        BEGIN
            RAISE EXCEPTION 'Rows in % are history and cannot be changed', TG_TABLE_NAME
                USING ERRCODE = 'restrict_violation';
        END $$
    """)
    for table in HISTORY:
        op.execute(f"""
            CREATE TRIGGER keep_history BEFORE UPDATE OR DELETE ON {table}
            FOR EACH ROW EXECUTE FUNCTION refuse_to_change_history()
        """)


def downgrade() -> None:
    for table in HISTORY:
        op.execute(f"DROP TRIGGER keep_history ON {table}")
    op.execute("DROP FUNCTION refuse_to_change_history")
    for column in ("last_seen_at", "revoked_at", "device_hash"):
        op.drop_column("sessions", column)
