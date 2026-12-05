from datetime import datetime
from typing import Annotated, Literal

from pydantic import BaseModel, ConfigDict, Field

from app.adapters.content import NodeRepresentation
from app.adapters.frameworks import DetectedFramework
from app.adapters.specializations import (
    TimescaleContinuousAggregate,
    TimescaleHypertable,
)


class BaseNode(BaseModel):
    """Fields every catalog node has, whatever the source.

    There are deliberately only four of them. A plain dict per node lets each
    adapter give a shared key its own meaning — `schema` holding a schema name
    for PostgreSQL and the literal "directory" for an object store. Anything
    beyond these four lives on a node class of its own.
    """

    # Extra keys are rejected rather than ignored: a field belonging to another
    # kind of node must fail loudly, not travel unnoticed.
    model_config = ConfigDict(extra="forbid")

    # Opaque outside the adapter that produced it. PostgreSQL encodes
    # "public" and "public.users"; an object store encodes a prefix.
    id: str
    name: str
    has_children: bool
    # Preferred representation first. Empty means the node can be browsed or
    # acted on but has no content viewer yet.
    representations: list[NodeRepresentation]
    # Whether this node also answers `relation-model`. Said by the source
    # rather than worked out by the client from the kind: a PostgreSQL schema
    # is not describable while its tables are, and among files only the ones
    # that declare their own columns are (D51).
    describable: bool = False
    # Whether this node also answers `node-summary`: how big, since when, what
    # it may be opened as, and what its format states about itself. Said by the
    # source for the reason `describable` is said by it — a client that worked
    # it out from the kind would be deciding what a source can answer (D75).
    summarizable: bool = False


class SchemaNode(BaseNode):
    kind: Literal["schema"] = "schema"
    # What the source calls it, where that is not a schema: a MySQL database
    # is a schema to everything else here (D229), and is named as a database;
    # a Cassandra keyspace is named as a keyspace (D341), a BigQuery dataset
    # as a dataset (D481).
    term: Literal["schema", "database", "keyspace", "dataset"] = "schema"
    is_system: bool = False
    frameworks: list[DetectedFramework] = Field(default_factory=list)


class TableNode(BaseNode):
    kind: Literal["table"] = "table"
    # What the source calls it, where that is not a table: a MongoDB
    # collection is a table to everything else here (D283).
    term: Literal["table", "collection"] = "table"
    # Estimated on purpose: an exact count costs a full scan. The name says so
    # instead of pairing a count with a separate precision flag.
    row_count_estimate: int | None = None
    size_bytes: int | None = None
    is_system: bool = False
    specialization: TimescaleHypertable | None = None


class ViewNode(BaseNode):
    kind: Literal["view"] = "view"
    is_materialized: bool = False
    is_system: bool = False
    specialization: TimescaleContinuousAggregate | None = None


class DirectoryNode(BaseNode):
    kind: Literal["directory"] = "directory"
    modified_at: datetime | None = None
    # The actions this folder admits, where its kind alone does not say: a
    # Spanner instance's Backups folder sits beside its databases and admits
    # none of theirs (D540, D542). None leaves the menu to `applies_to`.
    actions: list[str] | None = None


class BucketNode(BaseNode):
    """An object store's top folder (D381).

    Walked into as a folder is, and a kind of its own because what can be done
    to it is not what can be done to a folder: it is made and removed apart
    from the rest and never renamed. Actions say so by the kinds they apply
    to, which is the one thing a client reads about a ticked node.
    """

    kind: Literal["bucket"] = "bucket"
    created_at: datetime | None = None


class FileNode(BaseNode):
    kind: Literal["file"] = "file"
    has_children: bool = False
    size_bytes: int
    modified_at: datetime | None = None
    # The actions this file admits, where its kind alone does not say: an
    # old version in Google Cloud Storage is read, removed or restored and
    # nothing else (D495). None leaves the menu to `applies_to`.
    actions: list[str] | None = None


class DatasetNode(BaseNode):
    """A tabular member of a container file, such as one sheet of a workbook.

    Deliberately not a file: it has no bytes of its own, so rename, delete and
    download are ruled out by the kinds those actions name, and it needs no
    rule of its own (D51). Its counts are what the container stated when it was
    listed; a container that states none leaves them empty rather than making
    the listing read the whole member to find out.
    """

    kind: Literal["dataset"] = "dataset"
    has_children: bool = False
    row_count: int | None = None
    column_count: int | None = None
    hidden: bool = False


