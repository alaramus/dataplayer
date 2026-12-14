"""Carrying out an update: the order, the abort, and the way back (D553)."""

import uuid
from typing import Any
from unittest.mock import AsyncMock, MagicMock

import pytest

from app.jobs.models import Job
from app.jobs.runner import JobFailed, Progress
from app.updates.docker import SERVICES, ContainerInfo
from app.updates.handler import UpdateHandler, move_pin

PARAMETERS = {
    "image": "alaramus/dataplayer",
    "from_version": "1.2.3",
    "to_version": "1.3.0",
}


class FakeStack:
    """The stack as a recording double: every call, in order."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.oneshot_exit = 0
        self.fail_recreate: str | None = None
        self.fail_spawn = False
        # Whether the backend answers on the new image, and on the old one
        # when it is put back.
        self.new_answers = True
        self.old_answers = True
        self.backend_image = "alaramus/dataplayer:1.2.3"

    def _info(self, service: str) -> ContainerInfo:
        return ContainerInfo(
            service=service,
            name=f"dataplayer-{service}-1",
            container_id=service,
            image_ref="alaramus/dataplayer:1.2.3",
            raw={},
        )

    async def discover(self) -> dict[str, ContainerInfo]:
        self.calls.append("discover")
        return {service: self._info(service) for service in SERVICES}

    async def pull(self, image: str) -> str:
        self.calls.append(f"pull:{image}")
        return "sha256:new"

    async def recreate(self, info: ContainerInfo, image: str, version: str) -> None:
        self.calls.append(f"recreate:{info.service}:{image}")
        if self.fail_recreate == info.service and image.endswith(":1.3.0"):
            raise RuntimeError("no such container")
        if info.service == "backend":
            self.backend_image = image

    async def run_once(self, info: ContainerInfo, image: str, version: str) -> int:
        self.calls.append(f"oneshot:{info.service}:{image}")
        return self.oneshot_exit

    async def spawn_replacement(self, info: ContainerInfo, image: str, version: str) -> None:
        self.calls.append(f"spawn:{info.service}:{image}")
        if self.fail_spawn:
            raise RuntimeError("busy")


def _handler(stack: FakeStack) -> UpdateHandler:
    async def healthy() -> bool:
        if stack.backend_image.endswith(":1.3.0"):
            return stack.new_answers
        return stack.old_answers

    return UpdateHandler(stack, healthy=healthy, health_timeout=0.05, health_poll=0.01)


def _job(parameters: dict[str, Any] | None = None) -> Job:
    return Job(
        owner_id=uuid.uuid4(),
        kind="installation.update",
        parameters=dict(PARAMETERS if parameters is None else parameters),
    )


def _progress(handler: UpdateHandler, job: Job) -> Progress:
    session = MagicMock()
    session.refresh = AsyncMock()
    session.commit = AsyncMock()
    return Progress(session=session, job=job, topics=None, steps=handler.steps)


async def test_an_update_replaces_the_stack_in_order() -> None:
    stack = FakeStack()
    handler = _handler(stack)
    job = _job()

    message = await handler.carry_out(job, _progress(handler, job))

    assert message == "DataPlayer was updated to 1.3.0"
    assert stack.calls == [
        "discover",
        "pull:alaramus/dataplayer:1.3.0",
        "oneshot:keys:alaramus/dataplayer:1.3.0",
        "oneshot:prestart:alaramus/dataplayer:1.3.0",
        "recreate:backend:alaramus/dataplayer:1.3.0",
        "recreate:metrics:alaramus/dataplayer:1.3.0",
        "recreate:search-keeper:alaramus/dataplayer:1.3.0",
        "recreate:pipeline-runner:alaramus/dataplayer:1.3.0",
        "spawn:updater:alaramus/dataplayer:1.3.0",
    ]
    parameters = job.parameters or {}
    # English: the updater process words no request (D553).
    assert parameters["previous"]["backend"] == "alaramus/dataplayer:1.2.3"
    assert parameters["target_digest"] == "sha256:new"
    assert parameters["replacing_updater"] is True


async def test_a_failed_migration_leaves_the_old_version_serving() -> None:
    stack = FakeStack()
    stack.oneshot_exit = 1
    handler = _handler(stack)
    job = _job()

    with pytest.raises(JobFailed, match="first services did not finish"):
        await handler.carry_out(job, _progress(handler, job))

    assert not [call for call in stack.calls if call.startswith("recreate")]


async def test_a_backend_that_does_not_answer_is_rolled_back() -> None:
    stack = FakeStack()
    stack.new_answers = False
    handler = _handler(stack)
    job = _job()

    with pytest.raises(JobFailed, match="did not answer; the previous version was restored"):
        await handler.carry_out(job, _progress(handler, job))

    assert "recreate:backend:alaramus/dataplayer:1.2.3" in stack.calls
    assert not [call for call in stack.calls if call.startswith("spawn")]


async def test_a_rollback_that_does_not_answer_says_to_restore_from_the_host() -> None:
    stack = FakeStack()
    stack.new_answers = False
    stack.old_answers = False
    handler = _handler(stack)
    job = _job()

    with pytest.raises(JobFailed, match="could not be restored either"):
        await handler.carry_out(job, _progress(handler, job))


async def test_a_backend_that_cannot_be_recreated_is_put_back() -> None:
    stack = FakeStack()
    stack.fail_recreate = "backend"
    handler = _handler(stack)
    job = _job()

    with pytest.raises(JobFailed, match="could not be started"):
        await handler.carry_out(job, _progress(handler, job))

    assert stack.calls.count("recreate:backend:alaramus/dataplayer:1.2.3") == 1


async def test_a_failed_replacement_keeps_the_update() -> None:
    stack = FakeStack()
    stack.fail_spawn = True
    handler = _handler(stack)
    job = _job()

    message = await handler.carry_out(job, _progress(handler, job))

    assert message == "DataPlayer was updated to 1.3.0"
    assert not (job.parameters or {}).get("replacing_updater")


async def test_stop_before_the_pull_is_honoured() -> None:
    stack = FakeStack()
    handler = _handler(stack)
    job = _job()
    job.stop_asked_at = job.created_at

    with pytest.raises(JobFailed, match="stopped before it started"):
        await handler.carry_out(job, _progress(handler, job))

    assert stack.calls == []


def test_the_version_pin_in_env_is_moved(tmp_path) -> None:
    env_file = tmp_path / ".env"
    env_file.write_text("DATAPLAYER_VERSION=1.2.3\nOTHER=keep\n", encoding="utf-8")

    move_pin(tmp_path, "1.3.0")

    assert env_file.read_text(encoding="utf-8") == "DATAPLAYER_VERSION=1.3.0\nOTHER=keep\n"
    assert not (tmp_path / ".env.tmp").exists()


def test_no_env_or_no_pin_is_left_alone(tmp_path) -> None:
    move_pin(tmp_path, "1.3.0")

    env_file = tmp_path / ".env"
    env_file.write_text("OTHER=keep\n", encoding="utf-8")
    move_pin(tmp_path, "1.3.0")
    assert env_file.read_text(encoding="utf-8") == "OTHER=keep\n"


async def test_a_job_that_says_nothing_cannot_be_carried_out() -> None:
    stack = FakeStack()
    handler = _handler(stack)
    job = _job(parameters={})

    with pytest.raises(JobFailed, match="does not say what to install"):
        await handler.carry_out(job, _progress(handler, job))

    assert stack.calls == []
