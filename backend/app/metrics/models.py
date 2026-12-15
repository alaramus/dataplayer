"""What the application database keeps about metrics, and what the API says.

Samples are not here: they live in the store (D126). Agents and the store
setting are here, beside the users who own them.
"""

import uuid
from datetime import datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict
from pydantic import Field as PydanticField
from sqlalchemy import JSON, CheckConstraint, Column, DateTime, Index, LargeBinary, text
from sqlmodel import Field, SQLModel

from app.core.schemas import get_datetime_utc
from app.jobs.models import JobPublic

MAX_AGENT_NAME = 120
MAX_SERIES_PER_REQUEST = 200
DEFAULT_MAX_POINTS = 1000
MAX_POINTS = 5000
MIN_RANGE_SECONDS = 60
MAX_RANGE_SECONDS = 366 * 24 * 3600


class MetricsAgent(SQLModel, table=True):
    """An external agent a person registered, and the key it reports under."""

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    name: str = Field(max_length=MAX_AGENT_NAME)
    key_fingerprint: str = Field(max_length=64, unique=True, index=True)
    key_sealed: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    key_issued_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class MetricsStoreSetting(SQLModel, table=True):
    """Where the installation's metrics store is. One row or none (D126).

    The options are the PostgreSQL adapter's, split the way a connector's are:
    configuration in the clear, secrets encrypted under the connector key (D4).
    """

    __table_args__ = (CheckConstraint("id = 1", name="metrics_store_is_one_row"),)

    id: int = Field(default=1, primary_key=True)
    config: dict[str, Any] = Field(sa_column=Column(JSON, nullable=False))
    secrets: bytes = Field(sa_column=Column(LargeBinary, nullable=False))
    # The service it was started as, when it was started rather than connected.
    service_id: uuid.UUID | None = Field(
        default=None, foreign_key="managedservice.id", ondelete="SET NULL"
    )
    configured_by: uuid.UUID | None = Field(
        default=None, foreign_key="user.id", ondelete="SET NULL"
    )
    configured_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


ReportingInterval = Literal[15, 30, 60, 300]


class MetricsConnector(SQLModel, table=True):
    """Whether a connection reports its own metrics, and how often (D128).

    A row of its own rather than a column of the connector: reporting is about
    dashboards, and a connector knows nothing of them.
    """

    connector_id: uuid.UUID = Field(
        foreign_key="connector.id", primary_key=True, ondelete="CASCADE"
    )
    enabled: bool = Field(default=False)
    interval_seconds: int = Field(default=30)
    changed_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )


class ConnectorReporting(BaseModel):
    connector_id: uuid.UUID
    name: str
    adapter_type: str
    enabled: bool
    interval_seconds: ReportingInterval
    # Only the owner decides whether their database is polled.
    may_change: bool
    last_heard_at: datetime | None = None


class ReportingUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    enabled: bool
    interval_seconds: ReportingInterval = 30


class AgentCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = PydanticField(min_length=1, max_length=MAX_AGENT_NAME)


class AgentUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = PydanticField(min_length=1, max_length=MAX_AGENT_NAME)


class AgentPublic(BaseModel):
    id: uuid.UUID
    name: str
    created_at: datetime
    key_issued_at: datetime
    # When the store last received a sample from it. Null when it never has,
    # or when the store cannot be asked.
    last_heard_at: datetime | None = None


class AgentKey(BaseModel):
    """The key, for the agent's owner to put into the agent's configuration."""

    agent: AgentPublic
    key: str
    # Where the agent sends to: the UDP port of the metrics process.
    udp_port: int


StoreState = Literal["not_configured", "starting", "failed", "ready", "unreachable"]


class StartOffer(BaseModel):
    available: bool
    reason: str | None = None


class StoreStatus(BaseModel):
    state: StoreState
    # Whether the caller is the administrator, the one person who sets the
    # store up (D549, D554).
    may_set_up: bool
    # Whether the caller may ask the administrator to set the store up: anybody
    # but the administrator, while there is no store or its start has failed.
    may_request: bool = False
    # Whether the caller already has an ask waiting.
    requested: bool = False
    # Whether starting TimescaleDB on this server is possible now. Only told to
    # somebody who may set the store up.
    start: StartOffer | None = None
    # The job starting the store, while it runs or after it failed.
    job: JobPublic | None = None
    message: str | None = None


# Open, and the three ways it stops being open. "Fulfilled" is the store being
# set up rather than an answer given in words: setting the store up is the
# administrator's yes, and there is no separate act beside it (D554).
StoreRequestState = Literal["pending", "fulfilled", "declined", "cancelled"]


