"""Carrying out one installation update (D553).

The sequence is the stack's own start order (D544): pull, the one-shots to
completion, the backend, its health, the rest, and the updater's own
replacement last — settled before that, so nothing waits on the process
that removes itself. A backend that does not answer is rolled back to the
image references recorded before the pull, and said so.
"""

import asyncio
import logging
import os
import time
from collections.abc import Awaitable, Callable
from pathlib import Path
from typing import ClassVar, Protocol

import httpx
from fastapi.concurrency import run_in_threadpool

from app.core.logs import record_failure
from app.core.translation import N_, say
from app.jobs.models import Job, JobKind
from app.jobs.runner import JobFailed, Progress
from app.updates.docker import ContainerInfo

logger = logging.getLogger(__name__)

HEALTH_URL = "http://backend:8000/api/v1/utils/health-check/"
HEALTH_TIMEOUT_SECONDS = 180.0
HEALTH_POLL_SECONDS = 2.0

# The one-shot services, in the order the stack itself starts them: keys
# before the database is ever asked for, prestart's migrations before
# anything that reads the schema (D544).
ONE_SHOT_SERVICES = ("keys", "prestart")
# The long-lived remainder, after the backend answers.
REMAINING_SERVICES = ("metrics", "search-keeper", "pipeline-runner")
REQUIRED_SERVICES = frozenset({*ONE_SHOT_SERVICES, "backend", "updater", *REMAINING_SERVICES})


class Stack(Protocol):
    """What an update needs from the container runtime. `StackDocker` is it."""

    async def discover(self) -> dict[str, ContainerInfo]: ...

    async def pull(self, image: str) -> str: ...

    async def recreate(self, info: ContainerInfo, image: str, version: str) -> None: ...

    async def run_once(self, info: ContainerInfo, image: str, version: str) -> int: ...

    async def spawn_replacement(self, info: ContainerInfo, image: str, version: str) -> None: ...


HealthCheck = Callable[[], Awaitable[bool]]


async def backend_answers() -> bool:
    """Whether the backend container answers its health check (D544)."""
    try:
        async with httpx.AsyncClient(timeout=5.0) as client:
            response = await client.get(HEALTH_URL)
    except httpx.HTTPError:
        return False
    return response.status_code == 200


async def wait_until_healthy(
    check: HealthCheck, for_seconds: float, interval: float = HEALTH_POLL_SECONDS
) -> bool:
    deadline = time.monotonic() + for_seconds
    while True:
        if await check():
            return True
        remaining = deadline - time.monotonic()
        if remaining <= 0:
            return False
        await asyncio.sleep(min(interval, remaining))


def move_pin(directory: Path, version: str) -> None:
    """Move a `DATAPLAYER_VERSION` pin in the folder's `.env` to `version`.

    The pin is the compose file's, not the application's (D553): without
    this, the next manual `docker compose up` would reinstall the version
    the update just replaced. No pin there — the image floats on `latest`
    and there is nothing to move.
    """
    env_file = directory / ".env"
    try:
        lines = env_file.read_text(encoding="utf-8").splitlines()
    except OSError:
        return
    moved = [
        f"DATAPLAYER_VERSION={version}"
        if line.startswith("DATAPLAYER_VERSION=")
        else line
        for line in lines
    ]
    if moved == lines:
        return
    temporary = env_file.with_name(env_file.name + ".tmp")
    try:
        temporary.write_text("\n".join(moved) + "\n", encoding="utf-8")
        os.replace(temporary, env_file)
    except OSError:
        logger.warning("The version pin in %s could not be moved", env_file)


