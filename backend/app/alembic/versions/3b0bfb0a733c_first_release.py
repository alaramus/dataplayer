"""the schema of the first release

The one revision the first release starts from. It is never edited again: a
change to the schema is a new revision on top of it.

Revision ID: 3b0bfb0a733c
Revises:
Create Date: 2026-12-05 12:00:00

"""
from alembic import op
import sqlalchemy as sa
import sqlmodel.sql.sqltypes
from sqlalchemy.dialects import postgresql

# revision identifiers, used by Alembic.
revision = '3b0bfb0a733c'
down_revision = None
branch_labels = None
depends_on = None


def upgrade():
    op.create_table('user',
    sa.Column('email', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('is_active', sa.Boolean(), nullable=False),
    sa.Column('is_superuser', sa.Boolean(), nullable=False),
    sa.Column('full_name', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=True),
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('hashed_password', sqlmodel.sql.sqltypes.AutoString(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('storage_quota_mb', sa.Integer(), nullable=True),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_user_email'), 'user', ['email'], unique=True)
    op.create_table('agentpreferences',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('model_key', sqlmodel.sql.sqltypes.AutoString(length=160), nullable=True),
    sa.Column('auto_provider', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=True),
    sa.Column('allow_all_changes', sa.Boolean(), server_default='false', nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('chatproject',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.LargeBinary(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_chatproject_owner', 'chatproject', ['owner_id'], unique=False)
    op.create_table('connector',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('tab_color', sqlmodel.sql.sqltypes.AutoString(length=7), nullable=True),
    sa.Column('adapter_type', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('config', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('secrets', sa.LargeBinary(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('enabled', sa.Boolean(), server_default='true', nullable=False),
    sa.Column('execution_policy', sa.String(length=16), server_default='confirm_writes', nullable=False),
    sa.Column('cache_ttl_seconds', sa.Integer(), nullable=True),
    sa.Column('allow_third_party_transfer', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('face', sa.String(length=32), nullable=True),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('dashboard',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(length=120), nullable=False),
    sa.Column('color', sqlmodel.sql.sqltypes.AutoString(length=7), nullable=True),
    sa.Column('content', sa.JSON(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_dashboard_owner_id'), 'dashboard', ['owner_id'], unique=False)
    op.create_table('job',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
    sa.Column('subject_id', sa.Uuid(), nullable=True),
    sa.Column('parameters', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('state', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('step', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
    sa.Column('step_index', sa.Integer(), nullable=False),
    sa.Column('step_count', sa.Integer(), nullable=False),
    sa.Column('message', sqlmodel.sql.sqltypes.AutoString(length=512), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('process', sa.String(length=32), server_default='backend', nullable=False),
    sa.Column('claimed_by', sa.Uuid(), nullable=True),
    sa.Column('beat_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('stop_asked_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_job_kind'), 'job', ['kind'], unique=False)
    op.create_index('ix_job_owner_created', 'job', ['owner_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_job_owner_id'), 'job', ['owner_id'], unique=False)
    op.create_index(op.f('ix_job_state'), 'job', ['state'], unique=False)
    op.create_index('ix_job_subject_created', 'job', ['subject_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_job_subject_id'), 'job', ['subject_id'], unique=False)
    op.create_index('ix_job_process_state', 'job', ['process', 'state'], unique=False)
    op.create_table('metricsagent',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(length=120), nullable=False),
    sa.Column('key_fingerprint', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('key_sealed', sa.LargeBinary(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('key_issued_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_metricsagent_key_fingerprint'), 'metricsagent', ['key_fingerprint'], unique=True)
    op.create_index(op.f('ix_metricsagent_owner_id'), 'metricsagent', ['owner_id'], unique=False)
    op.create_table('pipeline',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(length=120), nullable=False),
    sa.Column('content', sa.JSON(), nullable=False),
    sa.Column('version', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_pipeline_owner_id'), 'pipeline', ['owner_id'], unique=False)
    op.create_table('providerkey',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('provider', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('secret', sa.LargeBinary(), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'provider')
    )
    op.create_table('queryretention',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('days', sa.Integer(), nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('sshkey',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('name', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('algorithm', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('public_key', sa.Text(), nullable=False),
    sa.Column('fingerprint', sqlmodel.sql.sqltypes.AutoString(length=128), nullable=False),
    sa.Column('private_key', sa.LargeBinary(), nullable=False),
    sa.Column('passphrase_mode', sa.String(length=8), server_default='none', nullable=False),
    sa.Column('passphrase', sa.LargeBinary(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_sshkey_owner', 'sshkey', ['owner_id'], unique=False)
    op.create_table('userpreferences',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('connector_checks', sqlmodel.sql.sqltypes.AutoString(length=8), nullable=False),
    sa.Column('welcome_tour_done', sa.Boolean(), nullable=False),
    sa.Column('language', sqlmodel.sql.sqltypes.AutoString(length=8), nullable=True),
    sa.Column('theme', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=True),
    sa.Column('tours_done', postgresql.JSONB(astext_type=sa.Text()), server_default='[]', nullable=False),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id')
    )
    op.create_table('connectorgrant',
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('access', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id', 'user_id')
    )
    op.create_index('ix_connectorgrant_user_id', 'connectorgrant', ['user_id'], unique=False)
    op.create_table('conversation',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.LargeBinary(), nullable=False),
    sa.Column('title_is_custom', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('change_policy', sqlmodel.sql.sqltypes.AutoString(length=16), server_default='ask', nullable=False),
    sa.Column('pinned', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('archived', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('model_key', sqlmodel.sql.sqltypes.AutoString(length=160), nullable=True),
    sa.Column('auto_provider', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=True),
    sa.Column('project_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('mcp_servers_off', sa.JSON(), server_default='[]', nullable=False),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['chatproject.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_conversation_owner_updated', 'conversation', ['owner_id', 'updated_at'], unique=False)
    op.create_index(op.f('ix_conversation_project_id'), 'conversation', ['project_id'], unique=False)
    op.create_table('dashboardgrant',
    sa.Column('dashboard_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('access', sa.String(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['dashboard_id'], ['dashboard.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('dashboard_id', 'user_id')
    )
    op.create_index('ix_dashboardgrant_user_id', 'dashboardgrant', ['user_id'], unique=False)
    op.create_table('declaredreference',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('author_id', sa.Uuid(), nullable=False),
    sa.Column('a_connector_id', sa.Uuid(), nullable=False),
    sa.Column('a_node_id', sqlmodel.sql.sqltypes.AutoString(length=1024), nullable=False),
    sa.Column('a_column', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('a_label', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('b_connector_id', sa.Uuid(), nullable=False),
    sa.Column('b_node_id', sqlmodel.sql.sqltypes.AutoString(length=1024), nullable=False),
    sa.Column('b_column', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('b_label', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('fingerprint', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['a_connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['author_id'], ['user.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['b_connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('author_id', 'fingerprint', name='uq_declaredreference_author_pair')
    )
    op.create_index('ix_declaredreference_a', 'declaredreference', ['author_id', 'a_connector_id', 'a_node_id'], unique=False)
    op.create_index(op.f('ix_declaredreference_author_id'), 'declaredreference', ['author_id'], unique=False)
    op.create_index('ix_declaredreference_b', 'declaredreference', ['author_id', 'b_connector_id', 'b_node_id'], unique=False)
    op.create_table('managedservice',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('template_key', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
    sa.Column('purpose', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('request_id', sa.Uuid(), nullable=True),
    sa.Column('connector_name', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('connector_id', sa.Uuid(), nullable=True),
    sa.Column('container_name', sqlmodel.sql.sqltypes.AutoString(length=128), nullable=False),
    sa.Column('volume_name', sqlmodel.sql.sqltypes.AutoString(length=128), nullable=False),
    sa.Column('published_port', sa.Integer(), nullable=True),
    sa.Column('network', sqlmodel.sql.sqltypes.AutoString(length=128), nullable=True),
    sa.Column('publish', sa.Boolean(), nullable=False),
    sa.Column('requested_port', sa.Integer(), nullable=True),
    sa.Column('sample_data', sa.Boolean(), nullable=False),
    sa.Column('chosen_credentials', sa.JSON(), nullable=False),
    sa.Column('password_mode', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('chosen_password', sa.LargeBinary(), nullable=True),
    sa.Column('credentials_shown_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('connected_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('state', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('published_ports', sa.JSON(), server_default=sa.text("'{}'"), nullable=False),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_managedservice_connector_id'), 'managedservice', ['connector_id'], unique=False)
    op.create_index(op.f('ix_managedservice_owner_id'), 'managedservice', ['owner_id'], unique=False)
    op.create_index(op.f('ix_managedservice_purpose'), 'managedservice', ['purpose'], unique=False)
    op.create_index(op.f('ix_managedservice_request_id'), 'managedservice', ['request_id'], unique=False)
    op.create_index(op.f('ix_managedservice_state'), 'managedservice', ['state'], unique=False)
    op.create_table('metricsconnector',
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('interval_seconds', sa.Integer(), nullable=False),
    sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id')
    )
    op.create_table('pipelineschedule',
    sa.Column('pipeline_id', sa.Uuid(), nullable=False),
    sa.Column('settings', sa.JSON(), nullable=False),
    sa.Column('counted_from', sa.DateTime(timezone=True), nullable=False),
    sa.Column('next_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['pipeline_id'], ['pipeline.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('pipeline_id')
    )
    op.create_index(op.f('ix_pipelineschedule_next_at'), 'pipelineschedule', ['next_at'], unique=False)
    op.create_table('reading_bookmark',
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sa.String(length=1024), nullable=False),
    sa.Column('reader', sa.String(length=255), nullable=False),
    sa.Column('positions', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('written_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id', 'node_id', 'reader')
    )
    op.create_table('pipelineswitch',
    sa.Column('pipeline_id', sa.Uuid(), nullable=False),
    sa.Column('on', sa.Boolean(), nullable=False),
    sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['pipeline_id'], ['pipeline.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('pipeline_id')
    )
    op.create_index(op.f('ix_pipelineswitch_on'), 'pipelineswitch', ['on'], unique=False)
    op.create_table('querydocument',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('connector_id', sa.Uuid(), nullable=True),
    sa.Column('title', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=True),
    sa.Column('body', sa.LargeBinary(), nullable=False),
    sa.Column('revision', sa.Integer(), nullable=False),
    sa.Column('search_path', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('layout', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('parameters', sa.LargeBinary(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_querydocument_connector_id'), 'querydocument', ['connector_id'], unique=False)
    op.create_index(op.f('ix_querydocument_owner_id'), 'querydocument', ['owner_id'], unique=False)
    op.create_index('ix_querydocument_owner_updated', 'querydocument', ['owner_id', 'updated_at'], unique=False)
    op.create_table('quickconversation',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('title', sa.LargeBinary(), nullable=False),
    sa.Column('model_key', sqlmodel.sql.sqltypes.AutoString(length=160), nullable=True),
    sa.Column('pinned', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('archived', sa.Boolean(), server_default='false', nullable=False),
    sa.Column('project_id', sa.Uuid(), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['project_id'], ['chatproject.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_quickconversation_owner_updated', 'quickconversation', ['owner_id', 'updated_at'], unique=False)
    op.create_index(op.f('ix_quickconversation_project_id'), 'quickconversation', ['project_id'], unique=False)
    op.create_table('schedulenote',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('pipeline_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('reason', sqlmodel.sql.sqltypes.AutoString(length=512), nullable=False),
    sa.ForeignKeyConstraint(['pipeline_id'], ['pipeline.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_schedulenote_pipeline_at', 'schedulenote', ['pipeline_id', 'at'], unique=False)
    op.create_table('share',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('token', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('author_id', sa.Uuid(), nullable=False),
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sqlmodel.sql.sqltypes.AutoString(length=1024), nullable=False),
    sa.Column('connector_label', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('node_label', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=False),
    sa.Column('view', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('fingerprint', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['author_id'], ['user.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('author_id', 'fingerprint', name='uq_share_author_view')
    )
    op.create_index(op.f('ix_share_author_id'), 'share', ['author_id'], unique=False)
    op.create_index(op.f('ix_share_connector_id'), 'share', ['connector_id'], unique=False)
    op.create_index(op.f('ix_share_token'), 'share', ['token'], unique=True)
    op.create_table('accessrequest',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('requester_id', sa.Uuid(), nullable=False),
    sa.Column('share_id', sa.Uuid(), nullable=True),
    sa.Column('state', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('answered_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['requester_id'], ['user.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['share_id'], ['share.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_accessrequest_connector_id'), 'accessrequest', ['connector_id'], unique=False)
    op.create_index(op.f('ix_accessrequest_requester_id'), 'accessrequest', ['requester_id'], unique=False)
    op.create_index('uq_accessrequest_pending', 'accessrequest', ['connector_id', 'requester_id'], unique=True, postgresql_where=sa.text("state = 'pending'"))
    op.create_table('agentrun',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('conversation_id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('model_key', sqlmodel.sql.sqltypes.AutoString(length=160), nullable=False),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('error', sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
    sa.Column('input_tokens', sa.Integer(), nullable=False),
    sa.Column('output_tokens', sa.Integer(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversation.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_agentrun_conversation_id'), 'agentrun', ['conversation_id'], unique=False)
    op.create_index(op.f('ix_agentrun_owner_id'), 'agentrun', ['owner_id'], unique=False)
    op.create_index(op.f('ix_agentrun_status'), 'agentrun', ['status'], unique=False)
    op.create_table('executionrun',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('connector_id', sa.Uuid(), nullable=True),
    sa.Column('document_id', sa.Uuid(), nullable=True),
    sa.Column('document_revision', sa.Integer(), nullable=True),
    sa.Column('text', sa.LargeBinary(), nullable=False),
    sa.Column('range_start', sa.Integer(), nullable=True),
    sa.Column('range_end', sa.Integer(), nullable=True),
    sa.Column('search_path', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('parameters', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('mode', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('scope', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('write_state', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('transaction_id', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
    sa.Column('timeout_seconds', sa.Integer(), nullable=False),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('fingerprint', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('statement_count', sa.Integer(), nullable=False),
    sa.Column('effect', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('error', sqlmodel.sql.sqltypes.AutoString(length=500), nullable=True),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['document_id'], ['querydocument.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_executionrun_connector_id'), 'executionrun', ['connector_id'], unique=False)
    op.create_index(op.f('ix_executionrun_document_id'), 'executionrun', ['document_id'], unique=False)
    op.create_index('ix_executionrun_owner_created', 'executionrun', ['owner_id', 'created_at'], unique=False)
    op.create_index(op.f('ix_executionrun_owner_id'), 'executionrun', ['owner_id'], unique=False)
    op.create_index(op.f('ix_executionrun_status'), 'executionrun', ['status'], unique=False)
    op.create_index(op.f('ix_executionrun_transaction_id'), 'executionrun', ['transaction_id'], unique=False)
    op.create_table('metricsstoresetting',
    sa.Column('id', sa.Integer(), nullable=False),
    sa.Column('config', sa.JSON(), nullable=False),
    sa.Column('secrets', sa.LargeBinary(), nullable=False),
    sa.Column('service_id', sa.Uuid(), nullable=True),
    sa.Column('configured_by', sa.Uuid(), nullable=True),
    sa.Column('configured_at', sa.DateTime(timezone=True), nullable=False),
    sa.CheckConstraint('id = 1', name='metrics_store_is_one_row'),
    sa.ForeignKeyConstraint(['configured_by'], ['user.id'], ondelete='SET NULL'),
    sa.ForeignKeyConstraint(['service_id'], ['managedservice.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_table('quickmessage',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('conversation_id', sa.Uuid(), nullable=False),
    sa.Column('role', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['conversation_id'], ['quickconversation.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_quickmessage_chat_created', 'quickmessage', ['conversation_id', 'created_at'], unique=False)
    op.create_table('shareopen',
    sa.Column('share_id', sa.Uuid(), nullable=False),
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('opens', sa.Integer(), nullable=False),
    sa.Column('first_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['share_id'], ['share.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('share_id', 'user_id')
    )
    op.create_table('agentstep',
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('ordinal', sa.Integer(), nullable=False),
    sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('title', sqlmodel.sql.sqltypes.AutoString(length=200), nullable=False),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('detail', sa.LargeBinary(), nullable=True),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('finished_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['run_id'], ['agentrun.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('run_id', 'ordinal')
    )
    op.create_table('conversationmessage',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('conversation_id', sa.Uuid(), nullable=False),
    sa.Column('run_id', sa.Uuid(), nullable=True),
    sa.Column('role', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['conversation_id'], ['conversation.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['run_id'], ['agentrun.id'], ondelete='SET NULL'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_conversationmessage_conversation_created', 'conversationmessage', ['conversation_id', 'created_at'], unique=False)
    op.create_table('statementrun',
    sa.Column('run_id', sa.Uuid(), nullable=False),
    sa.Column('ordinal', sa.Integer(), nullable=False),
    sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('status', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=False),
    sa.Column('duration_ms', sa.Integer(), nullable=True),
    sa.Column('command_tag', sqlmodel.sql.sqltypes.AutoString(length=255), nullable=True),
    sa.Column('row_count', sa.Integer(), nullable=True),
    sa.Column('affected_rows', sa.Integer(), nullable=True),
    sa.Column('result_id', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=True),
    sa.Column('truncated', sa.Boolean(), nullable=False),
    sa.Column('diagnostic', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('notices', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.ForeignKeyConstraint(['run_id'], ['executionrun.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('run_id', 'ordinal')
    )
    op.create_table('messageattachment',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('message_id', sa.Uuid(), nullable=False),
    sa.Column('ordinal', sa.Integer(), nullable=False),
    sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(length=8), nullable=False),
    sa.Column('media_type', sqlmodel.sql.sqltypes.AutoString(length=64), nullable=False),
    sa.Column('size', sa.Integer(), nullable=False),
    sa.Column('name', sa.LargeBinary(), nullable=False),
    sa.Column('content', sa.LargeBinary(), nullable=False),
    sa.ForeignKeyConstraint(['message_id'], ['conversationmessage.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index(op.f('ix_messageattachment_message_id'), 'messageattachment', ['message_id'], unique=False)
    # Trusted since PostgreSQL 13: the database's owner creates it. The index
    # below is built on an empty table, so it is not built CONCURRENTLY.
    op.execute("CREATE EXTENSION IF NOT EXISTS pg_trgm")
    op.create_table('search_keep',
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('window_seconds', sa.Integer(), nullable=False),
    sa.Column('changed_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('stale_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('refresh_asked_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('pass_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('pass_ended_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('outcome', sqlmodel.sql.sqltypes.AutoString(length=16), nullable=True),
    sa.Column('kept_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('kept_started_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('kept_notice', sa.Text(), nullable=True),
    sa.Column('names', sa.Integer(), nullable=False),
    sa.Column('notice', sa.Text(), nullable=True),
    sa.Column('error_kind', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=True),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id')
    )
    op.create_table('search_name',
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sa.Text(), nullable=False),
    sa.Column('parent_id', sa.Text(), nullable=True),
    sa.Column('scope', sa.Text(), nullable=False),
    sa.Column('name', sa.Text(), nullable=False),
    sa.Column('folded', sa.Text(), nullable=False),
    sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(length=32), nullable=False),
    sa.Column('location', sa.Text(), nullable=False),
    sa.Column('node', postgresql.JSONB(astext_type=sa.Text()), nullable=False),
    sa.Column('ancestors', postgresql.JSONB(astext_type=sa.Text()), nullable=True),
    sa.Column('pass_id', sa.Uuid(), nullable=False),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id', 'node_id')
    )
    op.create_index('ix_search_name_folded', 'search_name', ['folded'], unique=False, postgresql_using='gin', postgresql_ops={'folded': 'gin_trgm_ops'})
    op.create_table('search_content_scope',
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sa.Text(), nullable=False),
    sa.Column('added_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('read_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('files', sa.Integer(), nullable=False),
    sa.Column('unread', sa.Integer(), nullable=False),
    sa.Column('notice', sa.Text(), nullable=True),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id', 'node_id')
    )
    op.create_table('search_content_file',
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sa.Text(), nullable=False),
    sa.Column('version', sa.Text(), nullable=False),
    sa.Column('digest', sa.Text(), nullable=True),
    sa.Column('readable', sa.Boolean(), nullable=False),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id', 'node_id')
    )
    op.create_table('search_chunk',
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('node_id', sa.Text(), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('line', sa.Integer(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('folded', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id', 'node_id', 'seq')
    )
    op.create_index('ix_search_chunk_folded', 'search_chunk', ['folded'], unique=False, postgresql_using='gin', postgresql_ops={'folded': 'gin_trgm_ops'})
    # pgvector, shipped by the database image (D221); a vector has no fixed
    # dimension, so one table holds every model's.
    op.execute("CREATE EXTENSION IF NOT EXISTS vector")
    op.create_table('search_passage',
    sa.Column('connector_id', sa.Uuid(), nullable=False),
    sa.Column('kind', sqlmodel.sql.sqltypes.AutoString(length=8), nullable=False),
    sa.Column('node_id', sa.Text(), nullable=False),
    sa.Column('seq', sa.Integer(), nullable=False),
    sa.Column('line', sa.Integer(), nullable=True),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('digest', sa.Text(), nullable=False),
    sa.ForeignKeyConstraint(['connector_id'], ['connector.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('connector_id', 'kind', 'node_id', 'seq')
    )
    op.create_index(op.f('ix_search_passage_digest'), 'search_passage', ['digest'], unique=False)
    op.execute(
        "CREATE TABLE search_vector ("
        "digest text NOT NULL, model text NOT NULL, embedding vector NOT NULL, "
        "PRIMARY KEY (digest, model))"
    )
    op.create_table('mcp_token',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=100), nullable=False),
    sa.Column('policy', sa.String(length=16), nullable=False),
    sa.Column('digest', sa.String(length=64), nullable=False),
    sa.Column('shown', sa.String(length=32), nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('expires_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('last_used_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('digest')
    )
    op.create_index('ix_mcp_token_owner', 'mcp_token', ['owner_id'], unique=False)
    op.create_table('mcp_server',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=60), nullable=False),
    sa.Column('url', sa.String(length=2048), nullable=False),
    sa.Column('secret', sa.LargeBinary(), nullable=True),
    sa.Column('header_names', sa.JSON(), server_default='[]', nullable=False),
    sa.Column('has_token', sa.Boolean(), nullable=False),
    sa.Column('enabled', sa.Boolean(), nullable=False),
    sa.Column('tools_off', sa.JSON(), server_default='[]', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('owner_id', 'name', name='uq_mcp_server_owner_name')
    )
    op.create_index('ix_mcp_server_owner', 'mcp_server', ['owner_id'], unique=False)
    op.create_table('cloudaccount',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('name', sa.String(length=255), nullable=False),
    sa.Column('kind', sa.String(length=8), nullable=False),
    sa.Column('method', sa.String(length=32), nullable=False),
    sa.Column('settings', sa.JSON(), nullable=False),
    sa.Column('secrets', sa.LargeBinary(), nullable=False),
    sa.Column('version', sa.Integer(), server_default='1', nullable=False),
    sa.Column('created_at', sa.DateTime(timezone=True), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id'),
    sa.UniqueConstraint('owner_id', 'name', name='uq_cloudaccount_owner_name')
    )
    op.create_index('ix_cloudaccount_owner', 'cloudaccount', ['owner_id'], unique=False)
    op.create_table('copied_text',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('owner_id', sa.Uuid(), nullable=False),
    sa.Column('text', sa.Text(), nullable=False),
    sa.Column('source', sa.String(length=16), nullable=False),
    sa.Column('detail', sa.String(length=200), nullable=True),
    sa.Column('cut', sa.Boolean(), nullable=False),
    sa.Column('copied_at', sa.DateTime(timezone=True), nullable=False),
    sa.ForeignKeyConstraint(['owner_id'], ['user.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_copied_text_owner_copied', 'copied_text', ['owner_id', 'copied_at'], unique=False)
    op.create_table('provideraccount',
    sa.Column('user_id', sa.Uuid(), nullable=False),
    sa.Column('provider', sa.String(length=16), nullable=False),
    sa.Column('account_id', sa.Uuid(), nullable=False),
    sa.Column('location', sa.String(length=64), nullable=False),
    sa.Column('project', sa.String(length=64), nullable=True),
    sa.Column('updated_at', sa.DateTime(timezone=True), nullable=True),
    sa.ForeignKeyConstraint(['user_id'], ['user.id'], ondelete='CASCADE'),
    sa.ForeignKeyConstraint(['account_id'], ['cloudaccount.id'], ondelete='CASCADE'),
    sa.PrimaryKeyConstraint('user_id', 'provider')
    )
    op.create_table('job_worker',
    sa.Column('id', sa.Uuid(), nullable=False),
    sa.Column('process', sa.String(length=32), nullable=False),
    sa.Column('started_at', sa.DateTime(timezone=True), nullable=False),
    sa.Column('beat_at', sa.DateTime(timezone=True), nullable=False),
    sa.PrimaryKeyConstraint('id')
    )
    op.create_index('ix_job_worker_process', 'job_worker', ['process'], unique=False)


def downgrade():
    op.drop_index('ix_job_worker_process', table_name='job_worker')
    op.drop_table('job_worker')
    op.drop_table('provideraccount')
    op.drop_index('ix_copied_text_owner_copied', table_name='copied_text')
    op.drop_table('copied_text')
    op.drop_index('ix_cloudaccount_owner', table_name='cloudaccount')
    op.drop_table('cloudaccount')
    op.drop_index('ix_mcp_server_owner', table_name='mcp_server')
    op.drop_table('mcp_server')
    op.drop_index('ix_mcp_token_owner', table_name='mcp_token')
    op.drop_table('mcp_token')
    op.drop_table('search_vector')
    op.drop_index(op.f('ix_search_passage_digest'), table_name='search_passage')
    op.drop_table('search_passage')
    op.drop_index('ix_search_chunk_folded', table_name='search_chunk', postgresql_using='gin', postgresql_ops={'folded': 'gin_trgm_ops'})
    op.drop_table('search_chunk')
    op.drop_table('search_content_file')
    op.drop_table('search_content_scope')
    op.drop_index('ix_search_name_folded', table_name='search_name', postgresql_using='gin', postgresql_ops={'folded': 'gin_trgm_ops'})
    op.drop_table('search_name')
    op.drop_table('search_keep')
    op.drop_index(op.f('ix_messageattachment_message_id'), table_name='messageattachment')
    op.drop_table('messageattachment')
    op.drop_table('statementrun')
    op.drop_index('ix_conversationmessage_conversation_created', table_name='conversationmessage')
    op.drop_table('conversationmessage')
    op.drop_table('agentstep')
    op.drop_table('shareopen')
    op.drop_index('ix_quickmessage_chat_created', table_name='quickmessage')
    op.drop_table('quickmessage')
    op.drop_table('metricsstoresetting')
    op.drop_index(op.f('ix_executionrun_transaction_id'), table_name='executionrun')
    op.drop_index(op.f('ix_executionrun_status'), table_name='executionrun')
    op.drop_index(op.f('ix_executionrun_owner_id'), table_name='executionrun')
    op.drop_index('ix_executionrun_owner_created', table_name='executionrun')
    op.drop_index(op.f('ix_executionrun_document_id'), table_name='executionrun')
    op.drop_index(op.f('ix_executionrun_connector_id'), table_name='executionrun')
    op.drop_table('executionrun')
    op.drop_index(op.f('ix_agentrun_status'), table_name='agentrun')
    op.drop_index(op.f('ix_agentrun_owner_id'), table_name='agentrun')
    op.drop_index(op.f('ix_agentrun_conversation_id'), table_name='agentrun')
    op.drop_table('agentrun')
    op.drop_index('uq_accessrequest_pending', table_name='accessrequest', postgresql_where=sa.text("state = 'pending'"))
    op.drop_index(op.f('ix_accessrequest_requester_id'), table_name='accessrequest')
    op.drop_index(op.f('ix_accessrequest_connector_id'), table_name='accessrequest')
    op.drop_table('accessrequest')
    op.drop_index(op.f('ix_share_token'), table_name='share')
    op.drop_index(op.f('ix_share_connector_id'), table_name='share')
    op.drop_index(op.f('ix_share_author_id'), table_name='share')
    op.drop_table('share')
    op.drop_index('ix_schedulenote_pipeline_at', table_name='schedulenote')
    op.drop_table('schedulenote')
    op.drop_index(op.f('ix_quickconversation_project_id'), table_name='quickconversation')
    op.drop_index('ix_quickconversation_owner_updated', table_name='quickconversation')
    op.drop_table('quickconversation')
    op.drop_index('ix_querydocument_owner_updated', table_name='querydocument')
    op.drop_index(op.f('ix_querydocument_owner_id'), table_name='querydocument')
    op.drop_index(op.f('ix_querydocument_connector_id'), table_name='querydocument')
    op.drop_table('querydocument')
    op.drop_table('reading_bookmark')
    op.drop_index(op.f('ix_pipelineswitch_on'), table_name='pipelineswitch')
    op.drop_table('pipelineswitch')
    op.drop_index(op.f('ix_pipelineschedule_next_at'), table_name='pipelineschedule')
    op.drop_table('pipelineschedule')
    op.drop_table('metricsconnector')
    op.drop_index(op.f('ix_managedservice_state'), table_name='managedservice')
    op.drop_index(op.f('ix_managedservice_request_id'), table_name='managedservice')
    op.drop_index(op.f('ix_managedservice_purpose'), table_name='managedservice')
    op.drop_index(op.f('ix_managedservice_owner_id'), table_name='managedservice')
    op.drop_index(op.f('ix_managedservice_connector_id'), table_name='managedservice')
    op.drop_table('managedservice')
    op.drop_index('ix_declaredreference_b', table_name='declaredreference')
    op.drop_index(op.f('ix_declaredreference_author_id'), table_name='declaredreference')
    op.drop_index('ix_declaredreference_a', table_name='declaredreference')
    op.drop_table('declaredreference')
    op.drop_index('ix_dashboardgrant_user_id', table_name='dashboardgrant')
    op.drop_table('dashboardgrant')
    op.drop_index(op.f('ix_conversation_project_id'), table_name='conversation')
    op.drop_index('ix_conversation_owner_updated', table_name='conversation')
    op.drop_table('conversation')
    op.drop_index('ix_connectorgrant_user_id', table_name='connectorgrant')
    op.drop_table('connectorgrant')
    op.drop_table('userpreferences')
    op.drop_index('ix_sshkey_owner', table_name='sshkey')
    op.drop_table('sshkey')
    op.drop_table('queryretention')
    op.drop_table('providerkey')
    op.drop_index(op.f('ix_pipeline_owner_id'), table_name='pipeline')
    op.drop_table('pipeline')
    op.drop_index(op.f('ix_metricsagent_owner_id'), table_name='metricsagent')
    op.drop_index(op.f('ix_metricsagent_key_fingerprint'), table_name='metricsagent')
    op.drop_table('metricsagent')
    op.drop_index('ix_job_process_state', table_name='job')
    op.drop_index(op.f('ix_job_subject_id'), table_name='job')
    op.drop_index('ix_job_subject_created', table_name='job')
    op.drop_index(op.f('ix_job_state'), table_name='job')
    op.drop_index(op.f('ix_job_owner_id'), table_name='job')
    op.drop_index('ix_job_owner_created', table_name='job')
    op.drop_index(op.f('ix_job_kind'), table_name='job')
    op.drop_table('job')
    op.drop_index(op.f('ix_dashboard_owner_id'), table_name='dashboard')
    op.drop_table('dashboard')
    op.drop_table('connector')
    op.drop_index('ix_chatproject_owner', table_name='chatproject')
    op.drop_table('chatproject')
    op.drop_table('agentpreferences')
    op.drop_index(op.f('ix_user_email'), table_name='user')
    op.drop_table('user')
