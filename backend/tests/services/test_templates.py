"""What this server may start is a closed set written in code (D80)."""

import pytest

from app.adapters import options as adapter_options
from app.adapters import registry
from app.services.templates import (
    ADDRESS,
    CREDENTIAL_SLOTS,
    SERVICE_TEMPLATES,
    Fixed,
    Generated,
    OwnName,
    Published,
    UnknownServiceTemplate,
    all_templates,
    generated_slots,
    may_run_unprotected,
    may_sign_in_with_key,
    shape_of,
    shapes,
    slots_of,
    template_for,
)


def test_a_key_that_names_no_template_does_not_resolve() -> None:
    """The one door a client's string goes through."""
    with pytest.raises(UnknownServiceTemplate):
        template_for("postgres:18; docker run --privileged")


def test_every_template_is_reachable_by_its_own_key() -> None:
    for template in all_templates():
        assert template_for(template.key) is template


def test_keys_are_unique() -> None:
    keys = [template.key for template in SERVICE_TEMPLATES]

    assert sorted(keys) == sorted(set(keys))


def test_no_image_is_a_moving_target() -> None:
    """`latest` is a statement about the day, not about what will run."""
    for template in SERVICE_TEMPLATES:
        assert ":" in template.image, template.key
        assert not template.image.endswith(":latest"), template.key


def test_every_template_becomes_a_source_type_this_server_has() -> None:
    """A template that named a type nobody registered would be a service
    nobody could connect to."""
    for template in SERVICE_TEMPLATES:
        assert registry.get(template.adapter_type).name == template.adapter_type


def test_every_option_a_template_fills_is_a_field_of_that_adapter() -> None:
    """The connector a service becomes goes through the adapter's own schema,
    so a field the model does not have is a mistake to catch here rather than
    at the moment somebody presses the button.

    Every shape, not only the ordinary one: a template that runs without a
    password fills a different set of fields, and it is the one nothing
    exercises by default."""
    for template in SERVICE_TEMPLATES:
        schema = registry.get(template.adapter_type).options_schema
        known = {
            name
            for variant in adapter_options.variants(schema)
            for name in variant.model_fields
        }

        for shape in shapes(template):
            assert set(shape.connector_options) <= known, template.key


def test_every_slot_a_template_uses_is_one_it_settled() -> None:
    """A value the template refers to and never decided would be a KeyError at
    the worst moment."""
    for template in SERVICE_TEMPLATES:
        settled = set(template.credentials)

        for shape in shapes(template):
            assert slots_of(shape) <= settled, template.key


def test_a_shape_without_a_password_refers_to_none() -> None:
    """What makes "no password" mean no secret settled rather than one made
    and then left out of the container."""
    redis = template_for("redis")
    assert redis.unprotected is not None

    assert slots_of(shape_of(redis, protected=True)) == {"password"}
    assert slots_of(redis.unprotected) == set()


def test_a_template_with_no_unprotected_shape_will_not_be_asked_for_one() -> None:
    for template in SERVICE_TEMPLATES:
        assert may_run_unprotected(template) is (template.unprotected is not None)

    with pytest.raises(ValueError, match="without a password"):
        shape_of(template_for("postgres"), protected=False)


def test_what_is_generated_is_read_off_the_declaration() -> None:
    for template in SERVICE_TEMPLATES:
        assert generated_slots(template) == tuple(
            slot
            for slot in CREDENTIAL_SLOTS
            if isinstance(template.credentials.get(slot), Generated)
        )


def test_the_postgres_template_generates_its_password_and_nothing_else() -> None:
    """The point of the whole registry, stated for the one template there is:
    nobody is asked to invent a password, and nobody may choose the image."""
    postgres = template_for("postgres")

    assert generated_slots(postgres) == ("password",)
    assert postgres.image == "postgres:18"
    assert postgres.container_port == 5432
    assert postgres.command == ()
    assert set(postgres.environment) == {
        "POSTGRES_USER",
        "POSTGRES_PASSWORD",
        "POSTGRES_DB",
    }


def test_the_timescale_template_is_a_postgresql_source_from_the_extension_image() -> None:
    """A database holding an extension is not another kind of database: what
    it holds is discovered while it is open (D119), so the service becomes an
    ordinary PostgreSQL connector.

    And the extension comes with the image rather than being installed into
    PostgreSQL afterwards: its files have to be on the server and its library
    has to be preloaded, neither of which a connection can arrange for itself.
    """
    timescale = template_for("timescaledb")

    assert timescale.adapter_type == "postgres"
    assert timescale.image.startswith("timescale/timescaledb:")
    assert generated_slots(timescale) == ("password",)
    assert timescale.environment["TIMESCALEDB_TELEMETRY"] == Fixed("off")


def test_two_templates_of_one_source_type_settle_the_same_credentials() -> None:
    """Two ways to a PostgreSQL, and a connector filled the same way by both:
    a template that filled fewer fields would be a connection somebody has to
    finish by hand."""
    postgres = template_for("postgres")
    timescale = template_for("timescaledb")

    assert slots_of(shape_of(timescale, protected=True)) == slots_of(
        shape_of(postgres, protected=True)
    )
    assert timescale.connector_options == postgres.connector_options
    assert timescale.choosable == postgres.choosable


