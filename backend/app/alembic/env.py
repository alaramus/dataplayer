import os
from logging.config import fileConfig

from alembic import context
from sqlalchemy import engine_from_config, pool

# this is the Alembic Config object, which provides
# access to the values within the .ini file in use.
config = context.config

# Interpret the config file for Python logging.
# This line sets up loggers basically.
assert config.config_file_name is not None
fileConfig(config.config_file_name)

# add your model's MetaData object here
# for 'autogenerate' support
# from myapp import mymodel
# target_metadata = mymodel.Base.metadata
# target_metadata = None

from sqlmodel import SQLModel  # noqa
from app.core.config import settings # noqa

# Every model module must be imported here: a table registers in
# SQLModel.metadata only when its module is loaded, and autogenerate compares
# against that metadata. A model in a new module has to be added to this list.
from app.core.installation import InstallationSetting  # noqa
from app.users.models import User  # noqa
from app.users.preferences import UserPreferences  # noqa
from app.users.copies import CopiedText  # noqa
from app.users.translations import TranslationHistory  # noqa
from app.connectors.models import Connector, ConnectorGrant  # noqa
from app.connectors.declared import DeclaredReference  # noqa
from app.connectors.ssh_keys import SshKey  # noqa
from app.connectors.cloud_accounts import CloudAccount  # noqa
from app.connectors.bookmarks import ReadingBookmark  # noqa
from app.shares.models import AccessRequest, Share, ShareOpen  # noqa
from app.queries.models import QueryDocument  # noqa
from app.notes.models import Note  # noqa
from app.queries.runs import ExecutionRun, StatementRun  # noqa
from app.queries.history import QueryRetention  # noqa
from app.jobs.models import Job, JobWorker  # noqa
from app.services.models import ManagedService  # noqa
from app.metrics.models import MetricsAgent, MetricsConnector, MetricsStoreSetting  # noqa
from app.metrics.dashboards import Dashboard, DashboardGrant  # noqa
from app.pipelines.models import Pipeline  # noqa
from app.pipelines.schedule import PipelineSchedule, ScheduleNote  # noqa
from app.pipelines.models import PipelineSwitch  # noqa
from app.ai.models import (  # noqa
    AgentPreferences,
    AgentRun,
    AgentStep,
    ChatProject,
    Conversation,
    ConversationMessage,
    MessageAttachment,
    ProviderAccount,
    ProviderKey,
)
from app.ai.checkpoints import CHECKPOINT_TABLES  # noqa
from app.ai.quick_chat import QuickConversation, QuickMessage  # noqa
from app.ai.mcp_tokens import McpToken  # noqa
from app.ai.mcp_servers import McpServer  # noqa
from app.search.keep import (  # noqa
    SearchChunk, SearchContentFile, SearchContentScope, SearchKeep, SearchName,
    SearchPassage, SearchVector,
)

target_metadata = SQLModel.metadata


def include_name(name, type_, parent_names):
    """LangGraph creates and migrates its own tables at startup (D139).

    Without this, autogenerate reads them as tables nobody declared and writes
    their removal into the next revision.
    """
    return not (type_ == "table" and name in CHECKPOINT_TABLES)

# other values from the config, defined by the needs of env.py,
# can be acquired:
# my_important_option = config.get_main_option("my_important_option")
# ... etc.


def get_url():
    return str(settings.DATABASE_URL)


def run_migrations_offline():
    """Run migrations in 'offline' mode.

    This configures the context with just a URL
    and not an Engine, though an Engine is acceptable
    here as well.  By skipping the Engine creation
    we don't even need a DBAPI to be available.

    Calls to context.execute() here emit the given string to the
    script output.

    """
    url = get_url()
    context.configure(
        url=url,
        target_metadata=target_metadata,
        literal_binds=True,
        compare_type=True,
        include_name=include_name,
    )

    with context.begin_transaction():
        context.run_migrations()


def run_migrations_online():
    """Run migrations in 'online' mode.

    In this scenario we need to create an Engine
    and associate a connection with the context.

    """
    configuration = config.get_section(config.config_ini_section)
    assert configuration is not None
    configuration["sqlalchemy.url"] = get_url()
    connectable = engine_from_config(
        configuration,
        prefix="sqlalchemy.",
        poolclass=pool.NullPool,
    )

    with connectable.connect() as connection:
        context.configure(
            connection=connection,
            target_metadata=target_metadata,
            compare_type=True,
            include_name=include_name,
        )

        with context.begin_transaction():
            context.run_migrations()


if context.is_offline_mode():
    run_migrations_offline()
else:
    run_migrations_online()