class UpdateHandler:
    """The `installation.update` job: one stack, replaced in order."""

    kind: ClassVar[JobKind] = "installation.update"
    steps: ClassVar[tuple[str, ...]] = (
        N_("pulling the new image"),
        N_("running the new version's first services"),
        N_("restarting the application"),
        N_("waiting for the application to answer"),
        N_("restarting the remaining processes"),
        N_("replacing the updater"),
    )

    def __init__(
        self,
        stack: Stack,
        *,
        healthy: HealthCheck = backend_answers,
        deployment_dir: Path | None = None,
        health_timeout: float = HEALTH_TIMEOUT_SECONDS,
        health_poll: float = HEALTH_POLL_SECONDS,
    ) -> None:
        self._stack = stack
        self._healthy = healthy
        self._deployment_dir = deployment_dir
        self._health_timeout = health_timeout
        self._health_poll = health_poll

    async def carry_out(self, job: Job, progress: Progress) -> str:
        parameters = job.parameters or {}
        image = parameters.get("image")
        to_version = parameters.get("to_version")
        from_version = parameters.get("from_version")
        if not all(isinstance(value, str) and value for value in (image, to_version, from_version)):
            raise JobFailed(say("This update job does not say what to install"))
        assert isinstance(image, str) and isinstance(to_version, str) and isinstance(from_version, str)

        await progress.session.refresh(job)
        if job.stop_asked_at is not None:
            # Honoured here and never again: after this point a half-replaced
            # stack is worse than a finished update (D553).
            raise JobFailed(say("Update stopped before it started"))

        await progress.reached(self.steps[0])
        try:
            discovered = await self._stack.discover()
        except Exception as failure:
            raise JobFailed(say("This installation's containers could not be found")) from failure
        if not REQUIRED_SERVICES <= discovered.keys():
            raise JobFailed(say("This installation's containers could not be found"))

        image_ref = f"{image}:{to_version}"
        try:
            digest = await self._stack.pull(image_ref)
        except Exception as failure:
            raise JobFailed(say("The new image could not be fetched")) from failure

        previous = {service: discovered[service].image_ref for service in discovered}
        parameters = {
            **parameters,
            "previous": previous,
            "target_image": image_ref,
            "target_digest": digest,
        }
        job.parameters = parameters
        progress.session.add(job)
        await progress.session.commit()
        if self._deployment_dir is not None:
            await run_in_threadpool(move_pin, self._deployment_dir, to_version)

        await progress.reached(self.steps[1])
        for service in ONE_SHOT_SERVICES:
            try:
                code = await self._stack.run_once(discovered[service], image_ref, to_version)
            except Exception as failure:
                raise JobFailed(
                    say("The new version's first services did not finish; "
                        "the previous version is still running")
                ) from failure
            if code != 0:
                raise JobFailed(
                    say("The new version's first services did not finish; "
                        "the previous version is still running")
                )

        await progress.reached(self.steps[2])
        backend = discovered["backend"]
        try:
            await self._stack.recreate(backend, image_ref, to_version)
        except Exception:
            await self._restore(discovered, previous, from_version, ("backend",))
            raise JobFailed(
                say("The new version could not be started; the previous version was restored")
            ) from None

        await progress.reached(self.steps[3])
        if not await wait_until_healthy(self._healthy, self._health_timeout, self._health_poll):
            restored = await self._restore(
                discovered, previous, from_version, ("backend", *REMAINING_SERVICES)
            )
            if restored:
                raise JobFailed(
                    say("The new version did not answer; the previous version was restored")
                )
            raise JobFailed(
                say("The new version did not answer, and the previous version could not be "
                    "restored either. Restore it from the host")
            )

        await progress.reached(self.steps[4])
        for service in REMAINING_SERVICES:
            try:
                await self._stack.recreate(discovered[service], image_ref, to_version)
            except Exception:
                restored = await self._restore(
                    discovered, previous, from_version, ("backend", *REMAINING_SERVICES)
                )
                if restored:
                    raise JobFailed(
                        say("The new version did not finish starting; "
                            "the previous version was restored")
                    ) from None
                raise JobFailed(
                    say("The new version did not finish starting, and the previous version "
                        "could not be restored either. Restore it from the host")
                ) from None

        await progress.reached(self.steps[5])
        try:
            await self._stack.spawn_replacement(discovered["updater"], image_ref, to_version)
            parameters = {**(job.parameters or {}), "replacing_updater": True}
            job.parameters = parameters
            progress.session.add(job)
            await progress.session.commit()
        except Exception as failure:
            # The stack is updated and answering; an updater that stayed on
            # the old image is replaced by the next manual compose up, and
            # is not a reason to call the update failed (D553).
            record_failure(logger, "The updater's replacement could not be started", failure)
        return say("DataPlayer was updated to {version}", version=to_version)

    async def _restore(
        self,
        discovered: dict[str, ContainerInfo],
        previous: dict[str, str],
        version: str,
        services: tuple[str, ...],
    ) -> bool:
        """Put `services` back on their previous images; whether it answers."""
        for service in services:
            try:
                await self._stack.recreate(discovered[service], previous[service], version)
            except Exception as failure:
                record_failure(logger, f"Rolling back {service} failed", failure)
                return False
        return await wait_until_healthy(self._healthy, self._health_timeout, self._health_poll)
