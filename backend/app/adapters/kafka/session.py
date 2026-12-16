"""How this application talks to a Kafka cluster, and nothing about what for.

confluent-kafka is synchronous and runs librdkafka's threads of its own, so a
whole operation — make the clients, ask, close them — is one call into the
thread pool (D304). A client per operation, as ZooKeeper has a session per
operation: a client kept open holds connections to every broker for nobody.

librdkafka's messages name the brokers they failed on, so none of them cross
this boundary.
"""

import asyncio
import logging
import os
import time
from collections.abc import Callable
from functools import cache
from typing import Any

from starlette.concurrency import run_in_threadpool
lazy from confluent_kafka import Consumer, KafkaError, KafkaException, Producer
lazy from confluent_kafka.admin import AdminClient

from app.adapters.cloud import CloudAccess, IssuedSecret
from app.adapters.kafka.options import (
    MECHANISMS,
    KafkaAwsMskIam,
    KafkaNoAuth,
    KafkaOauthOidc,
    KafkaOptions,
)
from app.adapters.protocol import (
    AdapterError,
    ConnectionCheckResult,
    ErrorKind,
    NodeNotFound,
)
from app.core.logs import record_failure, with_ref
from app.core.translation import say

logger = logging.getLogger(__name__)


class _DriverLog:
    """librdkafka's own lines, at debug: it writes one per broker per retry, at
    error, for a failure `reduced` already logs once."""

    _log = logging.getLogger(__name__ + ".librdkafka")

    def log(self, level: int, message: str, *args: Any) -> None:
        del level
        self._log.debug(message, *args)


_driver_log = _DriverLog()

# What one request to the cluster may cost.
TIMEOUT_SECONDS = 5.0

# How long a block of messages may take to be acknowledged.
SEND_SECONDS = 30.0

# Never joined and never committed: a page assigns partitions to itself
# (D306). The id is still required by the client.
BROWSING_GROUP = "dataplayer-browse"


class KafkaClients:
    """The clients of one operation, made when first asked for."""

    def __init__(self, config: dict[str, Any]) -> None:
        self._config = config
        self._admin: AdminClient | None = None
        self._consumer: Consumer | None = None
        self._producer: Producer | None = None
        # What librdkafka reported while the operation ran: a refused password
        # arrives here, and the request itself only times out.
        self.errors: list[KafkaError] = []

    def _on_error(self, error: KafkaError) -> None:
        self.errors.append(error)

    def admin(self) -> AdminClient:
        if self._admin is None:
            self._admin = AdminClient(self._config, error_cb=self._on_error)
        return self._admin

    def consumer(self) -> Consumer:
        if self._consumer is None:
            self._consumer = Consumer(
                {
                    **self._config,
                    "error_cb": self._on_error,
                    "group.id": BROWSING_GROUP,
                    "enable.auto.commit": False,
                    "enable.auto.offset.store": False,
                    # Said when a partition is read to its end, so a page does
                    # not wait for a message that is not coming.
                    "enable.partition.eof": True,
                    # Read committed: an aborted transaction's messages are
                    # not part of the topic anybody else reads.
                    "isolation.level": "read_committed",
                }
            )
        return self._consumer

    def producer(self) -> Producer:
        if self._producer is None:
            self._producer = Producer(
                {
                    **self._config,
                    "error_cb": self._on_error,
                    # Sent once each and acknowledged by every in-sync
                    # replica: a message a person sent is not lost to a retry.
                    "enable.idempotence": True,
                    "acks": "all",
                    "linger.ms": 5,
                    "message.timeout.ms": int(SEND_SECONDS * 1000),
                }
            )
        return self._producer

    def serve_callbacks(self) -> None:
        """Have librdkafka hand over what it reported; an admin client says
        nothing until it is polled."""
        if self._admin is not None:
            self._admin.poll(0)

    def close(self) -> None:
        if self._consumer is not None:
            try:
                self._consumer.close()
            except Exception:  # noqa: BLE001 - closing a consumer that failed
                logger.debug("Kafka consumer did not close cleanly", exc_info=True)
        # An admin client and a producer have no close; dropping them ends
        # their threads. A producer is flushed by whoever sent with it.
        self._admin = None
        self._consumer = None
        self._producer = None


# A token is asked again this long before it expires.
RENEW_SECONDS = 120.0


def _on(loop: asyncio.AbstractEventLoop) -> bool:
    """Whether this thread is running `loop`."""
    try:
        return asyncio.get_running_loop() is loop
    except RuntimeError:
        return False