def test_the_ssh_template_is_a_server_signed_into_with_a_password_it_made() -> None:
    """An SSH server as a template (D153): the account
    and its password go to the image, and the connector signs in with both.

    Nothing can say the server's key before the container has made one, so
    no field of the template holds it: the job pins what it presents."""
    ssh = template_for("ssh")

    assert ssh.adapter_type == "ssh"
    assert ssh.image.startswith("lscr.io/linuxserver/openssh-server:")
    assert ssh.data_path == "/config"
    assert generated_slots(ssh) == ("password",)
    assert ssh.choosable == frozenset({"user", "password"})
    assert ssh.environment["USER_NAME"] == "user"
    assert ssh.environment["USER_PASSWORD"] == "password"
    assert ssh.environment["PASSWORD_ACCESS"] == Fixed("true")
    assert "host_key" not in ssh.connector_options
    assert may_run_unprotected(ssh) is False


def test_only_the_ssh_server_is_signed_into_with_a_key() -> None:
    """A key is a way into a machine, not into a database (D154)."""
    ssh = template_for("ssh")
    assert ssh.keyed is not None

    assert [t.key for t in SERVICE_TEMPLATES if may_sign_in_with_key(t)] == ["ssh"]
    assert slots_of(ssh.keyed) == {"user", "key_id", "public_key"}
    assert ssh.keyed.environment["PASSWORD_ACCESS"] == Fixed("false")
    assert ssh.keyed.connector_options["auth_method"] == Fixed("key")


@pytest.mark.parametrize(("key", "image", "variable"), [
    ("mysql", "mysql:8.4", "MYSQL_ROOT_PASSWORD"),
    ("mariadb", "mariadb:11.4", "MARIADB_ROOT_PASSWORD"),
])
def test_a_mysql_server_is_signed_into_as_its_root(key: str, image: str, variable: str) -> None:
    """Root, as PostgreSQL's superuser: the server is its owner's whole (D244)."""
    template = template_for(key)

    assert template.image == image
    assert template.adapter_type == "mysql"
    assert template.credentials["user"] == Fixed("root")
    assert template.environment[variable] == "password"
    assert generated_slots(template) == ("password",)
    assert "user" not in template.choosable
    assert not may_run_unprotected(template)


def test_a_clickhouse_server_is_signed_into_as_its_default_user() -> None:
    """The image's own user, managing users and grants: the server is its owner's whole (D280)."""
    template = template_for("clickhouse")

    assert template.image == "clickhouse/clickhouse-server:25.8"
    assert template.adapter_type == "clickhouse"
    assert template.container_port == 8123
    assert template.credentials["user"] == Fixed("default")
    assert template.environment["CLICKHOUSE_PASSWORD"] == "password"
    assert template.environment["CLICKHOUSE_DEFAULT_ACCESS_MANAGEMENT"] == Fixed("1")
    assert generated_slots(template) == ("password",)
    assert "user" not in template.choosable
    assert not may_run_unprotected(template)
    # Sized to the process ceiling every service has (D86), then the image's
    # own entrypoint.
    [shell, flag, script] = template.command
    assert (shell, flag) == (Fixed("bash"), Fixed("-c"))
    assert isinstance(script, Fixed)
    assert "background_schedule_pool_size" in script.value
    assert script.value.endswith("exec /entrypoint.sh")


def test_a_zookeeper_server_asks_for_no_password_and_answers_its_reports() -> None:
    """Access is per znode in ZooKeeper, so there is nothing to settle (D302)."""
    template = template_for("zookeeper")

    assert template.image == "zookeeper:3.9"
    assert template.adapter_type == "zookeeper"
    assert template.container_port == 2181
    assert generated_slots(template) == ()
    assert template.choosable == frozenset()
    assert template.connector_options["auth_method"] == Fixed("anonymous")
    # The words the reports and metrics read (D301), and not the ones that
    # dump every session or reset the counters.
    allowed = template.environment["ZOO_4LW_COMMANDS_WHITELIST"]
    assert isinstance(allowed, Fixed)
    assert set(allowed.value.split(",")) >= {"srvr", "mntr", "cons", "wchs", "conf"}
    assert not {"dump", "wchp", "crst", "srst"} & set(allowed.value.split(","))


def test_a_kafka_broker_asks_for_no_password_and_announces_where_it_is() -> None:
    """A broker answers anybody who reaches it, and a client goes where it says
    it is, so it announces its address on the service network (D311)."""
    template = template_for("kafka")

    assert template.image.startswith("apache/kafka:")
    assert template.adapter_type == "kafka"
    assert template.container_port == 9092
    assert generated_slots(template) == ()
    assert template.choosable == frozenset()
    assert template.connector_options["bootstrap_servers"] == ADDRESS
    start = template.command[-1]
    assert isinstance(start, Fixed)
    assert "KAFKA_ADVERTISED_LISTENERS" in start.value
    assert template.environment["KAFKA_LOG_DIRS"] == Fixed(template.data_path)