class EntryNode(BaseNode):
    """One member of an archive, which may itself hold others (D53).

    Not a file: it has no bytes on disk of its own, so rename, delete, a new
    folder and an upload are out of it by the kinds those actions name. Not a
    directory either, for the same reason — a folder inside an archive is an
    entry whose `has_children` is true.
    """

    kind: Literal["entry"] = "entry"
    size_bytes: int | None = None
    compressed_bytes: int | None = None
    modified_at: datetime | None = None
    # Listed and never followed: a link written inside a file is still a link.
    is_link: bool = False
    is_encrypted: bool = False


class ReportNode(BaseNode):
    """A named read-only answer a source gives about itself, or a section of them.

    Not a view: there is no relation to describe, no owner and no constraint,
    and the statement behind it lives in this repository rather than on the
    server (D55). The section holding a source's reports is a report with
    children, the way a folder inside an archive is an entry with children.

    `description` is the one line that makes a name like "Processes" mean
    something without opening it; the source writes it, because only the source
    knows what its report answers.
    """

    kind: Literal["report"] = "report"
    description: str | None = None


class DatabaseNode(BaseNode):
    """One numbered key space of a key-value server.

    Not a schema. A schema is a namespace inside one database and several of
    them can be looked at together, because they share a connection and a
    transaction; these are separate key spaces on the same server that share
    nothing but the port, and a key in one is invisible from another. Reusing
    `schema` would be giving one kind two meanings, which is the thing
    `BaseNode` is shaped to prevent.

    It is still a grouping rather than a folder: the number chosen when the
    connection was written says where to start, not where to stay (D91).
    """

    kind: Literal["database"] = "database"
    has_children: bool = True
    # Which one the connection itself names, and therefore the one the catalog
    # opens on. Said by the source, because only the source knows what its
    # connection was written with.
    preferred: bool = False
    # How many keys the server reports in it, or nothing when it reports none.
    # Read from one INFO rather than a DBSIZE per database.
    keys: int | None = None


class KeyNode(BaseNode):
    """One key of a key-value store.

    Not a table, though it is read as rows: a table has columns of its own and
    a relation to describe, and a key has a Redis data type and an expiry
    clock. Reusing `table` here would give one kind two meanings — exactly
    what `BaseNode` is shaped to prevent — and every
    action that names a table would then be offered on a key.

    The prefix a key hangs under is a `directory`: a container of nodes with
    nothing else to say about itself, which is what a namespace is.
    """

    kind: Literal["key"] = "key"
    has_children: bool = False
    # What the server says is in it. A closed set, because it is: Redis has
    # these and no more.
    data_type: Literal["string", "list", "set", "zset", "hash", "stream"]
    # Seconds until it disappears, or nothing when it will not. Read at the
    # moment of listing, and therefore already out of date — which is why it
    # is a caption rather than anything a decision is made from.
    ttl_seconds: int | None = None
    # How many of whatever it holds: characters of a string, fields of a hash,
    # members of a set. One number, because "how big is it" is one question
    # however the answer is counted.
    length: int | None = None


class ZnodeNode(BaseNode):
    """One znode of a ZooKeeper tree, which holds data and children at once.

    Not a key: a key has no children, and a znode's place in the tree is its
    name rather than a separator read into it. Not a directory either, for it
    is opened as well as walked into — the way a workbook is (D298).
    """

    kind: Literal["znode"] = "znode"
    # Bytes of data it holds; ZooKeeper says this with every stat.
    data_length: int = 0
    children: int = 0
    # Gone when the session that made it ends. The owner is in its summary.
    ephemeral: bool = False
    # How many times its data has been written; a write names the one it read.
    version: int = 0
    modified_at: datetime | None = None
    # ZooKeeper's own subtree, /zookeeper: quotas and the ensemble's config.
    is_system: bool = False
    # Whether this connection may read it. Its stat needs READ as well, so an
    # unreadable znode is a name and nothing else (D298).
    readable: bool = True


class TopicNode(BaseNode):
    """One Kafka topic: a log of messages in partitions, read from any position.

    Not a table, though it is read as rows: nothing in it is changed in place,
    it has no columns of its own, and a row is named by where it lies rather
    than by a key (D305).
    """

    kind: Literal["topic"] = "topic"
    has_children: bool = False
    partitions: int = 0
    # The offsets its partitions span, end less start. An upper bound rather
    # than a count: compaction and transaction markers leave gaps.
    messages: int | None = None
    # Kafka's own and its tools': a name that starts with an underscore, as
    # `__consumer_offsets` and `_schemas` do.
    is_system: bool = False


# A group's state, as the catalog shows it: Kafka's two rebalancing states
# are one to anybody reading.
ConsumerGroupState = Literal["stable", "empty", "rebalancing", "dead", "unknown"]


