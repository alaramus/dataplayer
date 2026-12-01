"""What this server may start, written here and chosen only by name.

A service built out of whatever a form sends — the image, the command, the
port, a path inside the container, a path on the host to mount — lets a client
that can name an image run anything on the machine.

Here a client names a key from a closed registry and nothing else. Everything
that would be created — the image, the command, every environment key, the
volume, the port inside the container — is in this file, and the only values
that are not are the ones the server itself makes up (D80).
"""

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Literal, get_args

from app.core.translation import N_

# What may stand where a value is expected, in two kinds. A credential belongs
# to one service and is settled before it starts; a placement is settled when
# the service is put somewhere. A client supplies neither.
#
# Two types rather than one so that the environment of a container cannot ask
# for a port that nothing has assigned yet: what may appear where is a
# question mypy answers, not one a build-time check has to.
CredentialSlot = Literal["user", "password", "database", "key_id", "public_key"]
PlacementSlot = Literal["host", "port"]
Slot = CredentialSlot | PlacementSlot

USER: CredentialSlot = "user"
PASSWORD: CredentialSlot = "password"
DATABASE: CredentialSlot = "database"
# One of the requester's own SSH keys (D154): its id is what the connector
# names, its public half what the server is told to trust.
KEY_ID: CredentialSlot = "key_id"
PUBLIC_KEY: CredentialSlot = "public_key"
HOST: PlacementSlot = "host"
PORT: PlacementSlot = "port"

CREDENTIAL_SLOTS: tuple[CredentialSlot, ...] = get_args(CredentialSlot)


@dataclass(frozen=True)
class Fixed:
    """A value written in this file rather than made up for one service.

    A wrapper rather than a bare string so that a constant which happens to
    read like a slot — a template whose database is literally called
    "database" — cannot be mistaken for one.
    """

    value: str


@dataclass(frozen=True)
class Generated:
    """A secret this server makes up, once, for one service.

    It carries nothing. How a secret is made is one rule and lives with the
    code that makes it; a template that could choose its own alphabet would be
    a template that could choose a weak one.
    """


@dataclass(frozen=True)
class FromKey:
    """Read off the SSH key the request names, which is the requester's own.

    Neither written here nor made up: a server that signs in with a key is
    told the public half of one its owner already has (D154).
    """


@dataclass(frozen=True)
class Address:
    """The host and the port together, as `host:port`.

    For a connector whose source names its servers in one field, as Kafka's
    brokers are (D311). A placement like the two it joins, so the environment
    cannot ask for it either.
    """


ADDRESS = Address()


@dataclass(frozen=True)
class ServicePort:
    """A port a service listens on besides its main one (D333).

    Published with it on the loopback, on a host port the runtime picks, and
    named by `key` on the service row and in a `Published` value.
    """

    key: str
    container_port: int
    # What a person reads beside the port on the service's row.
    title: str


@dataclass(frozen=True)
class Published:
    """An extra port as an address on this machine, `scheme://127.0.0.1:port`.

    For what a person's own browser opens rather than what this application
    reaches (D333); empty when the service was not published. A placement, so
    the environment cannot ask for it.
    """

    key: str
    scheme: str = "http"


@dataclass(frozen=True)
class SaltedHash:
    """A credential as its SHA-512 crypt, after a fixed prefix (D351).

    For a server told its first password only as a hash, as ScyllaDB is by
    `--auth-superuser-salted-password=`. The salt is new each time the
    container is made; the server reads the hash only when it makes the
    role, on its first start.
    """

    slot: CredentialSlot
    prefix: str = ""
    # `\$` for each `$`, for an image that passes its arguments through a shell.
    escape_dollars: bool = False


@dataclass(frozen=True)
class OwnName:
    """The container's own name, between a prefix and a suffix (D377).

    For a server that announces where it is and whose image takes no shell to
    work that out as it starts, as Redpanda's does not: the name is what the
    application reaches it by on the service network (D311), and it is the
    server's to decide, not a request's.
    """

    prefix: str = ""
    suffix: str = ""


# Either the name of something decided for this service, a constant, or a
# hash of a credential. Split the same way the slots are: an environment
# value cannot name a placement, and the compiler is what says so.
CredentialValue = CredentialSlot | Fixed | SaltedHash | OwnName
Value = Slot | Fixed | Address | Published


class UnknownServiceTemplate(Exception):
    def __init__(self, key: str) -> None:
        super().__init__(f"Unknown service template: {key}")
        self.key = key


@dataclass(frozen=True)
class Shape:
    """What a container is given, and what the connector to it then says.

    Three things that vary together. A server asked to run without a password
    is not the same container with one value missing: Redis is told
    `redis-server` rather than `redis-server --requirepass …`, and the
    connector it becomes authenticates by a different word. A template that
    said only "the password is optional" would leave all three to be worked
    out somewhere else, which is where they would come apart.
    """

    # What the container is started with, when the image needs more than its
    # own entrypoint. Written as values rather than plain strings because one
    # image takes its password on the command line: `redis-server
    # --requirepass …` is how that image is told, and a template that could
    # only write constants there could not describe it.
    command: tuple[CredentialValue, ...]
    # Every environment key the container gets, and where each value comes
    # from. A key that is not here is not passed.
    environment: Mapping[str, CredentialValue]
    # How the connector this service becomes is filled. The names are the
    # fields of the adapter's own options model, so a connector made from a
    # service goes through the same schema as one somebody typed.
    connector_options: Mapping[str, Value]