class KafkaSession:
    """A way to reach one Kafka cluster, opened per operation."""

    def __init__(self, options: KafkaOptions, cloud: CloudAccess | None = None) -> None:
        self._options = options
        # Asked for MSK's token before a run, and again by a client that
        # outlives it (D449).
        self._cloud = cloud

    @property
    def options(self) -> KafkaOptions:
        return self._options

    def config(self, token: IssuedSecret | None = None) -> dict[str, Any]:
        """librdkafka's settings; `token` is MSK's, issued by `run` beforehand."""
        options = self._options
        settings = options.tls()
        sasl = not isinstance(options, KafkaNoAuth)
        protocol = {
            (False, False): "PLAINTEXT",
            (True, False): "SSL",
            (False, True): "SASL_PLAINTEXT",
            (True, True): "SASL_SSL",
        }[(settings.enabled, sasl)]
        config: dict[str, Any] = {
            "bootstrap.servers": options.bootstrap_servers,
            "security.protocol": protocol,
            "client.id": "dataplayer",
            "socket.connection.setup.timeout.ms": int(TIMEOUT_SECONDS * 1000),
            "logger": _driver_log,
        }
        if settings.enabled:
            # librdkafka takes every PEM inline, so nothing is written (D446).
            config["enable.ssl.certificate.verification"] = settings.verifies
            config["ssl.endpoint.identification.algorithm"] = (
                "https" if settings.mode == "verify_full" else "none"
            )
            if settings.ca is not None:
                config["ssl.ca.pem"] = settings.ca
            elif os.name != "nt":
                # Windows builds read the system store by default; elsewhere
                # librdkafka is told to find the system's bundle itself.
                config["ssl.ca.location"] = "probe"
            if settings.client_certificate is not None and settings.client_key is not None:
                config["ssl.certificate.pem"] = settings.client_certificate
                config["ssl.key.pem"] = settings.client_key
        if isinstance(options, KafkaAwsMskIam):
            if token is None:
                raise AdapterError("config", say("MSK's token was not asked for before connecting"))
            config["sasl.mechanism"] = "OAUTHBEARER"
            config["oauth_cb"] = self._renewing(token)
        elif isinstance(options, KafkaOauthOidc):
            config["sasl.mechanism"] = "OAUTHBEARER"
            config["sasl.oauthbearer.method"] = "oidc"
            config["sasl.oauthbearer.token.endpoint.url"] = options.token_endpoint
            config["sasl.oauthbearer.client.id"] = options.client_id
            config["sasl.oauthbearer.client.secret"] = options.client_secret.get_secret_value()
            if options.scope:
                config["sasl.oauthbearer.scope"] = options.scope
        elif not isinstance(options, KafkaNoAuth):
            config["sasl.mechanism"] = MECHANISMS[options.auth_method]
            config["sasl.username"] = options.user
            config["sasl.password"] = options.password.get_secret_value()
        return config

    def _renewing(self, first: IssuedSecret) -> Callable[[str], tuple[str, float]]:
        """librdkafka's token callback, called again before the token expires.

        Called on librdkafka's thread inside a poll, which runs in the thread
        pool: a token about to expire is asked of the event loop from there.
        Never on the loop's own thread, which would wait for itself.
        """
        options = self._options
        assert isinstance(options, KafkaAwsMskIam)
        loop = asyncio.get_running_loop()
        current = [first]

        def token(_config: str) -> tuple[str, float]:
            found = current[0]
            expires = found.expires_at if found.expires_at is not None else time.time() + 900
            if expires - time.time() < RENEW_SECONDS and not _on(loop):
                found = asyncio.run_coroutine_threadsafe(
                    options.token(self._cloud), loop
                ).result(TIMEOUT_SECONDS)
                current[0] = found
                expires = found.expires_at if found.expires_at is not None else time.time() + 900
            return found.value, expires

        return token

    async def _token(self) -> IssuedSecret | None:
        options = self._options
        return await options.token(self._cloud) if isinstance(options, KafkaAwsMskIam) else None

    async def run[T](self, work: Callable[[KafkaClients], T], node_id: str = "") -> T:
        """`work` with clients of its own, in the thread pool, failures reduced."""
        config = self.config(await self._token())
        return await run_in_threadpool(self._run, work, node_id, config)

    def _run[T](self, work: Callable[[KafkaClients], T], node_id: str, config: dict[str, Any]) -> T:
        clients = KafkaClients(config)
        try:
            return work(clients)
        except NodeNotFound, AdapterError, ValueError:
            raise
        except KafkaException as failure:
            error = failure.args[0] if failure.args else None
            if isinstance(error, KafkaError) and error.code() in _missing():
                raise NodeNotFound(node_id) from None
            clients.serve_callbacks()
            raise reduced(failure, clients.errors) from None
        finally:
            clients.close()

    async def check(self) -> ConnectionCheckResult:
        """Ask the cluster for its brokers, in words that name no address."""
        started = time.perf_counter()
        try:
            await self.run(lambda clients: describe_cluster(clients))
        except AdapterError as failure:
            return _refused(failure.error_kind, failure.message)
        elapsed = int((time.perf_counter() - started) * 1000)
        return ConnectionCheckResult(
            ok=True, message=say("Connection successful"), latency_ms=elapsed
        )