class ConsumerGroupNode(BaseNode):
    """One Kafka consumer group: where its readers stand in what they read (D305)."""

    kind: Literal["consumer_group"] = "consumer_group"
    has_children: bool = False
    state: ConsumerGroupState = "unknown"
    members: int | None = None


class AmqpQueueNode(BaseNode):
    """One RabbitMQ queue: what waits in it and who takes it (D326).

    Not opened for its messages: a queue hands one out and forgets it, so it
    cannot be read without being drained. It is opened as its bindings.
    """

    kind: Literal["amqp_queue"] = "amqp_queue"
    has_children: bool = False
    # classic or quorum, or a plugin's: the broker's own word, an open set.
    queue_type: str
    # running, idle, flow, down: the broker's word as well.
    state: str | None = None
    ready: int | None = None
    unacknowledged: int | None = None
    consumers: int | None = None


class AmqpStreamNode(BaseNode):
    """One RabbitMQ stream: a log kept for its retention, read from any
    position without taking anything from anybody (D326)."""

    kind: Literal["amqp_stream"] = "amqp_stream"
    has_children: bool = False
    messages: int | None = None
    consumers: int | None = None


class ExchangeNode(BaseNode):
    """One RabbitMQ exchange: keeps nothing, routes to what is bound (D326)."""

    kind: Literal["exchange"] = "exchange"
    has_children: bool = False
    # direct, topic, fanout, headers, or a plugin's.
    exchange_type: str
    durable: bool = True
    internal: bool = False
    # The default exchange and the `amq.*` ones every virtual host is made with.
    is_system: bool = False


class SymbolNode(BaseNode):
    """One pair traded on a market, as Binance lists it (D317).

    Holds its feeds; the market view of a symbol is meant to be its first
    representation, so it opens as nothing yet.
    """

    kind: Literal["symbol"] = "symbol"
    has_children: bool = True
    base: str
    quote: str
    # A futures contract's kind: perpetual, a quarter, a stock's perpetual.
    contract_type: str | None = None


# What a market's read-only table is: every symbol's day, every symbol's
# rules, or one symbol's candles, trades or order book.
FeedName = Literal[
    "tickers",
    "symbols",
    "candles",
    "trades",
    "order_book",
    # What a key reads of its own account (D322).
    "balances",
    "positions",
    "open_orders",
    "orders",
    "my_trades",
    "deposits",
    "withdrawals",
    # A symbol watched live (D323).
    "market",
]


class FeedNode(BaseNode):
    """A read-only table of a market (D317).

    Not a `table`: nothing about it can be altered, and its rows are named by
    time or by the exchange's ids rather than by a key.
    """

    kind: Literal["feed"] = "feed"
    has_children: bool = False
    feed: FeedName
    # A candle series' interval, as the exchange spells it: `1m`, `1h`, `1M`.
    interval: str | None = None


# What a Docker container is doing, in one word read from the daemon's state,
# status and health check (D407).
ContainerState = Literal[
    "running",
    "healthy",
    "unhealthy",
    "starting",
    "paused",
    "restarting",
    "stopped",
    "failed",
    "created",
    "removing",
    "dead",
    "unknown",
]


class ContainerNode(BaseNode):
    """One container of a Docker daemon, running or not (D407).

    Holds its logs and its processes; opened itself, it is what the daemon says
    about it. Named by its id, which survives a rename.
    """

    kind: Literal["container"] = "container"
    has_children: bool = False
    state: ContainerState = "unknown"
    # The daemon's own words beside it: "Exited (3) 2 hours ago".
    status: str | None = None
    image: str | None = None
    # The Compose project and service, from the labels Compose writes.
    project: str | None = None
    service: str | None = None
    # Published ports as `host:container/protocol`.
    ports: list[str] = Field(default_factory=list)


class ImageNode(BaseNode):
    """One image of a Docker daemon, by its id; untagged ones too (D407)."""

    kind: Literal["image"] = "image"
    has_children: bool = False
    tags: list[str] = Field(default_factory=list)
    size_bytes: int | None = None
    created_at: datetime | None = None
    # Counted from the containers' image ids: the list of images leaves it out.
    containers: int = 0


class VolumeNode(BaseNode):
    """One volume of a Docker daemon, by its name (D407)."""

    kind: Literal["volume"] = "volume"
    has_children: bool = False
    driver: str
    created_at: datetime | None = None
    containers: int = 0


# Docker's own three, the ones a Compose project made, and anybody else's.
NetworkKind = Literal["built_in", "compose", "user"]


class NetworkNode(BaseNode):
    """One network of a Docker daemon, by its id (D407)."""

    kind: Literal["network"] = "network"
    has_children: bool = False
    driver: str
    scope: str | None = None
    internal: bool = False
    network_kind: NetworkKind = "user"
    containers: int = 0


