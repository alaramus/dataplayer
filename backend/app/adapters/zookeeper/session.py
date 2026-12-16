"""How this application talks to a ZooKeeper server, and nothing about what for.

kazoo is synchronous and runs threads of its own, so a whole operation — open
a session, do the work, close it — is one call into the thread pool rather than
one per request (D297). A session per operation, as Redis has one: a znode is
a handful of round trips, and a session kept open would be an ephemeral
lifetime on the server for nobody.

kazoo's own message names the address it failed on, so none of it crosses
this boundary.
"""

import logging
import time
import warnings
from collections.abc import Callable
from typing import Any
from urllib.parse import unquote

from starlette.concurrency import run_in_threadpool
lazy from kazoo.client import KazooClient
lazy from kazoo.exceptions import (
    AuthFailedError,
    BadVersionError,
    InvalidACLError,
    KazooException,
    NoAuthError,
    NodeExistsError,
    NoNodeError,
    NotEmptyError,
    ZookeeperError,
)
lazy from kazoo.handlers.threading import KazooTimeoutError

from app.adapters.actions import ActionRefused
from app.adapters.content import ContentConflict
from app.adapters.protocol import (
    AdapterError,
    ConnectionCheckResult,
    ErrorKind,
    NodeNotFound,
)
from app.adapters.tls import TlsFiles, name_not_verifiable
from app.adapters.tunnels import TunnelAccess, reach
from app.adapters.zookeeper.options import (
    ZookeeperDigest,
    ZookeeperOptions,
    chroot_problem,
)
from app.core.logs import record_failure, with_ref
from app.core.translation import say

logger = logging.getLogger(__name__)

# kazoo logs every refused or unresolved attempt of its retry loop at warning
# level; the failure is reduced and logged once below.
logging.getLogger("kazoo.client").setLevel(logging.CRITICAL)

# kazoo warns when the chroot is missing; the connection check already says so
# as a config error. A filter rather than catch_warnings around start(), which
# swaps global state under the thread pool's concurrent sessions.
warnings.filterwarnings("ignore", message="No chroot path exists", module="kazoo.client")

# What opening a session and one call may cost.
TIMEOUT_SECONDS = 5.0


