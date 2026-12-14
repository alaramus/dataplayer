"""Recreating this installation's own containers, for the updater (D553).

A separate client from the managed-services engine (D86) on purpose: that
one is bounded to containers this application made and labelled for a
service, and the stack's containers are neither. This one's call set is
fixed and small too — list, inspect, pull, create, start, wait, remove —
and what it creates is never a specification of its own: the body is the
inspect of the container being replaced, image aside, so an update
preserves the running installation's actual configuration rather than
re-deriving it. Nothing is shelled out, and the daemon's words never
cross (D82): failures are exceptions with a status, worded by the caller.
"""

import copy
import uuid
from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any

import httpx

from app.adapters.docker_api.client import EngineClient, EngineRefused
from app.adapters.docker_api.frames import stream_failed

# The services of the one release image (D544): the stack an update
# recreates. Anything else in the project — the database, Caddy, an
# embedder — runs another image and is left running.
SERVICES = ("keys", "prestart", "backend", "metrics", "search-keeper", "pipeline-runner", "updater")

PULL_TIMEOUT_SECONDS = 900.0
WAIT_TIMEOUT_SECONDS = 1800.0

_PROJECT_LABEL = "com.docker.compose.project"
_SERVICE_LABEL = "com.docker.compose.service"


class StackError(Exception):
    """The runtime would not do what the update asked."""


@dataclass(frozen=True)
class ContainerInfo:
    """One of the stack's containers as the daemon describes it."""

    service: str
    name: str
    container_id: str
    image_ref: str
    raw: Mapping[str, Any]


def _body(info: ContainerInfo, image: str, version: str) -> dict[str, Any]:
    """The create body for `info`'s replacement on `image`.

    The inspected configuration carried over, `DATAPLAYER_IMAGE_VERSION`
    set to the version being installed — the one environment value the
    replacement must not inherit from its predecessor.
    """
    config = copy.deepcopy(dict(info.raw.get("Config") or {}))
    config["Image"] = image
    env = [
        entry
        for entry in (config.get("Env") or [])
        if not str(entry).startswith("DATAPLAYER_IMAGE_VERSION=")
    ]
    env.append(f"DATAPLAYER_IMAGE_VERSION={version}")
    config["Env"] = env
    body: dict[str, Any] = {**config, "HostConfig": copy.deepcopy(info.raw.get("HostConfig") or {})}
    networks = (info.raw.get("NetworkSettings") or {}).get("Networks") or {}
    if networks:
        body["NetworkingConfig"] = {
            "EndpointsConfig": {
                name: {"Aliases": list(endpoint.get("Aliases") or [])}
                for name, endpoint in networks.items()
            }
        }
    return body


class StackDocker:
    """This compose project's own containers, over the daemon's socket."""

    def __init__(self, client: EngineClient, project: str) -> None:
        self._client = client
        self._project = project

    @classmethod
    def at(
        cls,
        socket_path: str,
        project: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> StackDocker:
        return cls(
            EngineClient(
                lambda: transport or httpx.AsyncHTTPTransport(uds=socket_path),
                base_url="http://docker",
            ),
            project,
        )

    async def discover(self) -> dict[str, ContainerInfo]:
        """The stack's containers by service, as they run now."""
        answer = await self._client.request(
            "GET", "/containers/json", params={"all": "true"}, expected=(200,)
        )
        found: dict[str, ContainerInfo] = {}
        for summary in answer.json() or []:
            labels = summary.get("Labels") or {}
            service = labels.get(_SERVICE_LABEL)
            if labels.get(_PROJECT_LABEL) != self._project or service not in SERVICES:
                continue
            inspected = await self._inspect(summary["Id"])
            found[str(service)] = ContainerInfo(
                service=str(service),
                name=str(inspected.get("Name") or "").removeprefix("/"),
                container_id=str(inspected.get("Id") or summary["Id"]),
                image_ref=str((inspected.get("Config") or {}).get("Image") or ""),
                raw=inspected,
            )
        return found

    async def pull(self, image: str) -> str:
        """Fetch `image` and say its digest, the daemon having finished."""
        repository, separator, tag = image.rpartition(":")
        if not separator or "/" in tag:
            repository, tag = image, "latest"
        try:
            async with self._client.stream(
                "POST",
                "/images/create",
                params={"fromImage": repository, "tag": tag},
                seconds=PULL_TIMEOUT_SECONDS,
            ) as response:
                async for line in response.aiter_lines():
                    if stream_failed(line):
                        raise StackError(f"pull failed: {image}")
        except StackError:
            raise
        except Exception as failure:
            raise StackError(str(failure)) from None
        inspected = await self._client.request(
            "GET", f"/images/{image}/json", expected=(200,)
        )
        digest = (inspected.json() or {}).get("Id")
        if not isinstance(digest, str):
            raise StackError(f"pulled image has no digest: {image}")
        return digest

    async def recreate(self, info: ContainerInfo, image: str, version: str) -> None:
        """Take `info` away and put its replacement on `image`, started."""
        await self.remove(info.container_id)
        created = await self._create(info, image, version, info.name)
        await self._client.request(
            "POST", f"/containers/{created}/start", expected=(204, 304)
        )

    async def run_once(self, info: ContainerInfo, image: str, version: str) -> int:
        """Replace a one-shot service and run it to completion; its exit code."""
        await self.remove(info.container_id)
        created = await self._create(info, image, version, info.name)
        await self._client.request(
            "POST", f"/containers/{created}/start", expected=(204, 304)
        )
        waited = await self._client.request(
            "POST",
            f"/containers/{created}/wait",
            expected=(200,),
            seconds=WAIT_TIMEOUT_SECONDS,
        )
        code = (waited.json() or {}).get("StatusCode")
        return int(code) if isinstance(code, int) else 1

    async def spawn_replacement(self, info: ContainerInfo, image: str, version: str) -> None:
        """Start `info`'s replacement beside it, under a temporary name.

        The old container is still running — it is the caller — so the new
        one cannot yet take its name. Removing the old is the caller's last
        act, once the job it carried is settled.
        """
        name = f"{info.name}-next-{uuid.uuid4().hex[:8]}"
        created = await self._create(info, image, version, name)
        await self._client.request(
            "POST", f"/containers/{created}/start", expected=(204, 304)
        )

    async def remove(self, container: str) -> None:
        """Take a container away; its being gone already is success."""
        await self._client.request(
            "DELETE",
            f"/containers/{container}",
            params={"force": "true"},
            expected=(204, 404),
        )

    async def _inspect(self, container: str) -> dict[str, Any]:
        answer = await self._client.request(
            "GET", f"/containers/{container}/json", expected=(200,)
        )
        inspected = answer.json()
        if not isinstance(inspected, dict):
            raise StackError(f"inspect answered nothing: {container}")
        return inspected

    async def _create(
        self, info: ContainerInfo, image: str, version: str, name: str
    ) -> str:
        try:
            answer = await self._client.request(
                "POST",
                "/containers/create",
                params={"name": name},
                json=_body(info, image, version),
                expected=(201,),
            )
        except EngineRefused as failure:
            raise StackError(str(failure)) from None
        created = (answer.json() or {}).get("Id")
        if not isinstance(created, str):
            raise StackError("create answered nothing")
        return created
