"""The pipeline runner's process: it outlives the database going away, and what
it writes down masks what must not be kept (D538, D184)."""

import asyncio
import json
import logging
from collections.abc import AsyncIterator, Callable
from contextlib import asynccontextmanager
from typing import Any

import pytest
from sqlalchemy.exc import OperationalError
from sqlmodel import delete

from app import pipeline_runner
from app.core import logs
from app.core.db import async_session_maker, listening
from app.jobs.models import JobWorker

PASSWORD = "Sup3r-secret"


@pytest.fixture(autouse=True)
async def without_workers() -> AsyncIterator[None]:
    yield
    async with async_session_maker() as session:
        await session.exec(delete(JobWorker))
        await session.commit()


def _failing(times: int, failure: Callable[[], Exception]) -> Any:
    """`listening` that fails its first `times` openings."""
    calls = {"count": 0}

    @asynccontextmanager
    async def opened(channels: list[str]) -> AsyncIterator[Any]:
        calls["count"] += 1
        if calls["count"] <= times:
            raise failure()
        async with listening(channels) as listener:
            yield listener

    return opened


async def _until(caplog: pytest.LogCaptureFixture, words: str, seconds: float = 20) -> None:
    deadline = asyncio.get_running_loop().time() + seconds
    while not any(words in record.getMessage() for record in caplog.records):
        assert asyncio.get_running_loop().time() < deadline, f"never said: {words}"
        await asyncio.sleep(0.05)


async def test_the_runner_waits_for_the_database_and_says_when_it_is_back(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(pipeline_runner, "RETRY_SECONDS", (0.01,))
    monkeypatch.setattr(
        pipeline_runner,
        "listening",
        _failing(3, lambda: OperationalError("LISTEN", {}, ConnectionRefusedError("down"))),
    )
    task = asyncio.create_task(pipeline_runner.serve())
    try:
        await _until(caplog, "The database is back after")
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    said = [record.getMessage() for record in caplog.records if record.name == "app.pipeline_runner"]
    assert said[0].startswith("Pipeline runner started as worker ")
    # Said once for the outage, however many tries it took.
    assert said.count("Lost the connection to the database; trying again") == 1
    assert said[-1] == "Pipeline runner stopped"


async def test_an_unexpected_failure_is_written_with_a_ref_and_no_secret(
    caplog: pytest.LogCaptureFixture, monkeypatch: pytest.MonkeyPatch
) -> None:
    caplog.set_level(logging.INFO)
    monkeypatch.setattr(pipeline_runner, "RETRY_SECONDS", (0.01,))
    monkeypatch.setattr(
        pipeline_runner,
        "listening",
        _failing(1, lambda: RuntimeError(f"could not reach postgresql://ann:{PASSWORD}@db/app")),
    )
    task = asyncio.create_task(pipeline_runner.serve())
    try:
        await _until(caplog, "The pipeline runner's look failed")
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)

    [failed] = [r for r in caplog.records if r.getMessage() == "The pipeline runner's look failed"]
    line = json.loads(logs.JsonLines("pipeline-runner").format(failed))
    assert line["process"] == "pipeline-runner"
    assert len(line["ref"]) == 6
    assert "RuntimeError" in line["exception"]
    assert PASSWORD not in json.dumps(line)