def test_a_rabbitmq_broker_publishes_its_management_api_too() -> None:
    """AMQP is the main port; the management API is published beside it for
    the owner's browser, while the connector reaches it by name (D332, D333)."""
    template = template_for("rabbitmq")

    assert template.image.endswith("-management")
    assert template.adapter_type == "rabbitmq"
    assert template.container_port == 5672
    assert generated_slots(template) == ("password",)
    assert template.choosable == frozenset({"password"})
    assert template.unprotected is None
    assert "management_url" not in template.connector_options
    assert [port.container_port for port in template.extra_ports] == [15672]
    assert template.connector_options["browser_url"] == Published("management")
    assert template.connector_options["password"] == "password"
    assert template.environment["RABBITMQ_DEFAULT_PASS"] == "password"
    # Its data is kept under a node name that does not change with the
    # container's hostname.
    assert template.environment["RABBITMQ_NODENAME"] == Fixed("rabbit@localhost")


@pytest.mark.parametrize(("key", "program"), [("valkey", "valkey-server"), ("keydb", "keydb-server")])
def test_a_redis_fork_is_started_as_redis_is(key: str, program: str) -> None:
    """A card of the redis type (D377): a password on the command line, or none."""
    template = template_for(key)

    assert template.adapter_type == "redis"
    assert template.command[0] == Fixed(program)
    assert template.command[-2:] == (Fixed("--requirepass"), "password")
    assert generated_slots(template) == ("password",)
    assert may_run_unprotected(template)
    assert template.unprotected is not None
    assert template.unprotected.command[0] == Fixed(program)
    assert slots_of(template.unprotected) == frozenset()


def test_a_redpanda_broker_announces_its_own_name() -> None:
    """Its image takes no shell, so it is told the name it is reached by (D377)."""
    template = template_for("redpanda")

    assert template.adapter_type == "kafka"
    assert template.image.startswith("redpandadata/redpanda:")
    assert generated_slots(template) == ()
    assert template.connector_options["bootstrap_servers"] == ADDRESS
    assert OwnName(prefix="--advertise-kafka-addr=", suffix=":9092") in template.command


def test_percona_server_is_signed_into_as_its_root() -> None:
    template = template_for("percona")

    assert template.image == "percona/percona-server:8.4"
    assert template.adapter_type == "mysql"
    assert template.credentials["user"] == Fixed("root")
    assert template.environment["MYSQL_ROOT_PASSWORD"] == "password"
    assert not may_run_unprotected(template)


@pytest.mark.parametrize("key", ["citus", "paradedb", "alloydb-omni"])
def test_a_postgres_extension_image_is_an_ordinary_postgres_source(key: str) -> None:
    """As TimescaleDB's: the extension is found while the database is open (D119)."""
    template = template_for(key)

    assert template.adapter_type == "postgres"
    assert template.connector_options == template_for("postgres").connector_options
    assert template.choosable == template_for("postgres").choosable


def test_every_template_is_offered_by_a_card_of_its_type() -> None:
    """A type with cards offers a service only through one of them (D264)."""
    for template in SERVICE_TEMPLATES:
        kind = registry.get(template.adapter_type)
        if kind.faces:
            assert any(template.key in face.templates for face in kind.faces), template.key


def test_a_dragonfly_server_is_started_as_redis_is() -> None:
    """A card of the redis type (D378): a password on the command line, or none."""
    template = template_for("dragonfly")

    assert template.adapter_type == "redis"
    assert template.command[0] == Fixed("dragonfly")
    assert template.command[-2:] == (Fixed("--requirepass"), "password")
    assert may_run_unprotected(template)
    assert template.unprotected is not None
    assert slots_of(template.unprotected) == frozenset()


def test_a_tidb_server_is_given_its_password_as_an_argument_not_in_its_script() -> None:
    """TiDB reads root's password from a file of SQL on its first start; the
    script writing it takes the password as its argument, so the script is a
    constant and the password is quoted for SQL inside it (D378)."""
    template = template_for("tidb")

    assert template.adapter_type == "mysql"
    assert template.entrypoint == ("sh", "-c")
    script, name, password = template.command
    assert isinstance(script, Fixed)
    assert "--initialize-sql-file=" in script.value
    assert "s/'/''/g" in script.value
    assert name == Fixed("tidb")
    assert password == "password"
    assert template.credentials["user"] == Fixed("root")
    # MySQL's lab is spatial columns and triggers, which TiDB has not got.
    assert template.sample_data is False


def test_only_tidb_starts_with_an_entrypoint_of_its_own() -> None:
    assert [t.key for t in SERVICE_TEMPLATES if t.entrypoint] == ["tidb"]


def test_alloydb_omni_fits_the_memory_every_service_is_given() -> None:
    """Omni's own buffer sizing fails initdb under a service's limit (D86, D492)."""
    template = template_for("alloydb-omni")

    assert template.image.startswith("google/alloydbomni:")
    assert template.environment["POSTGRES_INITDB_ARGS"] == Fixed("-c shared_buffers=128MB")
