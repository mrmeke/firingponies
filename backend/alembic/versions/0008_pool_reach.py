"""how widely bets on a race are taken

Revision ID: 0008
Revises: 0007
"""

import sqlalchemy as sa

from alembic import op

revision = "0008"
down_revision = "0007"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column("races", sa.Column("pool_reach", sa.String(length=12), nullable=True))


def downgrade() -> None:
    op.drop_column("races", "pool_reach")
