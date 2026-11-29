"""the S3 card for Google Cloud Storage becomes gcs-hmac, freeing `gcs` (D493)

Revision ID: c6e9a2d4f8b1
Revises: a3c8e1f5d7b2
Create Date: 2026-11-29 12:00:00

"""

from alembic import op

# revision identifiers, used by Alembic.
revision = "c6e9a2d4f8b1"
down_revision = "a3c8e1f5d7b2"
branch_labels = None
depends_on = None

# A card and a type share one row of keys in the catalog of types, and `gcs`
# is now the Google Cloud Storage type's own name.


def upgrade() -> None:
    op.execute("UPDATE connector SET face = 'gcs-hmac' WHERE adapter_type = 's3' AND face = 'gcs'")


def downgrade() -> None:
    op.execute("UPDATE connector SET face = 'gcs' WHERE adapter_type = 's3' AND face = 'gcs-hmac'")