@dataclass(frozen=True)
class ServiceTemplate:
    """One approved service: what runs, and what the connector to it becomes.

    Both halves are here on purpose. A template whose container was described
    in one place and whose credentials were described in another can start a
    container with one password and save a connector holding another.
    """

    key: str
    title: str
    description: str
    # Pinned to a version rather than to `latest`: a template is a statement
    # about what will run, and `latest` is a statement about whatever happens
    # to be published on the day somebody presses the button.
    image: str
    # The port the image itself listens on. What it is published as on the
    # host is decided when the service is placed, never here and never by a
    # client.
    container_port: int
    # Where the image keeps its data, and therefore where this service's one
    # named volume is mounted. No path on the host is ever named: a bind mount
    # would let a client reach the host's file system.
    data_path: str
    # How each credential slot is settled: written here, or made up per
    # service. Every slot a template uses must appear, which is what keeps one
    # constant from being written twice and drifting.
    credentials: Mapping[CredentialSlot, Fixed | Generated | FromKey]
    # Which of those a requester may name instead, when they want to. A
    # closed set per template, so a request naming anything else is refused
    # rather than quietly ignored. `password` is on this list where a template
    # has one: a person setting a database up for their own tools may want a
    # password they already know, and what that costs — one encrypted copy on
    # the row until the connector takes it over — is the subject of D88.
    choosable: frozenset[CredentialSlot]
    # Every environment key, every command part and every connector field,
    # for a service that has the credentials this template declares.
    environment: Mapping[str, CredentialValue]
    command: tuple[CredentialValue, ...]
    connector_options: Mapping[str, Value]
    # The source type a ready service becomes.
    adapter_type: str
    # How long this kind of service may reasonably take to become usable, in
    # seconds. Read by whatever waits for it, never by a client.
    startup_timeout_seconds: int
    # What this template becomes when it is asked to run with no password at
    # all, for the images where that is a real configuration rather than a
    # mistake. `None` means there is no such configuration and asking for one
    # is refused: a PostgreSQL that trusts every connection is not a service
    # this server will start.
    unprotected: Shape | None = None
    # What this template becomes when it is signed into with one of its
    # owner's SSH keys rather than a password (D154). `None` for everything
    # that is not a server one signs into with a key.
    keyed: Shape | None = None
    # The ports it listens on besides `container_port`, each published beside
    # it (D333). Never asked for by number: the runtime picks.
    extra_ports: tuple[ServicePort, ...] = ()
    # Whether its type's sample data fits this product: TiDB has none of the
    # spatial columns and triggers MySQL's lab is made of (D378).
    sample_data: bool = True
    # The program the image is started with, in place of its own entrypoint:
    # a shell for TiDB's, whose entrypoint is the server and takes no script
    # that writes its first password (D378). Empty keeps the image's.
    entrypoint: tuple[str, ...] = ()


