"""Translation history and the translator's language preferences

Revision ID: b7d3e5a91c04
Revises: e62c8f4a91b0
"""

import sqlalchemy as sa
from alembic import op

revision = "b7d3e5a91c04"
down_revision = "e62c8f4a91b0"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "userpreferences",
        sa.Column("translation_source", sa.String(16), nullable=False, server_default="auto"),
    )
    op.add_column(
        "userpreferences",
        sa.Column("translation_target", sa.String(16), nullable=False, server_default="interface"),
    )
    op.create_table(
        "translation_history",
        sa.Column("id", sa.Uuid(), primary_key=True),
        sa.Column("owner_id", sa.Uuid(), sa.ForeignKey("user.id", ondelete="CASCADE"), nullable=False),
        sa.Column("text", sa.Text(), nullable=False),
        sa.Column("source_language", sa.String(16), nullable=False),
        sa.Column("translated_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_translation_history_owner_at", "translation_history", ["owner_id", "translated_at"])


def downgrade() -> None:
    op.drop_index("ix_translation_history_owner_at", table_name="translation_history")
    op.drop_table("translation_history")
    op.drop_column("userpreferences", "translation_target")
    op.drop_column("userpreferences", "translation_source")
