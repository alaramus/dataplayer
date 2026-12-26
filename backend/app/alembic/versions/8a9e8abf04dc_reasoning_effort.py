"""Reasoning effort on the person's settings, a conversation and its runs

Revision ID: 8a9e8abf04dc
Revises: c4a91d72e805
"""

import sqlalchemy as sa
from alembic import op

revision = "8a9e8abf04dc"
down_revision = "c4a91d72e805"
branch_labels = None
depends_on = None


def upgrade() -> None:
    # Empty everywhere: no effort sent, the provider's own default (D140).
    op.add_column("agentpreferences", sa.Column("effort", sa.String(16), nullable=True))
    op.add_column("conversation", sa.Column("effort", sa.String(16), nullable=True))
    op.add_column("agentrun", sa.Column("effort", sa.String(16), nullable=True))


def downgrade() -> None:
    op.drop_column("agentrun", "effort")
    op.drop_column("conversation", "effort")
    op.drop_column("agentpreferences", "effort")