def describe_cluster(clients: KafkaClients) -> Any:
    return clients.admin().describe_cluster(request_timeout=TIMEOUT_SECONDS).result()


@cache
def _missing() -> frozenset[int]:
    return frozenset({
        KafkaError.UNKNOWN_TOPIC_OR_PART,
        KafkaError.GROUP_ID_NOT_FOUND,
    })


@cache
def _auth() -> frozenset[int]:
    return frozenset({
        KafkaError._AUTHENTICATION,
        KafkaError.SASL_AUTHENTICATION_FAILED,
        KafkaError.ILLEGAL_SASL_STATE,
        KafkaError.UNSUPPORTED_SASL_MECHANISM,
    })


@cache
def _denied() -> frozenset[int]:
    return frozenset({
        KafkaError.TOPIC_AUTHORIZATION_FAILED,
        KafkaError.GROUP_AUTHORIZATION_FAILED,
        KafkaError.CLUSTER_AUTHORIZATION_FAILED,
    })


# Asked for something the cluster will not do, by its own rules.
@cache
def _refused_codes() -> frozenset[int]:
    return frozenset({
        KafkaError.INVALID_CONFIG,
        KafkaError.INVALID_REPLICATION_FACTOR,
        KafkaError.TOPIC_EXCEPTION,
        KafkaError.POLICY_VIOLATION,
        KafkaError.NON_EMPTY_GROUP,
        KafkaError.INVALID_REQUEST,
        KafkaError.TOPIC_DELETION_DISABLED,
    })


@cache
def _unreachable() -> frozenset[int]:
    return frozenset({
        KafkaError._TRANSPORT,
        KafkaError._ALL_BROKERS_DOWN,
        KafkaError._RESOLVE,
        KafkaError._TIMED_OUT,
        KafkaError.REQUEST_TIMED_OUT,
    })


def _refused(kind: ErrorKind, message: str) -> ConnectionCheckResult:
    return ConnectionCheckResult(ok=False, message=message, error_kind=kind)


def reduced(failure: BaseException, reported: list[KafkaError]) -> AdapterError:
    """The driver's failure as a kind and a sentence of this repository's.

    What librdkafka reported along the way is read first: a refused password
    or certificate is said there, while the request that failed only says it
    timed out. Logged on the server, never passed on (D184).
    """
    errors = [*reported]
    if failure.args and isinstance(failure.args[0], KafkaError):
        errors.append(failure.args[0])
    known = _known({error.code() for error in errors})
    if known is not None:
        logger.info("Kafka failed: %r; reported %r", failure, reported)
        return known
    ref = record_failure(logger, "Kafka: an unexpected failure", failure)
    return AdapterError(
        "unknown", with_ref(say("The Kafka cluster could not do that"), ref)
    )


def _known(codes: set[int]) -> AdapterError | None:
    if codes & _auth():
        return AdapterError("auth", say("This connection was refused by the cluster"))
    if KafkaError._SSL in codes:
        return AdapterError(
            "network", say("The brokers' certificates could not be verified")
        )
    if codes & _denied():
        return AdapterError("auth", say("This connection may not do that"))
    if codes & _unreachable():
        return AdapterError("network", say("Could not reach the Kafka cluster"))
    if codes & {KafkaError.MSG_SIZE_TOO_LARGE, KafkaError.RECORD_LIST_TOO_LARGE}:
        return AdapterError(
            "config", say("The message is larger than the topic accepts")
        )
    if codes & {KafkaError.TOPIC_ALREADY_EXISTS}:
        return AdapterError("config", say("A topic with that name already exists"))
    if codes & _refused_codes():
        return AdapterError("config", say("The Kafka cluster refused that"))
    if (
        KafkaError.INVALID_PARTITIONS in codes
        or KafkaError.OFFSET_OUT_OF_RANGE in codes
    ):
        return AdapterError("config", say("The Kafka cluster refused that"))
    return None
