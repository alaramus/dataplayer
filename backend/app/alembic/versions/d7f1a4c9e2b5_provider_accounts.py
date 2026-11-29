"""Gemini on Vertex AI through a Google Cloud account (D502)

Revision ID: d7f1a4c9e2b5
Revises: c6e9a2d4f8b1
Create Date: 2026-11-29 18:00:00

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "d7f1a4c9e2b5"
down_revision = "c6e9a2d4f8b1"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "provideraccount",
        sa.Column("user_id", sa.Uuid(), nullable=False),
        sa.Column("provider", sa.String(length=16), nullable=False),
        sa.Column("account_id", sa.Uuid(), nullable=False),
        sa.Column("location", sa.String(length=64), nullable=False),
        sa.Column("project", sa.String(length=64), nullable=True),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["user_id"], ["user.id"], ondelete="CASCADE"),
        sa.ForeignKeyConstraint(["account_id"], ["cloudaccount.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("user_id", "provider"),
    )


def downgrade() -> None:
    op.drop_table("provideraccount")