class MetricsStoreRequest(SQLModel, table=True):
    """Somebody asking the administrator to set the metrics store up (D554).

    Durable like an access request (D61), and for the same reason: the
    administrator may not be signed in when the ask is made, and an ask that
    evaporates with the asker's tab is no ask at all.
    """

    __table_args__ = (
        # One open ask per person. Partial, because the rule is about what is
        # waiting: an ask declined or fulfilled must not stop the person
        # asking again when the store is taken away (D61's reasoning).
        Index(
            "uq_metrics_store_request_pending",
            "requester_id",
            unique=True,
            postgresql_where=text("state = 'pending'"),
        ),
    )

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    requester_id: uuid.UUID = Field(
        foreign_key="user.id", nullable=False, ondelete="CASCADE", index=True
    )
    state: str = Field(default="pending", max_length=16)
    created_at: datetime = Field(
        default_factory=get_datetime_utc,
        sa_column=Column(DateTime(timezone=True), nullable=False),
    )
    answered_at: datetime | None = Field(
        default=None,
        sa_column=Column(DateTime(timezone=True), nullable=True),
    )


class StoreRequestPublic(BaseModel):
    """One ask to set the store up, as the administrator sees it."""

    id: uuid.UUID
    requester_id: uuid.UUID
    requester_email: str
    requester_name: str | None = None
    state: StoreRequestState
    created_at: datetime
    answered_at: datetime | None = None


class TierInfo(BaseModel):
    # "raw", "5m" or "1h": samples as they came, or averages of that width.
    name: str
    width_seconds: int
    kept_seconds: int


class StoreUsage(BaseModel):
    """What the administrator is told about the store before removing it."""

    # Started on this server as a service, or an existing database connected.
    origin: Literal["started", "connected"]
    # Host, port and database; never the credentials.
    address: str
    # Null when the store does not answer.
    bytes: int | None = None
    series: int | None = None
    tiers: list[TierInfo]


class HostRestarts(BaseModel):
    agent_id: uuid.UUID
    agent_name: str
    host: str
    count: int
    first_at: datetime
    last_at: datetime
    # "host": the host booted again. "agent": a new agent process on the same boot.
    cause: Literal["agent", "host"]


class AgentHost(BaseModel):
    """A host one of the caller's agents reports, and what it is (D130)."""

    agent_id: uuid.UUID
    agent_name: str
    host: str
    agent_version: str
    agent_started: datetime
    # When a series of the host was last written. Null when none was.
    last_seen: datetime | None = None
    # The rest is null until the agent has sent what the host is.
    os: str | None = None
    kernel: str | None = None
    arch: str | None = None
    cpus: int | None = None
    cpu_model: str | None = None
    memory_bytes: int | None = None
    booted_at: datetime | None = None
    # Collector name to its interval in seconds.
    collectors: dict[str, int] = PydanticField(default_factory=dict)


class RestartsAnswer(BaseModel):
    """Hosts of the caller's agents that keep restarting (D130)."""

    window_seconds: int
    hosts: list[HostRestarts]


class StoreConnect(BaseModel):
    """An existing TimescaleDB, in the PostgreSQL adapter's options."""

    model_config = ConfigDict(extra="forbid")

    options: dict[str, Any]


class SeriesInfo(BaseModel):
    id: int
    field: str
    label: str
    unit: str
    first_seen: datetime
    last_seen: datetime


class MetricInfo(BaseModel):
    metric: str
    series: list[SeriesInfo]


class HostInfo(BaseModel):
    host: str
    last_seen: datetime
    metrics: list[MetricInfo]
    # Whether it sent a process table in the last day.
    processes: bool = False


class AgentSources(BaseModel):
    agent_id: uuid.UUID
    name: str
    hosts: list[HostInfo]


class ConnectorSources(BaseModel):
    connector_id: uuid.UUID
    name: str
    adapter_type: str
    last_seen: datetime
    metrics: list[MetricInfo]


class MetricsCatalog(BaseModel):
    agents: list[AgentSources]
    connectors: list[ConnectorSources] = PydanticField(default_factory=list)


ProcessLimit = Literal[10, 20, 50, 100, 200]


class ProcessInfo(BaseModel):
    pid: int
    ppid: int
    user: str
    # One letter, as /proc says it: R, S, D, Z, T, I…
    state: str
    # Percent of one core over the agent's last interval; above 100 on several.
    pcpu: float
    # Percent of the host's memory.
    pmem: float
    rss_bytes: int
    started_at: datetime
    # The executable's name; `command` is empty for a kernel thread.
    name: str
    command: str


class ProcessTable(BaseModel):
    # Seconds; null when the host sent no table in the last hour.
    ts: int | None
    # How many processes the host had; the rows are the busiest of them.
    total: int | None = None
    rows: list[ProcessInfo]


class HistoryRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    series_ids: list[int] = PydanticField(min_length=1, max_length=MAX_SERIES_PER_REQUEST)
    # Seconds since the epoch, both ends included.
    start: int = PydanticField(ge=0)
    end: int = PydanticField(ge=0)
    max_points: int = PydanticField(default=DEFAULT_MAX_POINTS, ge=10, le=MAX_POINTS)
    # The dashboard the series are drawn on, when they are read through it.
    dashboard_id: uuid.UUID | None = None


class SeriesHistory(BaseModel):
    series_id: int
    # Raw: [ts, value]. Bucketed: [ts, avg, min, max]. The value is at index 1
    # either way, so a chart need not know which it got.
    points: list[list[float]]


class HistoryAnswer(BaseModel):
    start: int
    end: int
    # Null for raw samples; the width of a bucket otherwise.
    bucket_seconds: int | None
    series: list[SeriesHistory]
