"""Talking to a container runtime, over the socket this server was given.

The Docker Engine API is HTTP, and httpx speaks it over a Unix socket, so this
is a client rather than a dependency: one module, the requests this
application actually makes, and every answer reduced to something safe to show
(D82). Nothing is shelled out, and no command line is built from strings.

Nothing here knows what a service is. It is handed names and a specification
that were decided elsewhere (D80), and it does what it is told.
"""

import json
import logging
import socket
import uuid
from collections.abc import AsyncIterator, Mapping
from contextlib import asynccontextmanager
from typing import Any

import httpx

from app.adapters.docker_api.client import (
    Answer,
    EngineClient,
    EngineRefused,
    EngineUnreachable,
)
from app.adapters.docker_api.frames import demultiplexed, stream_failed
from app.adapters.terminal import ConsoleProgram, TerminalSize
from app.core.config import settings
from app.core.translation import N_, say
from app.services.consoles import DockerConsole, open_console, unix_connection
from app.services.engine import (
    NO_NETWORK_MESSAGE,
    Availability,
    ContainerState,
    ContainerStatus,
    EngineError,
    EngineUnavailable,
    LogLines,
    user_network_name,
)
from app.services.plan import (
    NETWORK_LABEL,
    NETWORK_VALUE,
    OWNER_LABEL,
    SERVICE_LABEL,
    ContainerSpec,
)
from app.services.tools import ToolResult, ToolRun
from app.terminals.consoles import ConsoleRefused

logger = logging.getLogger(__name__)

# How long to wait for the daemon to answer an ordinary command. A pull is not
# ordinary and has its own, because an image is somebody else's network.
COMMAND_TIMEOUT_SECONDS = 30.0
PULL_TIMEOUT_SECONDS = 900.0
# What "is anything there" is allowed to cost: this is asked while a person is
# waiting for a page, so it fails fast rather than truthfully.
PROBE_TIMEOUT_SECONDS = 2.0
# How long a program run in a container may take. A dump of a large database
# is minutes rather than seconds, and the job that owns it is what a person
# watches meanwhile.
MAX_TOOL_OUTPUT_BYTES = 1024 * 1024
# How much of a program's output is kept for the answer. A failed `pg_dump`
# says why in one line; a successful one says nothing at all.
TOOL_OUTPUT_LINES = 40

# A container that stops on its own comes back, and one this application asked
# to stop stays stopped. `unless-stopped` is exactly that promise, and it is
# written here rather than in a template because it is a rule about every
# service this server keeps, not about what kind of thing one is.
RESTART_POLICY = "unless-stopped"

# What the daemon's own status codes mean, in words that describe the
# situation rather than the machine. The daemon's message names image
# digests, socket paths and directories of the host; none of it crosses.
_REFUSALS: Mapping[int, str] = {
    304: N_("It is already in that state"),
    400: N_("The container runtime would not accept that request"),
    403: N_("The container runtime refused: this server may not do that"),
    404: N_("It is not there any more"),
    409: N_("It is busy, or something with that name already exists"),
    500: N_("The container runtime failed while doing it"),
}
_REFUSED = N_("The container runtime refused")


# How many lines of a container's output are ever fetched at once. A tail is
# for finding out why something did not start, not for reading a log file: a
# person who needs the whole thing has the machine it is on.
MAX_LOG_LINES = 500