class ZookeeperSession:
    """A way to reach one ZooKeeper server, opened per operation."""

    def __init__(
        self, options: ZookeeperOptions, tunnels: TunnelAccess | None = None
    ) -> None:
        self._options = options
        self._tunnels = tunnels

    @property
    def options(self) -> ZookeeperOptions:
        return self._options

    async def run[T](self, work: Callable[[KazooClient], T], node_id: str = "") -> T:
        """`work` on a session of its own, in the thread pool, failures reduced.

        A missing znode is an answer (404) and a changed version a conflict,
        so both pass through as this repository's own exceptions; anything
        else the driver raises is reduced to a kind and a sentence.
        """
        host, port = await reach(
            self._tunnels,
            self._options.ssh_tunnel,
            self._options.host,
            self._options.port,
        )
        return await run_in_threadpool(self._run, f"{host}:{port}", work, node_id)

    def _run[T](
        self, address: str, work: Callable[[KazooClient], T], node_id: str
    ) -> T:
        client = self._client(address)
        try:
            client.start(timeout=TIMEOUT_SECONDS)
            return work(client)
        except NodeNotFound, ContentConflict, AdapterError, ActionRefused, ValueError:
            raise
        except NoNodeError:
            raise NodeNotFound(node_id) from None
        except BadVersionError:
            raise ContentConflict() from None
        except (KazooException, KazooTimeoutError, OSError) as failure:
            raise reduced(failure) from None
        finally:
            _close(client)

    async def held(self) -> KazooClient:
        """A session kept open for watches (D303), which reconnects by itself.

        The only one this source keeps: the first connection fails fast, as a
        request's would, and a dropped one is tried again for as long as the
        watch is wanted.
        """
        host, port = await reach(
            self._tunnels,
            self._options.ssh_tunnel,
            self._options.host,
            self._options.port,
        )
        return await run_in_threadpool(self._held, f"{host}:{port}")

    def _held(self, address: str) -> KazooClient:
        client = self._client(address, held=True)
        try:
            client.start(timeout=TIMEOUT_SECONDS)
        except (KazooException, KazooTimeoutError, OSError) as failure:
            _close(client)
            raise reduced(failure) from None
        return client

    def _client(self, address: str, *, held: bool = False) -> KazooClient:
        options = self._options
        auth: list[tuple[str, str]] = []
        if isinstance(options, ZookeeperDigest):
            auth.append(
                ("digest", f"{options.user}:{options.password.get_secret_value()}")
            )
        settings = options.tls()
        # kazoo checks the name it dialled, a tunnel's loopback (D448).
        name_not_verifiable(settings, options.ssh_tunnel)
        # Read at every connect and every reconnection, so the files live as
        # long as the client and go when it closes (D447).
        files = TlsFiles(settings) if settings.enabled else None
        client = KazooClient(
            hosts=address + options.chroot,
            timeout=TIMEOUT_SECONDS,
            # One attempt: a person is waiting on the answer, and the retries
            # kazoo would make are a minute of silence about a wrong address.
            connection_retry=(
                {"max_tries": -1, "max_delay": 30} if held else {"max_tries": 0, "max_delay": 1}
            ),
            command_retry={"max_tries": 0},
            auth_data=auth or None,
            use_ssl=settings.enabled,
            verify_certs=settings.verifies,
            check_hostname=settings.mode == "verify_full",
            ca=str(files.ca) if files is not None and files.ca and settings.verifies else None,
            certfile=str(files.certificate) if files is not None and files.certificate else None,
            keyfile=str(files.key) if files is not None and files.key else None,
            read_only=False,
        )
        setattr(client, _FILES, files)
        return client

    async def check(self) -> ConnectionCheckResult:
        """Open a session and read the root, in words that name no address."""
        started = time.perf_counter()
        try:
            # Below a root path that is not there, the root reads as absent
            # rather than failing; kazoo only warns.
            found = await self.run(lambda client: client.exists("/"))
        except AdapterError as failure:
            return _refused(failure.error_kind, failure.message)
        except NodeNotFound:
            found = None
        if found is None:
            return _refused(
                "config", say("The root path does not exist on this server")
            )
        elapsed = int((time.perf_counter() - started) * 1000)
        return ConnectionCheckResult(
            ok=True, message=say("Connection successful"), latency_ms=elapsed
        )

    async def server_version(self) -> str | None:
        """What the server says it is running, or nothing when it will not say."""
        try:
            version = await self.run(lambda client: client.server_version())
        except AdapterError, NodeNotFound:
            return None
        if not isinstance(version, tuple) or not version:
            return None
        return ".".join(str(part) for part in version)


def _close(client: KazooClient) -> None:
    try:
        client.stop()
        client.close()
    except Exception:  # noqa: BLE001 - closing a session that failed to open
        logger.debug("ZooKeeper session did not close cleanly", exc_info=True)
    finally:
        release_files(client)


def release_files(client: KazooClient) -> None:
    """Remove the TLS files a client was made with, once it is closed (D447)."""
    files = getattr(client, _FILES, None)
    if isinstance(files, TlsFiles):
        files.close()


# Where a client keeps the files it was made with: kazoo's class is untyped,
# so it is not subclassed, and both ways of closing one call `release_files`.
_FILES = "dp_tls_files"


def _refused(kind: ErrorKind, message: str) -> ConnectionCheckResult:
    return ConnectionCheckResult(ok=False, message=message, error_kind=kind)


