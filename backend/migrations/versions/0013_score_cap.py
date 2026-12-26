"""Which serious fault holds a listing score down

Revision ID: 0013
Revises: 0012
"""

import sqlalchemy as sa
from alembic import op

revision = "0013"
down_revision = "0012"


def upgrade() -> None:
    op.add_column("listing_scores", sa.Column("capped_by", sa.Text(), nullable=True))


def downgrade() -> None:
    op.drop_column("listing_scores", "capped_by")
