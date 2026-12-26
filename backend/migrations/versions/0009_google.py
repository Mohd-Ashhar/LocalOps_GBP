"""Connections to Google, and what was read from there

Revision ID: 0009
Revises: 0008
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "0009"
down_revision = "0008"

ISSUES = [
    *("missing_listing", "duplicate_listing", "closed_still_listed", "shown_as_closed", "uncertain_match"),
    *("name_mismatch", "address_mismatch", "phone_mismatch", "website_mismatch", "hours_mismatch"),
    *("category_mismatch", "missing_holiday_hours", "holiday_hours_mismatch", "unverified", "stale_photos"),
]


def _one_of(issues: list[str]) -> str:
    return f"issue_type IN ({', '.join(repr(issue) for issue in issues)})"


def upgrade() -> None:
    op.create_table(
        "google_connections",
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("state", sa.Text(), nullable=False),
        sa.Column("tokens", sa.Text(), nullable=False),
        sa.Column("access_ends_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("connected_by", sa.Uuid(), nullable=False),
        sa.Column("connected_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.Column("publishing_agreed_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("publishing_agreed_by", sa.Uuid(), nullable=True),
        sa.Column("publishing_note", sa.Text(), nullable=True),
        sa.CheckConstraint("mode IN ('mock', 'live')", name=op.f("ck_google_connections_mode_valid")),
        sa.CheckConstraint(
            "state IN ('connected', 'needs_reconnect')", name=op.f("ck_google_connections_state_valid")
        ),
        sa.ForeignKeyConstraint(["client_id"], ["clients.client_id"], name=op.f("fk_google_connections_client_id")),
        sa.ForeignKeyConstraint(["connected_by"], ["users.id"], name=op.f("fk_google_connections_connected_by")),
        sa.ForeignKeyConstraint(
            ["publishing_agreed_by"], ["users.id"], name=op.f("fk_google_connections_publishing_agreed_by")
        ),
        sa.PrimaryKeyConstraint("client_id", name=op.f("pk_google_connections")),
    )
    op.create_table(
        "google_calls",
        sa.Column("id", sa.BigInteger(), sa.Identity(always=False), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=True),
        sa.Column("run_id", sa.Uuid(), nullable=True),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("operation", sa.Text(), nullable=False),
        sa.Column("attempt", sa.Integer(), nullable=False),
        sa.Column("ms", sa.Integer(), nullable=False),
        sa.Column("status", sa.Integer(), nullable=True),
        sa.Column("trouble", sa.Text(), nullable=True),
        sa.ForeignKeyConstraint(
            ["run_id"], ["workflow_runs.id"], name=op.f("fk_google_calls_run_id"), ondelete="SET NULL"
        ),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_google_calls")),
    )
    op.create_index(
        op.f("ix_google_calls_client_id_created_at"), "google_calls", ["client_id", "created_at"], unique=False
    )
    op.create_table(
        "google_locations",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("account", sa.Text(), nullable=False),
        sa.Column("name", sa.Text(), nullable=False),
        sa.Column("title", sa.Text(), nullable=False),
        sa.Column("location_id", sa.Text(), nullable=True),
        sa.Column("mapping", sa.Text(), nullable=False),
        sa.Column("match", postgresql.JSONB(astext_type=sa.Text()), nullable=False),
        sa.Column("decided_by", sa.Uuid(), nullable=True),
        sa.Column("decided_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("first_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("last_seen_at", sa.DateTime(timezone=True), server_default=sa.text("now()"), nullable=False),
        sa.Column("gone_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("details", postgresql.JSONB(none_as_null=True, astext_type=sa.Text()), nullable=True),
        sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True),
        sa.Column("problem", sa.Text(), nullable=True),
        sa.Column("reviews_until", sa.DateTime(timezone=True), nullable=True),
        sa.Column("reviews_complete_at", sa.DateTime(timezone=True), nullable=True),
        sa.CheckConstraint(
            "mapping <> 'confirmed' OR location_id IS NOT NULL",
            name=op.f("ck_google_locations_confirmed_has_location"),
        ),
        sa.CheckConstraint(
            "mapping IN ('proposed', 'confirmed', 'ignored')", name=op.f("ck_google_locations_mapping_valid")
        ),
        sa.ForeignKeyConstraint(
            ["client_id", "location_id"], ["locations.client_id", "locations.location_id"], name="tenant_location"
        ),
        sa.ForeignKeyConstraint(["client_id"], ["clients.client_id"], name=op.f("fk_google_locations_client_id")),
        sa.ForeignKeyConstraint(["decided_by"], ["users.id"], name=op.f("fk_google_locations_decided_by")),
        sa.PrimaryKeyConstraint("id", name=op.f("pk_google_locations")),
        sa.UniqueConstraint("client_id", "name", name=op.f("uq_google_locations_client_id_name")),
    )
    op.create_index(
        "uq_google_locations_one_client",
        "google_locations",
        ["name"],
        unique=True,
        postgresql_where=sa.text("mapping = 'confirmed'"),
    )
    op.create_table(
        "google_sign_ins",
        sa.Column("state_hash", sa.Text(), nullable=False),
        sa.Column("client_id", sa.Text(), nullable=False),
        sa.Column("session_hash", sa.Text(), nullable=False),
        sa.Column("verifier", sa.Text(), nullable=False),
        sa.Column("mode", sa.Text(), nullable=False),
        sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(
            ["client_id"], ["clients.client_id"], name=op.f("fk_google_sign_ins_client_id"), ondelete="CASCADE"
        ),
        sa.ForeignKeyConstraint(
            ["session_hash"],
            ["sessions.token_hash"],
            name=op.f("fk_google_sign_ins_session_hash"),
            ondelete="CASCADE",
        ),
        sa.PrimaryKeyConstraint("state_hash", name=op.f("pk_google_sign_ins")),
    )
    op.add_column("clients", sa.Column("data_source", sa.Text(), server_default=sa.text("'import'"), nullable=False))
    op.create_check_constraint(op.f("ck_clients_data_source_valid"), "clients", "data_source IN ('import', 'google')")
    op.add_column("clients", sa.Column("is_local", sa.Boolean(), server_default=sa.text("false"), nullable=False))
    op.add_column("listings", sa.Column("open_status", sa.Text(), nullable=True))
    op.drop_constraint(op.f("ck_audit_findings_issue_type_valid"), "audit_findings", type_="check")
    op.create_check_constraint(op.f("ck_audit_findings_issue_type_valid"), "audit_findings", _one_of(ISSUES))
    op.add_column("listings", sa.Column("google_location_id", sa.Uuid(), nullable=True))
    op.add_column("listings", sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("listings", sa.Column("gone_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("listings", sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(op.f("uq_listings_google_location_id"), "listings", ["google_location_id"])
    op.create_foreign_key(
        op.f("fk_listings_google_location_id"), "listings", "google_locations", ["google_location_id"], ["id"]
    )
    op.add_column("reviews", sa.Column("google_name", sa.Text(), nullable=True))
    op.add_column("reviews", sa.Column("changed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("reviews", sa.Column("reply_text", sa.Text(), nullable=True))
    op.add_column("reviews", sa.Column("reply_state", sa.Text(), nullable=True))
    op.add_column("reviews", sa.Column("reply_changed_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("reviews", sa.Column("synced_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("reviews", sa.Column("gone_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("reviews", sa.Column("cleared_at", sa.DateTime(timezone=True), nullable=True))
    op.create_unique_constraint(op.f("uq_reviews_google_name"), "reviews", ["google_name"])


def downgrade() -> None:
    op.drop_constraint(op.f("uq_reviews_google_name"), "reviews", type_="unique")
    op.drop_column("reviews", "cleared_at")
    op.drop_column("reviews", "gone_at")
    op.drop_column("reviews", "synced_at")
    op.drop_column("reviews", "reply_changed_at")
    op.drop_column("reviews", "reply_state")
    op.drop_column("reviews", "reply_text")
    op.drop_column("reviews", "changed_at")
    op.drop_column("reviews", "google_name")
    op.drop_constraint(op.f("fk_listings_google_location_id"), "listings", type_="foreignkey")
    op.drop_constraint(op.f("uq_listings_google_location_id"), "listings", type_="unique")
    op.drop_column("listings", "cleared_at")
    op.drop_column("listings", "gone_at")
    op.drop_column("listings", "synced_at")
    op.drop_column("listings", "google_location_id")
    op.drop_column("listings", "open_status")
    op.drop_constraint(op.f("ck_audit_findings_issue_type_valid"), "audit_findings", type_="check")
    op.create_check_constraint(
        op.f("ck_audit_findings_issue_type_valid"),
        "audit_findings",
        _one_of([issue for issue in ISSUES if issue != "shown_as_closed"]),
        postgresql_not_valid=True,  # old findings stay as they are
    )
    op.drop_column("clients", "is_local")
    op.drop_column("clients", "data_source")
    op.drop_table("google_sign_ins")
    op.drop_index(
        "uq_google_locations_one_client",
        table_name="google_locations",
        postgresql_where=sa.text("mapping = 'confirmed'"),
    )
    op.drop_table("google_locations")
    op.drop_index(op.f("ix_google_calls_client_id_created_at"), table_name="google_calls")
    op.drop_table("google_calls")
    op.drop_table("google_connections")