def reduced(failure: BaseException) -> AdapterError:
    """The driver's failure as a kind and a sentence of this repository's.

    Logged on the server, where the address it names is already known, and
    never passed on: an expected one as a line, anything else whole, with the
    ref the sentence carries (D184).
    """
    known = _known(failure)
    if known is not None:
        logger.info("ZooKeeper failed: %r", failure)
        return known
    ref = record_failure(logger, "ZooKeeper: an unexpected failure", failure)
    return AdapterError(
        "unknown", with_ref(say("The ZooKeeper server could not do that"), ref)
    )


def _known(failure: BaseException) -> AdapterError | None:
    if isinstance(failure, AuthFailedError):
        return AdapterError("auth", say("This connection was refused by the server"))
    if isinstance(failure, NoAuthError):
        return AdapterError(
            "auth", say("This connection may not do that to this znode")
        )
    if isinstance(failure, KazooTimeoutError):
        return AdapterError("timeout", say("Could not reach the ZooKeeper server"))
    if isinstance(failure, OSError):
        return AdapterError("network", say("Could not reach the ZooKeeper server"))
    if isinstance(failure, NodeExistsError):
        return AdapterError("config", say("A znode with that name already exists"))
    if isinstance(failure, NotEmptyError):
        return AdapterError("config", say("The znode has children"))
    if isinstance(failure, InvalidACLError):
        return AdapterError("config", say("The server refused that ACL"))
    if isinstance(failure, ZookeeperError):
        return AdapterError("unknown", say("The ZooKeeper server refused that"))
    return None


# --- the address, as `zkCli.sh -server` takes it -----------------------------


def compose_url(*, host: str, port: int | None = None, chroot: str = "") -> str:
    """`host:port/chroot`, ZooKeeper's own connect string; never a password."""
    authority = f"[{host}]" if ":" in host else host
    if port is not None:
        authority += f":{port}"
    return authority + chroot


def options_from_url(url: str) -> dict[str, Any]:
    """A connect string taken apart into the fields of the form.

    `host:port/chroot`, with `zookeeper://` before it allowed. A list of
    servers names an ensemble to choose from, and this source is pointed at one
    (D297).
    """
    text = url.strip()
    had_scheme = text.lower().startswith("zookeeper://")
    if had_scheme:
        text = text[len("zookeeper://") :]
    authority, slash, path = text.partition("/")
    if authority == "":
        raise ValueError(say("The connection string names no host"))
    if "," in authority:
        raise ValueError(say("Name one server; a list of servers is not supported"))
    if "@" in authority:
        raise ValueError(
            say("A ZooKeeper connect string carries no user; choose Digest instead")
        )
    host, port = _host_and_port(authority)
    options: dict[str, Any] = {"host": host, "auth_method": "anonymous"}
    if port is not None:
        options["port"] = port
    chroot = unquote(slash + path).rstrip("/") if path else ""
    problem = chroot_problem(chroot)
    if problem is not None:
        raise ValueError(problem)
    # A bare word with no port, no scheme and no chroot is not a connect
    # string anyone meant: reading `AA` as a host to connect to would claim
    # every fragment of text as this source's address (D550).
    if port is None and not had_scheme and not chroot:
        raise ValueError(say("The connection string names no usable port"))
    if chroot:
        options["chroot"] = chroot
    return options


def _host_and_port(authority: str) -> tuple[str, int | None]:
    if authority.startswith("["):
        host, _, rest = authority[1:].partition("]")
        port_text = rest.removeprefix(":")
    else:
        host, _, port_text = authority.partition(":")
    # A keyword form (`host=db dbname=app`) is not this source's address, and
    # reading it as a host named that whole sentence would claim every other
    # source's string as well as this one's (D550).
    if host == "" or any(character.isspace() or character == "=" for character in host):
        raise ValueError(say("The connection string names no host"))
    if port_text == "":
        return host, None
    if not port_text.isdigit() or not 1 <= int(port_text) <= 65535:
        raise ValueError(say("The connection string names no usable port"))
    return host, int(port_text)
