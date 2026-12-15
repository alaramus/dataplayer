"""asks to set the metrics store up, answered by the administrator (D554)

Revision ID: d51f8a2c94b7
Revises: c8d4a7b21f03
Create Date: 2026-12-15 00:00:00

"""
import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision = "d51f8a2c94b7"
down_revision = "c8d4a7b21f03"
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        "metricsstorerequest",
        sa.Column("id", sa.Uuid(), nullable=False),
        sa.Column("requester_id", sa.Uuid(), nullable=False),
        sa.Column("state", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("answered_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["requester_id"], ["user.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
    )
    op.create_index(
        op.f("ix_metricsstorerequest_requester_id"),
        "metricsstorerequest",
        ["requester_id"],
        unique=False,
    )
    # One open ask per person (D554): partial, because the rule is about what
    # is waiting, and a closed ask must not stop the person asking again.
    op.execute(
        "CREATE UNIQUE INDEX uq_metrics_store_request_pending "
        "ON metricsstorerequest (requester_id) WHERE state = 'pending'"
    )


def downgrade():
    op.drop_index(
        op.f("ix_metricsstorerequest_requester_id"), table_name="metricsstorerequest"
    )
    op.drop_table("metricsstorerequest")
