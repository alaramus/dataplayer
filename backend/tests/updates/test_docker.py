"""Recreating the installation's own containers over the daemon (D553)."""

import json
from typing import Any

import httpx

from app.updates.docker import StackDocker


def _inspect(container_id: str, service: str, image: str = "alaramus/dataplayer:1.2.3") -> dict[str, Any]:
    return {
        "Id": container_id,
        "Name": f"/dataplayer-{service}-1",
        "Config": {
            "Image": image,
            "Env": ["DATABASE_URL=postgresql://postgres@db:5432/app", "DATAPLAYER_IMAGE_VERSION=1.2.3"],
            "Labels": {
                "com.docker.compose.project": "dataplayer",
                "com.docker.compose.service": service,
            },
        },
        "HostConfig": {"RestartPolicy": {"Name": "unless-stopped"}, "Binds": ["keys:/keys:ro"]},
        "NetworkSettings": {
            "Networks": {"dataplayer_default": {"Aliases": [service, f"dataplayer-{service}-1"]}}
        },
    }


class Daemon:
    """The daemon as a transport: canned answers, and every request kept."""

    def __init__(self, *, wait_code: int = 0, pull_fails: bool = False) -> None:
        self.requests: list[httpx.Request] = []
        self.bodies: dict[str, Any] = {}
        self.wait_code = wait_code
        self.pull_fails = pull_fails
        self.inspected = {
            "backend-1": _inspect("backend-1", "backend"),
            "updater-1": _inspect("updater-1", "updater"),
        }

    def handler(self, request: httpx.Request) -> httpx.Response:
        self.requests.append(request)
        path = request.url.path
        if path == "/containers/json":
            return httpx.Response(
                200,
                json=[
                    {
                        "Id": "backend-1",
                        "Labels": {
                            "com.docker.compose.project": "dataplayer",
                            "com.docker.compose.service": "backend",
                        },
                    },
                    {
                        "Id": "updater-1",
                        "Labels": {
                            "com.docker.compose.project": "dataplayer",
                            "com.docker.compose.service": "updater",
                        },
                    },
                    # Another project's, and a service of another image:
                    # neither is this stack's to recreate.
                    {
                        "Id": "other-1",
                        "Labels": {
                            "com.docker.compose.project": "elsewhere",
                            "com.docker.compose.service": "backend",
                        },
                    },
                    {
                        "Id": "caddy-1",
                        "Labels": {
                            "com.docker.compose.project": "dataplayer",
                            "com.docker.compose.service": "caddy",
                        },
                    },
                ],
            )
        if path.startswith("/containers/") and path.endswith("/json"):
            container = path.split("/")[2]
            return httpx.Response(200, json=self.inspected[container])
        if path == "/images/create":
            line = (
                {"error": "manifest unknown"}
                if self.pull_fails
                else {"status": "Pull complete"}
            )
            return httpx.Response(200, content=(json.dumps(line) + "\n").encode())
        if path.startswith("/images/"):
            return httpx.Response(200, json={"Id": "sha256:new"})
        if request.method == "DELETE":
            return httpx.Response(204)
        if path == "/containers/create":
            self.bodies[request.url.params["name"]] = json.loads(request.content)
            return httpx.Response(201, json={"Id": f"made-{request.url.params['name']}"})
        if path.endswith("/start"):
            return httpx.Response(204)
        if path.endswith("/wait"):
            return httpx.Response(200, json={"StatusCode": self.wait_code})
        raise AssertionError(f"unexpected {request.method} {path}")

    @property
    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handler)

    def paths(self) -> list[str]:
        return [f"{request.method} {request.url.path}" for request in self.requests]


def _stack(daemon: Daemon) -> StackDocker:
    return StackDocker.at("/unused.sock", "dataplayer", transport=daemon.transport)


async def test_discovery_finds_this_projects_stack_only() -> None:
    found = await _stack(Daemon()).discover()

    assert set(found) == {"backend", "updater"}
    assert found["backend"].name == "dataplayer-backend-1"
    assert found["backend"].image_ref == "alaramus/dataplayer:1.2.3"


async def test_recreation_carries_the_inspected_configuration() -> None:
    daemon = Daemon()
    stack = _stack(daemon)
    found = await stack.discover()
    await stack.recreate(found["backend"], "alaramus/dataplayer@sha256:new", "1.3.0")

    body = daemon.bodies["dataplayer-backend-1"]
    assert body["Image"] == "alaramus/dataplayer@sha256:new"
    assert "DATAPLAYER_IMAGE_VERSION=1.3.0" in body["Env"]
    assert not [entry for entry in body["Env"] if entry.startswith("DATAPLAYER_IMAGE_VERSION=1.2.3")]
    assert body["Labels"]["com.docker.compose.service"] == "backend"
    assert body["HostConfig"]["Binds"] == ["keys:/keys:ro"]
    assert body["NetworkingConfig"]["EndpointsConfig"]["dataplayer_default"]["Aliases"] == [
        "backend",
        "dataplayer-backend-1",
    ]
    assert daemon.paths()[-3:] == [
        "DELETE /containers/backend-1",
        "POST /containers/create",
        "POST /containers/made-dataplayer-backend-1/start",
    ]


async def test_a_one_shot_runs_to_its_exit_code() -> None:
    daemon = Daemon(wait_code=3)
    stack = _stack(daemon)
    found = await stack.discover()

    assert await stack.run_once(found["updater"], "alaramus/dataplayer:1.3.0", "1.3.0") == 3
    assert "POST /containers/made-dataplayer-updater-1/wait" in daemon.paths()


async def test_pull_answers_the_digest_and_says_when_it_failed() -> None:
    daemon = Daemon()
    assert await _stack(daemon).pull("alaramus/dataplayer:1.3.0") == "sha256:new"

    failing = Daemon(pull_fails=True)
    try:
        await _stack(failing).pull("alaramus/dataplayer:1.3.0")
    except Exception as failure:
        assert "pull failed" in str(failure)
    else:
        raise AssertionError("a failed pull was answered as success")
