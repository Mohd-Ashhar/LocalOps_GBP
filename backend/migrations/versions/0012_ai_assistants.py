"""Access tokens for AI assistants, what they did, and what they ask a person to confirm

Revision ID: 0012
Revises: 0011
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0012"
down_revision = "0011"

NOW = sa.text("now()")


def _when(name: str, **more) -> sa.Column:
    return sa.Column(name, sa.DateTime(timezone=True), **more)


def _link(table: str, column: str, target: str, **more) -> sa.ForeignKeyConstraint:
    return sa.ForeignKeyConstraint([column], [f"{target}.id"], name=op.f(f"fk_{table}_{column}"), **more)


def upgrade() -> None:
    op.create_table(
        "access_tokens",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("token_hash", sa.Text(), nullable=False),
        sa.Column("client_ids", postgresql.ARRAY(sa.Text()), nullable=False),
        sa.Column("permissions", postgresql.ARRAY(sa.Text()), nullable=False),
        _when("created_at", server_default=NOW, nullable=False),
        _when("expires_at", nullable=False),
        _when("revoked_at"),
        _when("last_used_at"),
        _when("minute_from", server_default=NOW, nullable=False),
        sa.Column("calls", sa.Integer(), server_default=sa.text("0"), nullable=False),
        sa.CheckConstraint(
            "permissions <@ ARRAY['read', 'draft', 'decide']", name=op.f("ck_access_tokens_permissions_valid")
        ),
        sa.CheckConstraint("cardinality(client_ids) > 0", name=op.f("ck_access_tokens_for_a_client")),
        _link("access_tokens", "user_id", "users"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_access_tokens")),
        sa.UniqueConstraint("token_hash", name=op.f("uq_access_tokens_token_hash")),
    )
    op.create_index(op.f("ix_access_tokens_user_id"), "access_tokens", ["user_id"])

    op.create_table(
        "tool_calls",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        _when("created_at", server_default=NOW, nullable=False),
        sa.Column("token_id", sa.Uuid(), nullable=False),
        sa.Column("kind", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("about", postgresql.JSONB(), nullable=False),
        sa.Column("problem", sa.Text()),
        sa.Column("ms", sa.Integer(), nullable=False),
        _link("tool_calls", "token_id", "access_tokens"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_tool_calls")),
    )
    op.create_index(op.f("ix_tool_calls_token_id_created_at"), "tool_calls", ["token_id", "created_at"])
    op.execute("""
        CREATE TRIGGER keep_history BEFORE UPDATE OR DELETE ON tool_calls
        FOR EACH ROW EXECUTE FUNCTION refuse_to_change_history()
    """)

    op.create_table(
        "confirmations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("token_id", sa.Uuid(), nullable=False),
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("work_item_id", sa.Uuid(), nullable=False),
        sa.Column("version_no", sa.Integer(), nullable=False),
        sa.Column("action", sa.Text(), nullable=False),
        sa.Column("reason", sa.Text()),
        sa.Column("state", sa.Text(), server_default=sa.text("'waiting'"), nullable=False),
        _when("created_at", server_default=NOW, nullable=False),
        _when("expires_at", nullable=False),
        _when("decided_at"),
        sa.CheckConstraint(
            "state IN ('waiting', 'confirmed', 'declined')", name=op.f("ck_confirmations_state_valid")
        ),
        sa.CheckConstraint("action IN ('approve', 'reject', 'publish')", name=op.f("ck_confirmations_action_valid")),
        sa.CheckConstraint("(state = 'waiting') = (decided_at IS NULL)", name=op.f("ck_confirmations_decided_once")),
        _link("confirmations", "token_id", "access_tokens"),
        _link("confirmations", "user_id", "users"),
        _link("confirmations", "work_item_id", "work_items", ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_confirmations")),
    )
    op.create_index(op.f("ix_confirmations_user_id_created_at"), "confirmations", ["user_id", "created_at"])
    op.create_index(op.f("ix_confirmations_work_item_id"), "confirmations", ["work_item_id"])

    op.add_column("work_item_events", sa.Column("token_id", sa.Uuid()))
    op.create_foreign_key(
        op.f("fk_work_item_events_token_id"), "work_item_events", "access_tokens", ["token_id"], ["id"]
    )


def downgrade() -> None:
    op.drop_column("work_item_events", "token_id")
    for table in ("confirmations", "tool_calls", "access_tokens"):
        op.drop_table(table)
