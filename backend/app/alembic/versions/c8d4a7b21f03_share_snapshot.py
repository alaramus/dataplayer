"""a captured page behind a snapshot link (D552)

Revision ID: c8d4a7b21f03
Revises: 9d2f6b3e1a47
Create Date: 2026-12-12 00:00:00

"""
import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = "c8d4a7b21f03"
down_revision = "9d2f6b3e1a47"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "share_snapshot",
        sa.Column("share_id", sa.Uuid(), nullable=False),
        sa.Column(
            "snapshot_columns", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column(
            "snapshot_rows", postgresql.JSONB(astext_type=sa.Text()), nullable=False
        ),
        sa.Column("captured_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["share_id"], ["share.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("share_id"),
    )


def downgrade():
    op.drop_table("share_snapshot")