class DockerEngine:
    """One installation's container runtime, reached over its socket.

    Built with a path rather than reaching for the environment, so a test
    hands it a transport and a deployment hands it a socket.
    """

    def __init__(
        self,
        socket_path: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._socket_path = socket_path
        # A test supplies its own transport; a deployment gets one that talks
        # to the socket. Either way the requests below are the same requests.
        # The host name is a formality: the socket decides where this goes.
        self._engine = EngineClient(
            lambda: transport or httpx.AsyncHTTPTransport(uds=socket_path),
            base_url="http://docker",
        )
        # This process's own container, asked once: a process that joins
        # networks (D86) is asked about each of them, and its name here is
        # itself rather than anything a request carried.
        self._container_id: str | None = None

    @asynccontextmanager
    async def _client(self, seconds: float) -> AsyncIterator[httpx.AsyncClient]:
        async with self._engine.client(seconds) as client:
            yield client

    async def availability(self) -> Availability:
        """Whether there is a runtime here, and what it is.

        Asked while somebody waits for a page, so it is held to a short
        timeout and never raises: not being able to reach a daemon is an
        answer, not a failure.
        """
        try:
            async with self._client(PROBE_TIMEOUT_SECONDS) as client:
                response = await client.get("/version")
        except httpx.HTTPError:
            return Availability(
                available=False,
                reason=say("This server cannot reach a container runtime"),
            )
        if response.status_code != 200:
            return Availability(
                available=False,
                reason=say("The container runtime did not answer as one"),
            )
        version = response.json().get("Version")
        return Availability(available=True, version=str(version) if version else None)

    async def pull(self, image: str) -> None:
        """Fetch an image, and wait for the whole of it.

        The daemon answers 200 and then streams what it is doing, so an error
        arrives inside a successful response — reading the stream to the end
        is both how the pull completes and how a failure is noticed.
        """
        repository, _, tag = image.partition(":")
        async with self._client(PULL_TIMEOUT_SECONDS) as client:
            try:
                async with client.stream(
                    "POST",
                    "/images/create",
                    params={"fromImage": repository, "tag": tag or "latest"},
                ) as response:
                    if response.status_code >= 400:
                        await response.aread()
                        raise _refusal(response.status_code)
                    async for line in response.aiter_lines():
                        if stream_failed(line):
                            raise EngineError(say("The image could not be fetched"))
            except httpx.HTTPError as failure:
                raise _unreachable(failure) from None

    async def create(self, spec: ContainerSpec) -> None:
        """Make the container, and the volume it keeps its data in.

        The volume first: a container created with a mount for a volume that
        does not exist would have one made for it with the daemon's defaults,
        and a volume this application made is one it can recognise later.
        """
        await self._request(
            "POST",
            "/volumes/create",
            json={"Name": spec.volume, "Labels": dict(spec.labels)},
            expected=(201,),
        )
        await self._request(
            "POST",
            "/containers/create",
            params={"name": spec.name},
            json=_creation_body(spec),
            expected=(201,),
        )

    async def start(self, container: str) -> None:
        # 304 is "already started", which is what was asked for.
        await self._request(
            "POST", f"/containers/{container}/start", expected=(204, 304)
        )

    async def stop(self, container: str) -> None:
        await self._request(
            "POST", f"/containers/{container}/stop", expected=(204, 304)
        )

    async def restart(self, container: str) -> None:
        await self._request("POST", f"/containers/{container}/restart", expected=(204,))

    async def remove(self, container: str, *, volume: str | None) -> None:
        """Take the container away, and the volume with it when asked.

        Both accept "it was not there" as success: removal is the one command
        whose goal is a state rather than an event, and a person retrying a
        half-finished removal must not be told off for the half that worked.

        What is removed is checked to be ours first. Names are predictable —
        template plus a service id — so a container of that name that this
        application did not make is a container it must not take away (D86).
        """
        found = await self.status(container)
        if found.state != "missing" and found.service_id is None:
            raise EngineError(say("That container was not made by this application"))
        await self._request(
            "DELETE",
            f"/containers/{container}",
            params={"force": "true"},
            expected=(204, 404),
        )
        if volume is not None:
            await self._request("DELETE", f"/volumes/{volume}", expected=(204, 404))

    async def status(self, container: str) -> ContainerStatus:
        """What one container is doing, or that it is not there.

        Absence is an answer rather than an error: a service whose container
        somebody removed by hand is a state this application has to be able to
        show, and it is the whole point of asking.
        """
        answer = await self._request(
            "GET", f"/containers/{container}/json", expected=(200, 404)
        )
        if answer.status == 404:
            return ContainerStatus(name=container, state="missing")
        body = answer.json() or {}
        labels = (body.get("Config") or {}).get("Labels") or {}
        return ContainerStatus(
            name=container,
            state=_state_of(body.get("State") or {}),
            service_id=labels.get(SERVICE_LABEL),
            published_port=_published_port(body),
            published_ports=_published_ports(body),
        )

    async def managed(self) -> list[ContainerStatus]:
        """Every container on this machine that this application made.

        Matched by label rather than by name: a name is for a person to read
        and could be changed, and the point of this list is to find what no
        row claims any more (D84).
        """
        answer = await self._request(
            "GET",
            "/containers/json",
            params={
                "all": "true",
                "filters": json.dumps({"label": [SERVICE_LABEL]}),
            },
            expected=(200,),
        )
        found: list[ContainerStatus] = []
        for entry in answer.json() or []:
            names = entry.get("Names") or []
            labels = entry.get("Labels") or {}
            found.append(
                ContainerStatus(
                    # The daemon writes names with a leading slash.
                    name=str(names[0]).lstrip("/") if names else str(entry.get("Id")),
                    state="running" if entry.get("State") == "running" else "stopped",
                    service_id=labels.get(SERVICE_LABEL),
                )
            )
        return found

    async def ensure_user_network(self, owner_id: uuid.UUID) -> str:
        """The owner's network: made labelled, or verified as ours.

        Made when the first of a person's services needs it and kept while
        any of them does. A network of that name without this application's
        owner label on it is somebody else's, and is refused rather than
        joined or taken over (D86).
        """
        name = user_network_name(owner_id)
        if name is None:
            raise EngineError(say(NO_NETWORK_MESSAGE))
        found = await self._network(name)
        if found is not None:
            self._check_network_owner(found, owner_id)
            return name
        answer = await self._request(
            "POST",
            "/networks/create",
            json={
                "Name": name,
                "Driver": "bridge",
                "Labels": {NETWORK_LABEL: NETWORK_VALUE, OWNER_LABEL: str(owner_id)},
            },
            expected=(201, 409),
        )
        if answer.status == 409:
            # Made between the asking and the making, by another process of
            # this same server: ours only if it carries the same owner.
            found = await self._network(name)
            if found is None:
                raise EngineError(say(_REFUSALS[409]))
            self._check_network_owner(found, owner_id)
        return name

    async def join_network(self, network: str) -> None:
        """Put this process's own container on the network, once.

        Asked by asking first: a container already connected is the goal,
        not an error to be translated.
        """
        found = await self._network(network)
        if found is None:
            raise EngineError(say(_REFUSALS[404]))
        own = await self._own_container()
        if own in (found.get("Containers") or {}):
            return
        await self._request(
            "POST",
            f"/networks/{network}/connect",
            json={"Container": own},
            expected=(200,),
        )

    async def remove_user_network(self, owner_id: uuid.UUID) -> None:
        """Take the owner's network away once nothing of theirs is left on it.

        Every endpoint still attached goes first — this server's own
        processes joined it to reach the services, and the daemon will not
        remove a network with containers still on it. A network this
        application did not make is refused rather than touched, as with
        removal of a container (D86).
        """
        name = user_network_name(owner_id)
        if name is None:
            return
        found = await self._network(name)
        if found is None:
            return
        self._check_network_owner(found, owner_id)
        for container in list(found.get("Containers") or {}):
            await self._request(
                "POST",
                f"/networks/{name}/disconnect",
                json={"Container": container, "Force": True},
                expected=(200, 404),
            )
        await self._request("DELETE", f"/networks/{name}", expected=(204, 404))

    def _check_network_owner(
        self, found: Mapping[str, Any], owner_id: uuid.UUID
    ) -> None:
        labels = found.get("Labels") or {}
        ours = labels.get(NETWORK_LABEL) == NETWORK_VALUE
        theirs = labels.get(OWNER_LABEL) == str(owner_id)
        if not (ours and theirs):
            raise EngineError(say("That network was not made by this application"))

    async def _network(self, name: str) -> dict[str, Any] | None:
        answer = await self._request(
            "GET", f"/networks/{name}", expected=(200, 404)
        )
        if answer.status == 404:
            return None
        body = answer.json()
        return body if isinstance(body, dict) else None

    async def _own_container(self) -> str:
        """This process's container, by the name the daemon gave the machine.

        A container's hostname is its short id unless a deployment renamed
        it, so the machine is asked about by that name and the full id read
        back. A process that is not in a container has no container to
        join anything with, and says so in this repository's words.
        """
        if self._container_id is not None:
            return self._container_id
        answer = await self._request(
            "GET",
            f"/containers/{socket.gethostname()}/json",
            expected=(200, 404),
        )
        body = answer.json() or {}
        found = body.get("Id") if answer.status == 200 else None
        if not found:
            raise EngineError(
                say("This server is not running as a container, so it cannot join a network")
            )
        self._container_id = str(found)
        return self._container_id

    async def logs(self, container: str, *, tail: int) -> LogLines:
        """The last lines a container printed, on both of its streams.

        The daemon multiplexes the two into one body with a header per chunk,
        so the header is stripped rather than shown: a person reading why
        PostgreSQL would not start should not have to read framing bytes.
        """
        answer = await self._request(
            "GET",
            f"/containers/{container}/logs",
            params={
                "stdout": "true",
                "stderr": "true",
                "tail": str(min(tail, MAX_LOG_LINES)),
            },
            expected=(200,),
        )
        return LogLines(lines=demultiplexed(answer.body))

    async def run_once(self, run: ToolRun) -> ToolResult:
        """Run one program in one container, and take the container away.

        Create, start, wait, read, remove — in that order, and the removal
        happens whatever the program did, because a container kept for its
        exit code is a container nobody will ever look at again.
        """
        await self._request(
            "POST",
            "/containers/create",
            params={"name": run.name},
            json=_tool_body(run),
            expected=(201,),
        )
        try:
            await self._request(
                "POST", f"/containers/{run.name}/start", expected=(204, 304)
            )
            waited = await self._wait(run.name, seconds=run.timeout_seconds)
            if run.full_output:
                result = await self._full_output(run.name, waited)
            else:
                output = await self.logs(run.name, tail=TOOL_OUTPUT_LINES)
                result = ToolResult(exit_code=waited, output=output.lines)
        finally:
            await self._request(
                "DELETE",
                f"/containers/{run.name}",
                params={"force": "true"},
                expected=(204, 404),
            )
        return result

    async def open_console(
        self, program: ConsoleProgram, size: TerminalSize, *, owner: uuid.UUID
    ) -> DockerConsole:
        """A client program in a container of its own, as a terminal (D286).

        On the owner's network, so the program reaches their services by
        container name and no one else's (D86) — made here if their first
        service has not made it yet.
        """
        try:
            network = (
                await self.ensure_user_network(owner)
                if settings.SERVICE_NETWORK
                else None
            )
            return await open_console(
                program,
                size,
                owner=owner,
                request=self._request,
                has_image=self._has_image,
                pull=self.pull,
                connect=lambda: unix_connection(self._socket_path),
                network=network,
            )
        except EngineError as failure:
            raise ConsoleRefused(str(failure)) from None
        except OSError:
            raise ConsoleRefused(
                say("This server cannot reach a container runtime")
            ) from None

    async def _has_image(self, image: str) -> bool:
        answer = await self._request(
            "GET", f"/images/{image}/json", expected=(200, 404)
        )
        return answer.status == 200

    async def _full_output(self, container: str, exit_code: int) -> ToolResult:
        body = bytearray()
        try:
            async with self._client(COMMAND_TIMEOUT_SECONDS) as client:
                async with client.stream(
                    "GET",
                    f"/containers/{container}/logs",
                    params={"stdout": "true", "stderr": "true", "tail": "all"},
                ) as response:
                    if response.status_code != 200:
                        raise _refusal(response.status_code)
                    async for chunk in response.aiter_bytes(chunk_size=64 * 1024):
                        if len(body) + len(chunk) > MAX_TOOL_OUTPUT_BYTES:
                            return ToolResult(
                                exit_code=exit_code, output=(), truncated=True
                            )
                        body.extend(chunk)
        except httpx.HTTPError as failure:
            raise _unreachable(failure) from None
        return ToolResult(exit_code=exit_code, output=demultiplexed(body.take_bytes()))

    async def _wait(self, container: str, *, seconds: float) -> int:
        """Block until the container exits, and answer with its code."""
        try:
            async with self._client(seconds) as client:
                response = await client.post(f"/containers/{container}/wait")
        except httpx.HTTPError as failure:
            raise _unreachable(failure) from None
        if response.status_code != 200:
            raise _refusal(response.status_code)
        code = response.json().get("StatusCode")
        return int(code) if code is not None else 1

    async def _request(
        self,
        method: str,
        path: str,
        *,
        params: Mapping[str, str] | None = None,
        json: Any | None = None,
        expected: tuple[int, ...],
    ) -> Answer:
        try:
            return await self._engine.request(
                method,
                path,
                params=params,
                json=json,
                expected=expected,
                seconds=COMMAND_TIMEOUT_SECONDS,
            )
        except EngineUnreachable:
            raise EngineUnavailable(
                say("This server cannot reach a container runtime")
            ) from None
        except EngineRefused as refused:
            raise _refusal(refused.status) from None


def _creation_body(spec: ContainerSpec) -> dict[str, Any]:
    """The container, as the Engine API wants it written.

    Everything in it comes from the specification, which came from a template
    and from what the server decided. There is no branch here on anything a
    request carried, because nothing a request carries reaches this far.
    """
    port = f"{spec.container_port}/tcp"
    host_config: dict[str, Any] = {
        "Mounts": [
            {
                "Type": "volume",
                "Source": spec.volume,
                "Target": spec.data_path,
            }
        ],
        "RestartPolicy": {"Name": RESTART_POLICY},
        # What it may take of the machine. Written here rather than in a
        # template because it is a rule about every service this server keeps,
        # and because a template that could choose its own limits could choose
        # none (D86).
        "Memory": settings.SERVICE_MEMORY_MB * 1024 * 1024,
        "NanoCpus": int(settings.SERVICE_CPUS * 1_000_000_000),
        "PidsLimit": settings.SERVICE_PIDS_LIMIT,
    }
    if spec.publish:
        # Bound to the loopback address rather than to every interface: a
        # database somebody asked this server to start is not a database they
        # asked it to publish to the network.
        #
        # An empty host port means "pick a free one", which is the runtime's
        # job: this application would have to bind a socket to find out what
        # is free and then race whoever took it in between. What it picked is
        # read back off the container either way — a number written here is
        # still confirmed rather than assumed.
        wanted = "" if spec.host_port is None else str(spec.host_port)
        host_config["PortBindings"] = {
            port: [{"HostIp": "127.0.0.1", "HostPort": wanted}],
            # The extra ports always on a port the runtime picks (D333).
            **{
                f"{extra}/tcp": [{"HostIp": "127.0.0.1", "HostPort": ""}]
                for extra in spec.extra_ports
            },
        }
    body: dict[str, Any] = {
        "Image": spec.image,
        "Env": [f"{key}={value}" for key, value in sorted(spec.environment.items())],
        "Labels": dict(spec.labels),
        "ExposedPorts": {
            port: {},
            **{f"{extra}/tcp": {} for extra in spec.extra_ports},
        },
        "HostConfig": host_config,
    }
    if spec.command:
        body["Cmd"] = list(spec.command)
    if spec.entrypoint:
        body["Entrypoint"] = list(spec.entrypoint)
    if spec.network is not None:
        body["NetworkingConfig"] = {"EndpointsConfig": {spec.network: {}}}
    return body


def _published_ports(body: Mapping[str, Any]) -> dict[int, int]:
    """Each published container port and the host port it answers on (D333).

    The daemon writes `<port>/tcp` with a list of bindings, null when there
    are none; the first binding that carries a number is the answer.
    """
    found: dict[int, int] = {}
    ports = (body.get("NetworkSettings") or {}).get("Ports") or {}
    for name, bindings in ports.items():
        inside = str(name).split("/", 1)[0]
        for binding in bindings or []:
            written = (binding or {}).get("HostPort")
            if written and inside.isdigit():
                found[int(inside)] = int(written)
                break
    return found


def _published_port(body: Mapping[str, Any]) -> int | None:
    """Which port on the host a container answers on, if any.

    The daemon writes it under the container port it belongs to, as a list of
    bindings that is null when there are none. One container port is published
    here at most, so the first binding that carries a number is the answer.
    """
    ports = ((body.get("NetworkSettings") or {}).get("Ports") or {}).values()
    for bindings in ports:
        for binding in bindings or []:
            written = (binding or {}).get("HostPort")
            if written:
                return int(written)
    return None


def _refusal(status: int) -> EngineError:
    wording = _REFUSALS.get(status, _REFUSED)
    return EngineError(say(wording))


def _unreachable(failure: httpx.HTTPError) -> EngineUnavailable:
    logger.warning("Docker is unreachable: %s", failure)
    return EngineUnavailable(say("This server cannot reach a container runtime"))


def _state_of(state: Mapping[str, Any]) -> ContainerState:
    """The daemon's twelve words for what a container is doing, reduced to two.

    Everything that is not running is stopped as far as anything here is
    concerned: what a person does about `exited`, `dead` and `created` is the
    same thing.
    """
    return "running" if state.get("Running") else "stopped"


def _tool_body(run: ToolRun) -> dict[str, Any]:
    """One program, as the Engine API wants it written.

    No restart policy and no published port: this container exists to exit.
    The limits are the same ones a service is held to — a dump is not a reason
    to let something take the machine (D86).
    """
    body: dict[str, Any] = {
        "Image": run.image,
        "Cmd": list(run.argv),
        "Env": [f"{key}={value}" for key, value in sorted(run.environment.items())],
        "Labels": dict(run.labels),
        "HostConfig": {
            "Mounts": [
                {
                    "Type": "volume",
                    "Source": mount.volume,
                    "Target": mount.path,
                    "ReadOnly": mount.read_only,
                }
                for mount in run.mounts
            ],
            "Memory": settings.SERVICE_MEMORY_MB * 1024 * 1024,
            "NanoCpus": int(settings.SERVICE_CPUS * 1_000_000_000),
            "PidsLimit": settings.SERVICE_PIDS_LIMIT,
        },
    }
    if run.network is not None:
        body["NetworkingConfig"] = {"EndpointsConfig": {run.network: {}}}
    return body