POSTGRES = ServiceTemplate(
    key="postgres",
    title=N_("PostgreSQL"),
    description=N_(
        "A PostgreSQL server of its own, started on this machine with "
        "credentials nobody has to choose."
    ),
    # The version this project runs itself, so a service made here behaves the
    # way the application's own database does.
    image="postgres:18",
    container_port=5432,
    # The image's own default, and the reason it is stated: the volume must be
    # mounted where the server writes, and that is the image's business rather
    # than a guess.
    data_path="/var/lib/postgresql",
    credentials={
        # Neither of these is a secret and neither is interesting to choose,
        # so both are written where they can be read.
        USER: Fixed("dataplayer"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    # The role, the database and the password are all names in somebody's own
    # server, so they are theirs to choose when they want to. A password left
    # unchosen is still made up here.
    choosable=frozenset({USER, DATABASE, PASSWORD}),
    environment={
        "POSTGRES_USER": USER,
        "POSTGRES_PASSWORD": PASSWORD,
        "POSTGRES_DB": DATABASE,
    },
    command=(),
    adapter_type="postgres",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
    },
    startup_timeout_seconds=120,
)


TIMESCALE = ServiceTemplate(
    key="timescaledb",
    title=N_("TimescaleDB"),
    description=N_(
        "A PostgreSQL server with TimescaleDB already installed in its "
        "database, started on this machine with credentials nobody has to "
        "choose."
    ),
    # The extension's own image rather than PostgreSQL plus a step: the files
    # have to be on the server and the library has to be preloaded before
    # anything can install the extension, and neither is something a
    # connection to a plain PostgreSQL can arrange for itself. The image
    # settles both and creates the extension in the database it makes.
    #
    # The newest pair the compatibility matrix certifies, whose major is the
    # one the ordinary PostgreSQL template runs.
    image="timescale/timescaledb:2.30.0-pg18",
    container_port=5432,
    # As for postgres:18, and for the same reason: the cluster lives in a
    # major-version subdirectory of this, so this is where the volume goes.
    data_path="/var/lib/postgresql",
    credentials={
        USER: Fixed("dataplayer"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({USER, DATABASE, PASSWORD}),
    environment={
        "POSTGRES_USER": USER,
        "POSTGRES_PASSWORD": PASSWORD,
        "POSTGRES_DB": DATABASE,
        # The image reports what it is running to the extension's authors
        # unless it is told not to. A database started for somebody on their
        # own machine is not the place to leave that on.
        "TIMESCALEDB_TELEMETRY": Fixed("off"),
    },
    command=(),
    # An ordinary PostgreSQL connector. Which extensions a database holds is
    # discovered while it is open rather than declared by the type of the
    # connection, so a service that starts with Timescale in it and a database
    # that gains it later are the same thing to everything downstream (D119).
    adapter_type="postgres",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
    },
    # It tunes itself to the machine on first start, on top of initialising a
    # data directory.
    startup_timeout_seconds=120,
)


MYSQL = ServiceTemplate(
    key="mysql",
    title=N_("MySQL"),
    description=N_(
        "A MySQL server of its own, started on this machine with a password "
        "nobody has to choose."
    ),
    # The long-term-support release the source type is tested against.
    image="mysql:8.4",
    container_port=3306,
    data_path="/var/lib/mysql",
    credentials={
        # The server's own root, as PostgreSQL's template signs in as the
        # superuser its image makes: a server started for somebody is theirs
        # whole, accounts and backups included (D243, D240). The image refuses
        # an ordinary user called root, so the name is not theirs to choose.
        USER: Fixed("root"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({DATABASE, PASSWORD}),
    environment={
        "MYSQL_ROOT_PASSWORD": PASSWORD,
        "MYSQL_DATABASE": DATABASE,
    },
    command=(),
    adapter_type="mysql",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
    },
    # It initialises a data directory and restarts once before it listens.
    startup_timeout_seconds=180,
)


MARIADB = ServiceTemplate(
    key="mariadb",
    title=N_("MariaDB"),
    description=N_(
        "A MariaDB server of its own, started on this machine with a password "
        "nobody has to choose."
    ),
    # The long-term-support release the source type is tested against.
    image="mariadb:11.4",
    container_port=3306,
    data_path="/var/lib/mysql",
    credentials={
        # As for MySQL, and for the same reason.
        USER: Fixed("root"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({DATABASE, PASSWORD}),
    environment={
        "MARIADB_ROOT_PASSWORD": PASSWORD,
        "MARIADB_DATABASE": DATABASE,
    },
    command=(),
    # One source type for both servers, which reads which it is (D228).
    adapter_type="mysql",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
    },
    startup_timeout_seconds=180,
)


# The server's schedule pool is 512 threads, which alone is the ceiling on
# processes every service is held to (D86), so it aborts on start. A limit is
# not the template's to raise; the pool is the server's to lower, and only a
# file in config.d keeps it lowered, since a reload of the configuration drops
# a value given on the command line. So the command writes the file and hands
# over to the image's own entrypoint, which sets up the user and the database.
_CLICKHOUSE_START = (
    "printf '%s' '<clickhouse><background_schedule_pool_size>64"
    "</background_schedule_pool_size></clickhouse>' "
    "> /etc/clickhouse-server/config.d/dataplayer.xml && exec /entrypoint.sh"
)

CLICKHOUSE = ServiceTemplate(
    key="clickhouse",
    title=N_("ClickHouse"),
    description=N_(
        "A ClickHouse server of its own, started on this machine with a "
        "password nobody has to choose."
    ),
    # The long-term-support release the source type is tested against.
    image="clickhouse/clickhouse-server:25.8",
    # The HTTP interface, which is all the source type speaks (D267).
    container_port=8123,
    data_path="/var/lib/clickhouse",
    credentials={
        # The image's own `default` user, given the right to manage users and
        # grants, as MySQL's root is: the server is its owner's whole (D280).
        USER: Fixed("default"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({DATABASE, PASSWORD}),
    environment={
        "CLICKHOUSE_USER": USER,
        "CLICKHOUSE_PASSWORD": PASSWORD,
        "CLICKHOUSE_DB": DATABASE,
        "CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT": Fixed("1"),
    },
    command=(Fixed("bash"), Fixed("-c"), Fixed(_CLICKHOUSE_START)),
    adapter_type="clickhouse",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
    },
    startup_timeout_seconds=120,
)

MONGODB = ServiceTemplate(
    key="mongodb",
    title=N_("MongoDB"),
    description=N_(
        "A MongoDB server of its own, started on this machine with a "
        "password nobody has to choose."
    ),
    # The release the source type is tested against, and whose mongosh and
    # database tools its console and backups run (D286, D292).
    image="mongo:8.0",
    container_port=27017,
    data_path="/data/db",
    credentials={
        # The image's first user, made in `admin` with the root role: the
        # server is its owner's whole, as MySQL's root is (D294).
        USER: Fixed("root"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({DATABASE, PASSWORD}),
    environment={
        "MONGO_INITDB_ROOT_USERNAME": USER,
        "MONGO_INITDB_ROOT_PASSWORD": PASSWORD,
        "MONGO_INITDB_DATABASE": DATABASE,
    },
    command=(),
    adapter_type="mongodb",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
        "auth_source": Fixed("admin"),
    },
    startup_timeout_seconds=120,
)

# Everything this server may be asked to start. A tuple rather than a registry
# with a `register` decorator: an adapter type is registered by the module that
# implements a driver, and there is nothing to implement here. A template is
# data, and data that can be added to at runtime is data a test cannot pin
# down.
ZOOKEEPER = ServiceTemplate(
    key="zookeeper",
    title=N_("ZooKeeper"),
    description=N_(
        "A ZooKeeper server of its own, started on this machine, with a lab "
        "of znodes to walk through."
    ),
    # The release the source type is tested against, and whose zkCli its
    # terminal runs (D299).
    image="zookeeper:3.9",
    container_port=2181,
    data_path="/data",
    # ZooKeeper has no password for the server as a whole: access is per
    # znode, by its ACL. Its port is published on the loopback only (D86),
    # as an unprotected Redis's is (D302).
    credentials={},
    choosable=frozenset(),
    environment={
        # The four-letter words the reports and metrics read (D301), and no
        # others: `wchp`, `dump` and the resets stay off.
        "ZOO_4LW_COMMANDS_WHITELIST": Fixed("srvr,mntr,cons,wchs,conf,ruok"),
    },
    command=(),
    adapter_type="zookeeper",
    connector_options={
        "auth_method": Fixed("anonymous"),
        "host": HOST,
        "port": PORT,
    },
    startup_timeout_seconds=60,
)

# One broker that is its own controller. A client goes where the broker
# says it is (D304), so it announces the address it has on the service
# network, read as it starts: what the application and the terminal reach it
# by. The published port reaches the first broker only (D311).
_KAFKA_START = (
    'export KAFKA_ADVERTISED_LISTENERS="PLAINTEXT://$(hostname -i | cut -d" " -f1):9092"; '
    "exec /etc/kafka/docker/run"
)

KAFKA = ServiceTemplate(
    key="kafka",
    title=N_("Kafka"),
    description=N_(
        "A Kafka broker of its own, started on this machine, with a lab of "
        "topics and a consumer group to try the source on."
    ),
    # The release the source type is tested against, and whose tools its
    # terminal runs (D307).
    image="apache/kafka:4.3.2",
    container_port=9092,
    # Owned by the image's user, so the volume mounted here is writable.
    data_path="/var/lib/kafka/data",
    # A broker answers anybody who reaches it; its port is published on the
    # loopback only (D86), as an unprotected Redis's is (D311).
    credentials={},
    choosable=frozenset(),
    environment={
        "KAFKA_NODE_ID": Fixed("1"),
        "KAFKA_PROCESS_ROLES": Fixed("broker,controller"),
        "KAFKA_CONTROLLER_QUORUM_VOTERS": Fixed("1@localhost:9093"),
        "KAFKA_LISTENERS": Fixed("PLAINTEXT://:9092,CONTROLLER://:9093"),
        "KAFKA_LISTENER_SECURITY_PROTOCOL_MAP": Fixed(
            "PLAINTEXT:PLAINTEXT,CONTROLLER:PLAINTEXT"
        ),
        "KAFKA_CONTROLLER_LISTENER_NAMES": Fixed("CONTROLLER"),
        "KAFKA_INTER_BROKER_LISTENER_NAME": Fixed("PLAINTEXT"),
        "KAFKA_LOG_DIRS": Fixed("/var/lib/kafka/data"),
        # One broker: every internal topic has one replica.
        "KAFKA_OFFSETS_TOPIC_REPLICATION_FACTOR": Fixed("1"),
        "KAFKA_TRANSACTION_STATE_LOG_REPLICATION_FACTOR": Fixed("1"),
        "KAFKA_TRANSACTION_STATE_LOG_MIN_ISR": Fixed("1"),
        "KAFKA_SHARE_COORDINATOR_STATE_TOPIC_REPLICATION_FACTOR": Fixed("1"),
        "KAFKA_SHARE_COORDINATOR_STATE_TOPIC_MIN_ISR": Fixed("1"),
        "KAFKA_GROUP_INITIAL_REBALANCE_DELAY_MS": Fixed("0"),
    },
    command=(Fixed("bash"), Fixed("-c"), Fixed(_KAFKA_START)),
    adapter_type="kafka",
    connector_options={
        "auth_method": Fixed("none"),
        "bootstrap_servers": ADDRESS,
    },
    startup_timeout_seconds=90,
)

# AMQP is the main port; the management API is published beside it for the
# owner's browser (D333), while the application reaches it by the container's
# name, the connector leaving its address empty for `http://<host>:15672`
# (D332).
RABBITMQ = ServiceTemplate(
    key="rabbitmq",
    title=N_("RabbitMQ"),
    description=N_(
        "A RabbitMQ broker of its own, started on this machine with a password "
        "nobody has to choose, and a lab of exchanges, queues and a stream."
    ),
    # The release the source type is tested against, and whose rabbitmqadmin
    # its terminal runs (D328).
    image="rabbitmq:4.3.7-management",
    container_port=5672,
    data_path="/var/lib/rabbitmq",
    credentials={USER: Fixed("dataplayer"), PASSWORD: Generated()},
    choosable=frozenset({PASSWORD}),
    environment={
        "RABBITMQ_DEFAULT_USER": USER,
        "RABBITMQ_DEFAULT_PASS": PASSWORD,
        # The data is kept under the node's name, otherwise the container's
        # hostname: a container made again for the same volume would be a new
        # node beside its own data.
        "RABBITMQ_NODENAME": Fixed("rabbit@localhost"),
    },
    command=(),
    adapter_type="rabbitmq",
    connector_options={
        "host": HOST,
        "port": PORT,
        "user": USER,
        "password": PASSWORD,
        "browser_url": Published("management"),
    },
    startup_timeout_seconds=90,
    extra_ports=(
        ServicePort("management", 15672, N_("Management API and its web page")),
    ),
)

REDIS = ServiceTemplate(
    key="redis",
    title=N_("Redis"),
    description=N_(
        "An in-memory key-value server of its own, started on this machine "
        "with a password nobody has to choose."
    ),
    image="redis:8",
    container_port=6379,
    # Where the image writes its snapshots, which is the only state it keeps.
    data_path="/data",
    credentials={PASSWORD: Generated()},
    # A Redis server has no user and no named database — the sixteen it has
    # are numbered — so the password is the only thing anybody could name.
    choosable=frozenset({PASSWORD}),
    # Nothing. The official image has no variable for a password: it is told
    # on the command line, which is the whole reason `command` takes values.
    environment={},
    command=(Fixed("redis-server"), Fixed("--requirepass"), PASSWORD),
    adapter_type="redis",
    connector_options={
        "auth_method": Fixed("password"),
        "host": HOST,
        "port": PORT,
        "password": PASSWORD,
    },
    # It answers as soon as it is up; there is no data directory to build.
    startup_timeout_seconds=60,
    # The one image here that runs without a password as an ordinary
    # configuration rather than as a mistake: no `--requirepass`, nothing to
    # settle, and a connector that says it authenticates with nothing.
    unprotected=Shape(
        command=(Fixed("redis-server"),),
        environment={},
        connector_options={
            "auth_method": Fixed("no_auth"),
            "host": HOST,
            "port": PORT,
        },
    ),
)


SSH = ServiceTemplate(
    key="ssh",
    title=N_("SSH server"),
    description=N_(
        "A Linux machine of its own to reach over SSH, started on this machine "
        "with a password nobody has to choose: its files open in the explorer, "
        "and a terminal opens on it."
    ),
    # The image the development override runs. Its home is `/config`, which is why the volume goes there: the
    # user's files and the server's own keys outlive a restart together.
    image="lscr.io/linuxserver/openssh-server:10.3_p1-r1-ls236",
    container_port=2222,
    data_path="/config",
    credentials={
        USER: Fixed("dataplayer"),
        PASSWORD: Generated(),
        KEY_ID: FromKey(),
        PUBLIC_KEY: FromKey(),
    },
    choosable=frozenset({USER, PASSWORD}),
    environment={
        # The account the image creates. Its ids are the image's defaults, so
        # what is written to the volume belongs to the user who signs in.
        "PUID": Fixed("1000"),
        "PGID": Fixed("1000"),
        "USER_NAME": USER,
        "USER_PASSWORD": PASSWORD,
        "PASSWORD_ACCESS": Fixed("true"),
        # A machine somebody started to try things on: installing a package
        # asks for the same password.
        "SUDO_ACCESS": Fixed("true"),
    },
    command=(),
    adapter_type="ssh",
    # No server key: nothing can know it before the container has made one,
    # so the job pins the one it presents first (D153).
    connector_options={
        "auth_method": Fixed("password"),
        "host": HOST,
        "port": PORT,
        "username": USER,
        "password": PASSWORD,
    },
    # It makes its keys and its user before it listens.
    startup_timeout_seconds=60,
    # Signed into with its owner's key and nothing else: no password is made
    # up, and the image turns password sign-in off. Without a password the
    # image lets its user use `sudo` freely, which inside a machine only that
    # key opens is the machine's owner acting on it.
    keyed=Shape(
        command=(),
        environment={
            "PUID": Fixed("1000"),
            "PGID": Fixed("1000"),
            "USER_NAME": USER,
            "PUBLIC_KEY": PUBLIC_KEY,
            "PASSWORD_ACCESS": Fixed("false"),
            "SUDO_ACCESS": Fixed("true"),
        },
        connector_options={
            "auth_method": Fixed("key"),
            "host": HOST,
            "port": PORT,
            "username": USER,
            "key_id": KEY_ID,
        },
    ),
)


# Cassandra's image has no setting for a password check and makes its first
# superuser with the password `cassandra`. So the command switches the check on
# in the configuration, starts the server through the image's own entrypoint,
# and, once CQL answers, gives that superuser the service's password: on the
# first start with the old one, and never again once the new one signs in.
# The new password reaches cqlsh through a credentials file, never an argument,
# and a quote in a chosen one is doubled for CQL. The heap is held under the
# memory every service is given (D86); the loop ends if the server dies.
# (D351)
_CASSANDRA_START = (
    "sed -i"
    " -e 's/^authenticator: .*/authenticator: PasswordAuthenticator/'"
    " -e 's/^authorizer: .*/authorizer: CassandraAuthorizer/'"
    " -e 's/^materialized_views_enabled: .*/materialized_views_enabled: true/'"
    " /etc/cassandra/cassandra.yaml;"
    " grep -q '^file_cache_size:' /etc/cassandra/cassandra.yaml ||"
    " printf 'file_cache_size: 32MiB\\nnetworking_cache_size: 16MiB\\n' >> /etc/cassandra/cassandra.yaml;"
    " docker-entrypoint.sh cassandra -f & server=$!;"
    " trap 'kill -TERM $server; wait $server; exit 0' TERM INT;"
    " umask 077;"
    " printf '[plain_text_auth]\\nusername = cassandra\\npassword = %s\\n' \"$DP_PASSWORD\" > /tmp/new;"
    " printf '[plain_text_auth]\\nusername = cassandra\\npassword = cassandra\\n' > /tmp/first;"
    " quoted=$(printf '%s' \"$DP_PASSWORD\" | sed \"s/'/''/g\");"
    ' printf "ALTER ROLE cassandra WITH PASSWORD = \'%s\';" "$quoted" > /tmp/alter.cql;'
    " until cqlsh --credentials /tmp/new -e 'SELECT key FROM system.local' >/dev/null 2>&1; do"
    " kill -0 $server 2>/dev/null || exit 1;"
    " cqlsh --credentials /tmp/first -f /tmp/alter.cql >/dev/null 2>&1; sleep 5; done;"
    " rm -f /tmp/first /tmp/alter.cql; unset DP_PASSWORD quoted;"
    " wait $server"
)

CASSANDRA = ServiceTemplate(
    key="cassandra",
    title=N_("Apache Cassandra"),
    description=N_(
        "An Apache Cassandra node of its own, started on this machine with a "
        "password nobody has to choose."
    ),
    # The release the source type is tested against.
    image="cassandra:5.0",
    container_port=9042,
    data_path="/var/lib/cassandra",
    credentials={
        # The image's own first superuser, which is the whole node's (D351).
        USER: Fixed("cassandra"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({PASSWORD}),
    environment={
        "MAX_HEAP_SIZE": Fixed("384M"),
        "HEAP_NEWSIZE": Fixed("96M"),
        # What the JVM takes beside its heap, held too: a container over its
        # memory is killed without a word.
        # One G1 thread per core of the host otherwise, which on a large
        # machine is hundreds of megabytes beside the heap.
        "JVM_EXTRA_OPTS": Fixed(
            "-XX:MaxDirectMemorySize=64M -XX:ReservedCodeCacheSize=48M "
            "-XX:ParallelGCThreads=2 -XX:ConcGCThreads=1 -XX:CICompilerCount=2 "
            "-XX:-AlwaysPreTouch"
        ),
        "DP_PASSWORD": PASSWORD,
    },
    command=(Fixed("bash"), Fixed("-c"), Fixed(_CASSANDRA_START)),
    adapter_type="cassandra",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "user": USER,
        "password": PASSWORD,
    },
    # A JVM, a commit log and a gossip round before CQL answers, then the
    # password changed.
    startup_timeout_seconds=300,
)


SCYLLA = ServiceTemplate(
    key="scylladb",
    title=N_("ScyllaDB"),
    description=N_(
        "A ScyllaDB node of its own, started on this machine with a password "
        "nobody has to choose."
    ),
    image="scylladb/scylla:2026.3",
    container_port=9042,
    data_path="/var/lib/scylla",
    credentials={
        # ScyllaDB makes no first superuser by itself since 2025; this one is
        # named on its command line, with the service's password as a hash.
        USER: Fixed("cassandra"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({PASSWORD}),
    environment={},
    command=(
        # One shard and a memory under what every service is given (D86).
        Fixed("--smp=1"),
        Fixed("--memory=450M"),
        Fixed("--overprovisioned=1"),
        Fixed("--developer-mode=1"),
        Fixed("--authenticator=PasswordAuthenticator"),
        Fixed("--authorizer=CassandraAuthorizer"),
        Fixed("--auth-superuser-name=cassandra"),
        # The image hands its arguments on through a shell, which would read
        # the `$` of the hash (D351).
        SaltedHash(
            PASSWORD, prefix="--auth-superuser-salted-password=", escape_dollars=True
        ),
    ),
    # One source type for both servers, which reads which it is (D340).
    adapter_type="cassandra",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "user": USER,
        "password": PASSWORD,
    },
    startup_timeout_seconds=240,
)


# Products that are another type's server under their own name (D377): each
# is a card of that type, and its template starts the product's own image
# into a connection of the type, the way MariaDB's does for MySQL's (D264).

VALKEY = ServiceTemplate(
    key="valkey",
    title=N_("Valkey"),
    description=N_(
        "A Valkey server of its own, started on this machine with a password "
        "nobody has to choose."
    ),
    image="valkey/valkey:9.0",
    container_port=6379,
    data_path="/data",
    credentials={PASSWORD: Generated()},
    choosable=frozenset({PASSWORD}),
    environment={},
    command=(Fixed("valkey-server"), Fixed("--requirepass"), PASSWORD),
    adapter_type="redis",
    connector_options={
        "auth_method": Fixed("password"),
        "host": HOST,
        "port": PORT,
        "password": PASSWORD,
    },
    startup_timeout_seconds=60,
    # As Redis's, and for the same reason.
    unprotected=Shape(
        command=(Fixed("valkey-server"),),
        environment={},
        connector_options={
            "auth_method": Fixed("no_auth"),
            "host": HOST,
            "port": PORT,
        },
    ),
)

KEYDB = ServiceTemplate(
    key="keydb",
    title=N_("KeyDB"),
    description=N_(
        "A KeyDB server of its own, started on this machine with a password "
        "nobody has to choose."
    ),
    # KeyDB's last release. Its tags are per machine, and the one pinned tag
    # for both is not there, so an ARM machine runs this one emulated.
    image="eqalpha/keydb:x86_64_v6.3.4",
    container_port=6379,
    data_path="/data",
    credentials={PASSWORD: Generated()},
    choosable=frozenset({PASSWORD}),
    environment={},
    # One worker thread: a service is held to one processor (D86).
    command=(
        Fixed("keydb-server"),
        Fixed("--server-threads"),
        Fixed("1"),
        Fixed("--requirepass"),
        PASSWORD,
    ),
    adapter_type="redis",
    connector_options={
        "auth_method": Fixed("password"),
        "host": HOST,
        "port": PORT,
        "password": PASSWORD,
    },
    startup_timeout_seconds=60,
    unprotected=Shape(
        command=(Fixed("keydb-server"), Fixed("--server-threads"), Fixed("1")),
        environment={},
        connector_options={
            "auth_method": Fixed("no_auth"),
            "host": HOST,
            "port": PORT,
        },
    ),
)

# One broker, as Kafka's (D311), announcing the address it is reached by. Its
# image hands the arguments straight to `rpk`, so no shell can read the
# container's address as Kafka's command does; the name is given instead.
REDPANDA = ServiceTemplate(
    key="redpanda",
    title=N_("Redpanda"),
    description=N_(
        "A Redpanda broker of its own, speaking Kafka's protocol, started on "
        "this machine with a lab of topics and a consumer group."
    ),
    image="redpandadata/redpanda:v26.2.7",
    container_port=9092,
    data_path="/var/lib/redpanda/data",
    credentials={},
    choosable=frozenset(),
    environment={},
    command=(
        Fixed("redpanda"),
        Fixed("start"),
        # One core and memory under what every service is given (D86).
        Fixed("--mode=dev-container"),
        Fixed("--smp=1"),
        Fixed("--memory=512M"),
        Fixed("--kafka-addr=0.0.0.0:9092"),
        OwnName(prefix="--advertise-kafka-addr=", suffix=":9092"),
    ),
    adapter_type="kafka",
    connector_options={
        "auth_method": Fixed("none"),
        "bootstrap_servers": ADDRESS,
    },
    startup_timeout_seconds=90,
)

PERCONA = ServiceTemplate(
    key="percona",
    title=N_("Percona Server"),
    description=N_(
        "A Percona Server for MySQL of its own, started on this machine with "
        "a password nobody has to choose."
    ),
    # The long-term-support release, the one MySQL's template runs.
    image="percona/percona-server:8.4",
    container_port=3306,
    data_path="/var/lib/mysql",
    credentials={
        # As for MySQL, and for the same reason.
        USER: Fixed("root"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({DATABASE, PASSWORD}),
    environment={
        "MYSQL_ROOT_PASSWORD": PASSWORD,
        "MYSQL_DATABASE": DATABASE,
    },
    command=(),
    adapter_type="mysql",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
    },
    startup_timeout_seconds=180,
)

# Citus and ParadeDB are PostgreSQL with an extension the image installs, as
# TimescaleDB's is: an ordinary PostgreSQL connection, the extension found
# while it is open (D119).
CITUS = ServiceTemplate(
    key="citus",
    title=N_("Citus"),
    description=N_(
        "A PostgreSQL server with Citus already installed in its database, "
        "started on this machine with credentials nobody has to choose."
    ),
    image="citusdata/citus:14.2",
    container_port=5432,
    data_path="/var/lib/postgresql",
    credentials={
        USER: Fixed("dataplayer"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({USER, DATABASE, PASSWORD}),
    environment={
        "POSTGRES_USER": USER,
        "POSTGRES_PASSWORD": PASSWORD,
        "POSTGRES_DB": DATABASE,
    },
    command=(),
    adapter_type="postgres",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
    },
    startup_timeout_seconds=120,
)

PARADEDB = ServiceTemplate(
    key="paradedb",
    title=N_("ParadeDB"),
    description=N_(
        "A PostgreSQL server with ParadeDB's search already installed in its "
        "database, started on this machine with credentials nobody has to "
        "choose."
    ),
    image="paradedb/paradedb:0.26.7-pg18",
    container_port=5432,
    data_path="/var/lib/postgresql",
    credentials={
        USER: Fixed("dataplayer"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({USER, DATABASE, PASSWORD}),
    environment={
        "POSTGRES_USER": USER,
        "POSTGRES_PASSWORD": PASSWORD,
        "POSTGRES_DB": DATABASE,
    },
    command=(),
    adapter_type="postgres",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
    },
    startup_timeout_seconds=120,
)

# Products that answer as their type does but for a list of what they lack
# (D378): a card of the type each, the differences kept in the adapter.

DRAGONFLY = ServiceTemplate(
    key="dragonfly",
    title=N_("Dragonfly"),
    description=N_(
        "A Dragonfly server of its own, speaking Redis's protocol, started on "
        "this machine with a password nobody has to choose."
    ),
    image="docker.dragonflydb.io/dragonflydb/dragonfly:v2.1.0",
    container_port=6379,
    data_path="/data",
    credentials={PASSWORD: Generated()},
    choosable=frozenset({PASSWORD}),
    environment={},
    # One thread and memory under what every service is given (D86).
    command=(
        Fixed("dragonfly"),
        Fixed("--proactor_threads=1"),
        Fixed("--maxmemory=768mb"),
        Fixed("--requirepass"),
        PASSWORD,
    ),
    adapter_type="redis",
    connector_options={
        "auth_method": Fixed("password"),
        "host": HOST,
        "port": PORT,
        "password": PASSWORD,
    },
    startup_timeout_seconds=60,
    unprotected=Shape(
        command=(
            Fixed("dragonfly"),
            Fixed("--proactor_threads=1"),
            Fixed("--maxmemory=768mb"),
        ),
        environment={},
        connector_options={
            "auth_method": Fixed("no_auth"),
            "host": HOST,
            "port": PORT,
        },
    ),
)

# TiDB has no variable for root's password: it is set by a file of SQL read on
# the first start. The password arrives as the shell's first argument, never in
# the script, and is quoted for SQL there.
_TIDB_START = (
    "p=$(printf '%s' \"$1\" | sed -e 's/\\\\/\\\\\\\\/g' -e \"s/'/''/g\"); "
    "printf \"ALTER USER 'root'@'%%' IDENTIFIED BY '%s';\\n\" \"$p\" > /tmp/init.sql && "
    "exec /tidb-server --store=unistore --path=/var/lib/tidb "
    "--initialize-sql-file=/tmp/init.sql"
)

TIDB = ServiceTemplate(
    key="tidb",
    title=N_("TiDB"),
    description=N_(
        "A single TiDB server of its own on its built-in store, speaking "
        "MySQL's protocol, started on this machine with a password nobody has "
        "to choose."
    ),
    image="pingcap/tidb:v8.5.7",
    container_port=4000,
    data_path="/var/lib/tidb",
    credentials={
        USER: Fixed("root"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({PASSWORD}),
    environment={},
    entrypoint=("sh", "-c"),
    command=(Fixed(_TIDB_START), Fixed("tidb"), PASSWORD),
    adapter_type="mysql",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "user": USER,
        "password": PASSWORD,
    },
    startup_timeout_seconds=120,
    sample_data=False,
)


# Google's PostgreSQL as a container; it takes the official image's settings
# and starts as any PostgreSQL template does (D492).
ALLOYDB_OMNI = ServiceTemplate(
    key="alloydb-omni",
    title=N_("AlloyDB Omni"),
    description=N_(
        "Google's AlloyDB as a container, with its columnar engine and vector "
        "search, started on this machine with credentials nobody has to choose."
    ),
    image="google/alloydbomni:17.10.0",
    container_port=5432,
    data_path="/var/lib/postgresql/data",
    credentials={
        USER: Fixed("dataplayer"),
        DATABASE: Fixed("dataplayer"),
        PASSWORD: Generated(),
    },
    choosable=frozenset({USER, DATABASE, PASSWORD}),
    environment={
        "POSTGRES_USER": USER,
        "POSTGRES_PASSWORD": PASSWORD,
        "POSTGRES_DB": DATABASE,
        # Omni sizes its buffers past a service's memory (D86) and fails in
        # initdb; this smaller pool is written into its configuration.
        "POSTGRES_INITDB_ARGS": Fixed("-c shared_buffers=128MB"),
    },
    command=(),
    adapter_type="postgres",
    connector_options={
        "auth_method": Fixed("user_password"),
        "host": HOST,
        "port": PORT,
        "database": DATABASE,
        "user": USER,
        "password": PASSWORD,
    },
    startup_timeout_seconds=180,
)


# DynamoDB Local (D518). It checks no key, so there is no credential; its port
# is published on the loopback only (D86), as an unprotected Redis's is. Its
# tables are kept in memory: the image's user cannot write a mounted volume,
# so the volume at `data_path` stays empty and a restart empties the server.
DYNAMODB = ServiceTemplate(
    key="dynamodb",
    title=N_("DynamoDB Local"),
    description=N_(
        "Amazon's DynamoDB Local, started on this machine, with a lab of two "
        "tables to read. Its tables live in memory and go when it stops."
    ),
    image="amazon/dynamodb-local:3.1.0",
    container_port=8000,
    data_path="/home/dynamodblocal/data",
    credentials={},
    choosable=frozenset(),
    environment={},
    command=(Fixed("-jar"), Fixed("DynamoDBLocal.jar"), Fixed("-sharedDb"), Fixed("-inMemory")),
    adapter_type="dynamodb",
    connector_options={
        "auth_method": Fixed("local"),
        "endpoint": ADDRESS,
    },
    startup_timeout_seconds=60,
)


# Google's Spanner emulator (D534). It checks nothing and keeps everything in
# memory, so there is no credential and the volume at `data_path` stays empty;
# its REST port is the one the adapter speaks. The lab is made by the adapter,
# the instance `lab` included, since the emulator starts with none.
SPANNER = ServiceTemplate(
    key="spanner",
    title=N_("Spanner emulator"),
    description=N_(
        "Google's Spanner emulator, started on this machine, with a lab of a GoogleSQL "
        "and a PostgreSQL database. It keeps everything in memory, gone when it stops."
    ),
    image="gcr.io/cloud-spanner-emulator/emulator:1.5.59",
    container_port=9020,
    data_path="/data",
    credentials={},
    choosable=frozenset(),
    environment={},
    command=(),
    adapter_type="spanner",
    connector_options={
        "auth": Fixed("emulator"),
        "endpoint": ADDRESS,
        "project": Fixed("lab"),
        "database": Fixed("lab_google"),
    },
    startup_timeout_seconds=60,
)


SERVICE_TEMPLATES: tuple[ServiceTemplate, ...] = (
    POSTGRES,
    TIMESCALE,
    MYSQL,
    MARIADB,
    CLICKHOUSE,
    MONGODB,
    REDIS,
    ZOOKEEPER,
    KAFKA,
    RABBITMQ,
    CASSANDRA,
    SCYLLA,
    SSH,
    VALKEY,
    KEYDB,
    REDPANDA,
    PERCONA,
    CITUS,
    PARADEDB,
    ALLOYDB_OMNI,
    DRAGONFLY,
    TIDB,
    DYNAMODB,
    SPANNER,
)

_BY_KEY = {template.key: template for template in SERVICE_TEMPLATES}


def template_for(key: str) -> ServiceTemplate:
    """The template a key names, or a refusal.

    The one place a string from a client becomes a template. Nothing else
    accepts a key, so there is no second door where a name could resolve
    differently.
    """
    try:
        return _BY_KEY[key]
    except KeyError:
        raise UnknownServiceTemplate(key) from None


def all_templates() -> tuple[ServiceTemplate, ...]:
    return SERVICE_TEMPLATES


def choosable_slots(template: ServiceTemplate) -> tuple[CredentialSlot, ...]:
    """Which of a template's credentials a requester may name themselves.

    In the order the slots are declared in, so a form built from this asks for
    them in the same order every time.
    """
    return tuple(slot for slot in CREDENTIAL_SLOTS if slot in template.choosable)


def shape_of(
    template: ServiceTemplate, *, protected: bool, keyed: bool = False
) -> Shape:
    """What this template runs and becomes: with a password, without one, or
    signed into with one of its owner's keys.

    The one place the three are told apart. Everything downstream — the
    environment, the command, the fields of the connector and which
    credentials there are to settle at all — is read off the shape this
    returns, so there is no second place where "without a password" has to be
    remembered.
    """
    if keyed:
        if template.keyed is None:
            raise ValueError(f"{template.key} cannot be signed into with a key")
        return template.keyed
    if protected:
        return Shape(
            command=template.command,
            environment=template.environment,
            connector_options=template.connector_options,
        )
    if template.unprotected is None:
        raise ValueError(f"{template.key} cannot run without a password")
    return template.unprotected


def shape_for(template: ServiceTemplate, password_mode: str) -> Shape:
    """The shape a service took, from the word its row keeps for how it is
    signed into."""
    return shape_of(
        template, protected=password_mode != "none", keyed=password_mode == "key"
    )


def shapes(template: ServiceTemplate) -> tuple[Shape, ...]:
    """Every shape this template can take, for whatever must hold for all of
    them: that each names a field its adapter has, and settles what it uses."""
    others = (template.unprotected, template.keyed)
    return (
        shape_of(template, protected=True),
        *(shape for shape in others if shape is not None),
    )


def slots_of(shape: Shape) -> frozenset[CredentialSlot]:
    """Which credentials a shape actually refers to.

    Derived rather than declared beside it, so that a shape which stopped
    naming the password stops having one settled — which is exactly what the
    unprotected shape is.
    """
    named: set[CredentialSlot] = set()
    for given in (*shape.command, *shape.environment.values()):
        if isinstance(given, SaltedHash):
            named.add(given.slot)
        elif not isinstance(given, Fixed | OwnName):
            named.add(given)
    for filled in shape.connector_options.values():
        # A placement is settled when the service is put somewhere; only
        # credentials are settled per service.
        if not isinstance(filled, Fixed) and filled in CREDENTIAL_SLOTS:
            named.add(filled)
    return frozenset(named)


def may_run_unprotected(template: ServiceTemplate) -> bool:
    """Whether asking for this one without a password is a thing to offer."""
    return template.unprotected is not None


def may_sign_in_with_key(template: ServiceTemplate) -> bool:
    """Whether this one can be signed into with its owner's SSH key (D154)."""
    return template.keyed is not None


def generated_slots(template: ServiceTemplate) -> tuple[CredentialSlot, ...]:
    """Which of a template's credentials this server makes up.

    Derived from the declaration rather than declared beside it: a list and an
    implementation that can disagree eventually do.
    """
    return tuple(
        slot
        for slot in CREDENTIAL_SLOTS
        if isinstance(template.credentials.get(slot), Generated)
    )
