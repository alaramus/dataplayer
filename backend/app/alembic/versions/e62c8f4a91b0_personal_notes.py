"""Personal notes

Revision ID: e62c8f4a91b0
Revises: d51f8a2c94b7
"""

import sqlalchemy as sa
from alembic import op

revision = "e62c8f4a91b0"
down_revision = "d51f8a2c94b7"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        "personal_note",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("title", sa.String(255), nullable=False),
        sa.Column("body", sa.Text(), nullable=False),
        sa.Column("revision", sa.Integer(), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("updated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_personal_note_owner_updated", "personal_note", ["owner_id", "updated_at"])


def downgrade() -> None:
    op.drop_index("ix_personal_note_owner_updated", table_name="personal_note")
    op.drop_table("personal_note")
