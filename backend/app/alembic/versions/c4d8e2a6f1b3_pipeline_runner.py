"""Jobs carried by another process: who carries one, its heartbeat, Stop asked (D538).

Revision ID: c4d8e2a6f1b3
Revises: a8c3e5f1d7b9
"""

import sqlalchemy as sa
from alembic import op
from sqlalchemy.dialects import postgresql

revision = "c4d8e2a6f1b3"
down_revision = "a8c3e5f1d7b9"
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.add_column(
        "job",
        sa.Column("process", sa.String(length=32), nullable=False, server_default="backend"),
    )
    op.add_column("job", sa.Column("claimed_by", postgresql.UUID(as_uuid=True), nullable=True))
    op.add_column("job", sa.Column("beat_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("job", sa.Column("stop_asked_at", sa.DateTime(timezone=True), nullable=True))
    op.create_index("ix_job_process_state", "job", ["process", "state"])
    op.create_table(
        "job_worker",
        sa.Column("id", postgresql.UUID(as_uuid=True), primary_key=True),
        sa.Column("process", sa.String(length=32), nullable=False),
        sa.Column("started_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("beat_at", sa.DateTime(timezone=True), nullable=False),
    )
    op.create_index("ix_job_worker_process", "job_worker", ["process"])


def downgrade() -> None:
    op.drop_index("ix_job_worker_process", table_name="job_worker")
    op.drop_table("job_worker")
    op.drop_index("ix_job_process_state", table_name="job")
    op.drop_column("job", "stop_asked_at")
    op.drop_column("job", "beat_at")
    op.drop_column("job", "claimed_by")
    op.drop_column("job", "process")