class KubeObjectNode(BaseNode):
    """One object of a Kubernetes cluster, of any kind it serves (D465).

    One class for every kind, custom ones included: what tells a Pod from a
    Deployment is `object_kind`, as the cluster names it, and what the row says
    beside the name is the cluster's own table, read as `summary`.
    """

    kind: Literal["k8s_object"] = "k8s_object"
    has_children: bool = False
    object_kind: str
    # None for a cluster-scoped object.
    namespace: str | None = None
    # The first columns of the cluster's table after the name: "1/1 · Running".
    summary: str | None = None
    created_at: datetime | None = None
    # The actions this object admits by its kind and the cluster's RBAC (D467).
    # One node kind stands for every kind of the cluster, so the menu cannot
    # judge a tick by `applies_to` alone; None leaves it to `applies_to`.
    actions: list[str] | None = None


class RoutineNode(BaseNode):
    """A function or procedure kept in a warehouse, read as its definition (D486).

    Not a view: nothing in it is read as rows, and a table function takes
    arguments a page could not give. Not a file either; it has no bytes. Its
    content is the statement that would make it again.
    """

    kind: Literal["routine"] = "routine"
    has_children: bool = False
    # What the source says it is beside the name: "Function · SQL".
    summary: str | None = None


class MlModelNode(BaseNode):
    """A trained model kept in a warehouse, read as what it was made with (D486)."""

    kind: Literal["ml_model"] = "ml_model"
    has_children: bool = False
    # The model's type as the source names it: "LINEAR_REGRESSION".
    summary: str | None = None


class BackupNode(BaseNode):
    """A copy of a database the source keeps inside itself, restored from there (D540).

    Not a file: its bytes are the source's and are never read through here.
    Its facts travel on the node so the catalog can say them beside the name.
    """

    kind: Literal["backup"] = "backup"
    has_children: bool = False
    database: str | None = None
    state: str | None = None
    size_bytes: int | None = None
    version_time: datetime | None = None
    expire_time: datetime | None = None
    created_at: datetime | None = None
    encryption: str | None = None
    # What the source says beside the name: "bk_google · READY".
    summary: str | None = None


class BackupScheduleNode(BaseNode):
    """When the source backs a database up by itself, and for how long it keeps each (D542)."""

    kind: Literal["backup_schedule"] = "backup_schedule"
    has_children: bool = False
    database: str | None = None
    # Crontab text, read in UTC: "0 3 * * *".
    cron: str | None = None
    retention_seconds: int | None = None
    incremental: bool = False
    updated_at: datetime | None = None
    # What the source says beside the name: "bk_google · 0 3 * * * UTC".
    summary: str | None = None


# Adding a kind means adding a class here. The friction is intended: a key can
# be added to a dict silently, a class cannot.
CatalogNode = Annotated[
    SchemaNode
    | TableNode
    | ViewNode
    | DirectoryNode
    | BucketNode
    | FileNode
    | DatasetNode
    | EntryNode
    | ReportNode
    | DatabaseNode
    | KeyNode
    | ZnodeNode
    | TopicNode
    | ConsumerGroupNode
    | AmqpQueueNode
    | AmqpStreamNode
    | ExchangeNode
    | SymbolNode
    | FeedNode
    | ContainerNode
    | ImageNode
    | VolumeNode
    | NetworkNode
    | KubeObjectNode
    | RoutineNode
    | MlModelNode
    | BackupNode
    | BackupScheduleNode,
    Field(discriminator="kind"),
]


# The kinds themselves, as a closed set. A route needs to speak about the kind
# of a node without holding one — deciding which actions a directory admits,
# for instance — and a bare string there would let a typo through silently.
# The test that this matches the union keeps the two from drifting apart.
NodeKind = Literal[
    "schema",
    "table",
    "view",
    "directory",
    "bucket",
    "file",
    "dataset",
    "entry",
    "report",
    "database",
    "key",
    "znode",
    "topic",
    "consumer_group",
    "amqp_queue",
    "amqp_stream",
    "exchange",
    "symbol",
    "feed",
    "container",
    "image",
    "volume",
    "network",
    "k8s_object",
    "routine",
    "ml_model",
    "backup",
    "backup_schedule",
]


# How a node may be opened from somewhere other than its catalog: the catalog
# pointing at it, what it prefers to be read as, its rows, its structure, or
# what it is. One closed set for everybody who opens a node from elsewhere —
# the agent and the search — so the workspace understands one list (D197).
NodeView = Literal["catalog", "preferred", "rows", "structure", "summary"]
