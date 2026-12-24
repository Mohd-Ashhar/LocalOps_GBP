"""Record what each call to the model was for, rewrites, and retries inside the SDK

Revision ID: 0005
Revises: 0004
"""

import sqlalchemy as sa
from alembic import op

revision = "0005"
down_revision = "0004"


def upgrade() -> None:
    op.add_column("llm_calls", sa.Column("workflow", sa.Text))
    # Nobody counted rewrites and hidden retries before, so they stay empty for old calls.
    op.add_column("llm_calls", sa.Column("is_rewrite", sa.Boolean))
    op.add_column("llm_calls", sa.Column("sdk_retries", sa.Integer))
    op.create_check_constraint(
        op.f("ck_llm_calls_workflow_valid"),
        "llm_calls",
        "workflow IN ('reviews', 'replies', 'posts', 'evaluation')",
    )
    op.execute("""
        UPDATE llm_calls SET workflow = CASE
            WHEN client_id IS NULL THEN 'evaluation'
            WHEN task IN ('classify_review', 'second_opinion') THEN 'reviews'
            WHEN task = 'draft_reply' THEN 'replies'
            WHEN task IN ('write_posts', 'extract_offer') THEN 'posts'
            WHEN subject_id IN (SELECT offer_id FROM offers) THEN 'posts'
            WHEN subject_id IN (SELECT subject_key FROM work_items WHERE type <> 'review_reply') THEN 'posts'
            ELSE 'replies' END
    """)


def downgrade() -> None:
    for column in ("workflow", "is_rewrite", "sdk_retries"):
        op.drop_column("llm_calls", column)
