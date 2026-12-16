"""A source failure nobody expected is written down whole, with the ref its sentence
carries; an expected one is an answer about the source (D184)."""

import logging
import socket
from collections.abc import Callable

import httpx
import psycopg
import pymysql.err
import pytest
from botocore.exceptions import EndpointConnectionError
from cassandra import UnresolvableContactPoints
from confluent_kafka import KafkaError, KafkaException
from kazoo.handlers.threading import KazooTimeoutError
from redis.exceptions import ConnectionError as RedisConnectionError
from redis.exceptions import NoPermissionError, RedisError

from app.adapters.cassandra.session import classify as cassandra_classify
from app.adapters.ftp.client import reduced as ftp_reduced
from app.adapters.kafka.session import reduced as kafka_reduced
from app.adapters.mail.session import _unreached as mail_unreached
from app.adapters.mail.session import reduced as mail_reduced
from app.adapters.mysql.session import classify as mysql_classify
from app.adapters.postgres.session import classify
from app.adapters.protocol import ErrorKind
from app.adapters.rabbitmq.session import _unreachable as rabbitmq_unreachable
from app.adapters.rabbitmq.session import reduced as rabbitmq_reduced
from app.adapters.redis.session import _reduced as redis_reduced
from app.adapters.s3.client import reduced as s3_reduced
from app.adapters.ssh.session import reduced as ssh_reduced
from app.adapters.zookeeper.session import reduced as zookeeper_reduced

SECRET = "hunter2"


def _refs(caplog: pytest.LogCaptureFixture) -> list[str]:
    return [
        str(getattr(record, "ref", ""))
        for record in caplog.records
        if record.levelno == logging.ERROR and record.exc_info is not None
    ]


def test_postgres_answers_the_unexpected_with_the_ref_of_its_log_entry(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)

    kind, message = classify(ValueError(f"password={SECRET}"), fallback_message="Query failed")

    [ref] = _refs(caplog)
    assert kind == "unknown"
    assert message == f"Query failed · ref {ref}"
    assert SECRET not in message


def test_postgres_says_a_permission_it_refused_and_logs_no_fault(
    caplog: pytest.LogCaptureFixture,
) -> None:
    """Reading a table the connection's user may not read is an answer about
    the source (D184), not a failure nobody expected: the sentence names the
    permission, carries no ref and writes no ERROR entry."""
    caplog.set_level(logging.ERROR)

    kind, message = classify(
        psycopg.errors.InsufficientPrivilege(
            f"permission denied for table declaredreference password={SECRET}"
        ),
        fallback_message="Query failed",
    )

    assert (kind, message) == ("auth", "The server does not let this user do that")
    assert SECRET not in message
    assert _refs(caplog) == []


@pytest.mark.parametrize("code", [1044, 1142, 1143, 1227])
def test_mysql_says_a_permission_it_refused(code: int, caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.ERROR)

    kind, message = mysql_classify(
        pymysql.err.OperationalError(code, f"denied password={SECRET}"),
        fallback_message="Query failed",
    )

    assert (kind, message) == ("auth", "The server does not let this user do that")
    assert SECRET not in message
    assert _refs(caplog) == []


def test_mysql_still_says_a_refused_password() -> None:
    kind, message = mysql_classify(
        pymysql.err.OperationalError(1045, "Access denied for user 'reader'@'%'")
    )

    assert (kind, message) == ("auth", "Authentication failed")


def test_postgres_says_an_unreachable_server_and_logs_nothing(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)

    kind, message = classify(psycopg.OperationalError("connection refused"))

    assert (kind, message) == ("network", "Could not reach the database server")
    assert _refs(caplog) == []


def test_redis_answers_the_unexpected_with_a_ref(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)

    expected = redis_reduced(RedisConnectionError("refused"))
    unexpected = redis_reduced(RedisError(f"odd {SECRET}"))

    [ref] = _refs(caplog)
    assert expected.message == "Could not reach the Redis server"
    assert unexpected.message == f"The Redis server could not do that · ref {ref}"


def test_redis_says_a_permission_it_refused_and_logs_no_fault(
    caplog: pytest.LogCaptureFixture,
) -> None:
    caplog.set_level(logging.ERROR)

    denied = redis_reduced(NoPermissionError("NOPERM this user has no permissions"))

    assert denied.error_kind == "auth"
    assert denied.message == "The server does not let this user do that"
    assert _refs(caplog) == []


def test_ssh_answers_the_unexpected_with_a_ref(caplog: pytest.LogCaptureFixture) -> None:
    caplog.set_level(logging.WARNING)

    expected = ssh_reduced(TimeoutError())
    unexpected = ssh_reduced(RuntimeError("odd"))

    [ref] = _refs(caplog)
    assert expected.message == "The server did not answer in time"
    assert unexpected.message == f"The server could not do that · ref {ref}"


UNRESOLVED = socket.gaierror(-2, "Name or service not known")


def _kind_of(reduce: Callable[[], object]) -> ErrorKind:
    answer = reduce()
    if isinstance(answer, tuple):
        kind: ErrorKind = answer[0]
        return kind
    return getattr(answer, "error_kind")  # noqa: B009 - AdapterError or NodeNotFound alike


@pytest.mark.parametrize(
    "reduce",
    [
        pytest.param(lambda: ftp_reduced(UNRESOLVED), id="ftp"),
        pytest.param(
            lambda: kafka_reduced(KafkaException(KafkaError(KafkaError._TIMED_OUT)), []),
            id="kafka",
        ),
        pytest.param(lambda: redis_reduced(RedisConnectionError("refused")), id="redis"),
        pytest.param(
            lambda: s3_reduced(EndpointConnectionError(endpoint_url="http://store:9000/")),
            id="s3",
        ),
        pytest.param(lambda: ssh_reduced(ConnectionRefusedError()), id="ssh"),
        pytest.param(lambda: zookeeper_reduced(KazooTimeoutError()), id="zookeeper"),
        pytest.param(lambda: rabbitmq_reduced(ConnectionRefusedError()), id="rabbitmq-amqp"),
        pytest.param(lambda: rabbitmq_unreachable(httpx.ConnectError("refused")), id="rabbitmq-http"),
        pytest.param(lambda: mail_unreached(UNRESOLVED, "Not reached"), id="mail-unreached"),
        pytest.param(lambda: mail_reduced(ConnectionResetError(), "IMAP"), id="mail-dropped"),
        pytest.param(lambda: cassandra_classify(UnresolvableContactPoints()), id="cassandra"),
    ],
)
def test_an_unreachable_source_is_information_not_a_fault(
    reduce: Callable[[], object], caplog: pytest.LogCaptureFixture
) -> None:
    """A source that is down is the normal state of some connection: its dot
    turns red, and the log says so at INFO, never as the server's own fault."""
    caplog.set_level(logging.DEBUG)

    kind = _kind_of(reduce)

    assert kind in ("network", "timeout")
    assert [r.levelname for r in caplog.records if r.levelno >= logging.WARNING] == []


@pytest.mark.parametrize("name", ["cassandra.cluster", "cassandra.pool", "kazoo.client"])
def test_a_driver_retrying_a_dead_address_is_not_heard(name: str) -> None:
    """Their retry loops log each attempt; the failure is reduced and logged once."""
    assert not logging.getLogger(name).isEnabledFor(logging.ERROR)
