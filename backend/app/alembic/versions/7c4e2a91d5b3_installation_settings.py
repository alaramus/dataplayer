"""settings an administrator overrides (D548)

Revision ID: 7c4e2a91d5b3
Revises: 3b0bfb0a733c
Create Date: 2026-12-07 12:00:00

"""
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from alembic import op
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '7c4e2a91d5b3'
down_revision = '3b0bfb0a733c'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('installation_setting',
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('value', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('sealed', sa.LargeBinary(), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_by', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=True),
    sa.PrimaryKeyConstraint('name')
    )


def downgrade():
    op.drop_table('installation_setting')
