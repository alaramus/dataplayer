"""the installation's one administrator (D549)

Revision ID: 9d2f6b3e1a47
Revises: 7c4e2a91d5b3
Create Date: 2026-12-07 15:00:00

"""

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "9d2f6b3e1a47"
down_revision = "7c4e2a91d5b3"
branch_labels = None
depends_on = None


def upgrade():
    op.add_column(
        "user",
        sa.Column("is_admin", sa.Boolean(), nullable=False, server_default=sa.false()),
    )
    op.alter_column("user", "is_admin", server_default=None)
    # An installation that already runs: its first superuser is the one who
    # claimed it, so it becomes the administrator.
    op.execute(
        """
        UPDATE "user" SET is_admin = true
        WHERE id = (
            SELECT id FROM "user"
            WHERE is_superuser AND is_active
            ORDER BY created_at NULLS LAST, email
            LIMIT 1
        )
        """
    )
    op.create_index(
        "ix_user_one_administrator",
        "user",
        ["is_admin"],
        unique=True,
        postgresql_where=sa.text("is_admin"),
    )


def downgrade():
    op.drop_index("ix_user_one_administrator", table_name="user")
    op.drop_column("user", "is_admin")
