"""Jobs another process carries out: claimed once, beaten for, stopped through
the row, and ended honestly when that process or the database goes (D538)."""

import asyncio
import uuid
from collections.abc import AsyncGenerator
from datetime import UTC, datetime, timedelta
from typing import ClassVar

import pytest
from sqlalchemy.exc import OperationalError
from sqlmodel import delete
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.core.db import async_session_maker
from app.jobs import crud
from app.jobs.models import Job, JobKind, JobWorker
from app.jobs.runner import DATABASE_LOST, JobRunner, Progress, recover_interrupted
from app.jobs.worker import STALE_AFTER, STOPPED, Worker, alive, ask_stop
from app.users import crud as user_crud
from app.users.models import User

PROCESS = "pipeline-runner"


class _Holding:
    """Work that goes on until it is stopped."""

    kind: ClassVar[JobKind] = "pipeline.run"
    steps: ClassVar[tuple[str, ...]] = ("held",)

    def __init__(self) -> None:
        self.entered = asyncio.Event()

    async def carry_out(self, job: Job, progress: Progress) -> str:
        await progress.reached("held")
        self.entered.set()
        await asyncio.Event().wait()
        return "never"

    def stopped_message(self, job: Job) -> str | None:
        return "Stopped on request at 1 of 1, held"


class _LosingTheDatabase:
    kind: ClassVar[JobKind] = "pipeline.run"
    steps: ClassVar[tuple[str, ...]] = ("held",)

    async def carry_out(self, job: Job, progress: Progress) -> str:
        await progress.reached("held")
        raise OperationalError("SELECT 1", {}, ConnectionRefusedError("the server went away"))


@pytest.fixture
async def owner(db: AsyncSession) -> User:
    user = await user_crud.get_user_by_email(session=db, email=settings.FIRST_SUPERUSER)
    assert user is not None
    return user


@pytest.fixture(autouse=True)
async def without_jobs() -> AsyncGenerator[None]:
    async with async_session_maker() as session:
        await session.exec(delete(Job))
        await session.exec(delete(JobWorker))
        await session.commit()
    yield
    async with async_session_maker() as session:
        await session.exec(delete(JobWorker))
        await session.commit()


async def _queued(owner: User, process: str = PROCESS) -> Job:
    async with async_session_maker() as session:
        return await crud.create(
            session,
            owner_id=owner.id,
            kind="pipeline.run",
            subject_id=uuid.uuid4(),
            step_count=1,
            process="pipeline-runner" if process == PROCESS else "backend",
        )


async def _read(job_id: uuid.UUID) -> Job:
    async with async_session_maker() as session:
        job = await session.get(Job, job_id)
        assert job is not None
        return job


async def test_a_queued_job_is_claimed_by_one_worker_only(owner: User) -> None:
    job = await _queued(owner)
    held = _Holding()
    first, second = JobRunner({held.kind: held}), JobRunner({held.kind: held})
    workers = [Worker(PROCESS, first), Worker(PROCESS, second)]
    try:
        claimed = await asyncio.gather(*(worker.claim() for worker in workers))

        assert [one.id for one in claimed if one is not None] == [job.id]
        winner = next(w for w, one in zip(workers, claimed, strict=True) if one is not None)
        assert (await _read(job.id)).claimed_by == winner.id
        await asyncio.wait_for(held.entered.wait(), timeout=10)
        assert (await _read(job.id)).state == "running"
    finally:
        await first.aclose()
        await second.aclose()


async def test_the_backend_starting_leaves_the_runners_jobs_alone(owner: User) -> None:
    mine = await _queued(owner, process="backend")
    theirs = await _queued(owner)
    async with async_session_maker() as session:
        for job in (mine, theirs):
            job.state = "running"
            session.add(job)
        await session.commit()
        await recover_interrupted(session)

    assert (await _read(mine.id)).state == "interrupted"
    assert (await _read(theirs.id)).state == "running"


async def test_a_job_whose_worker_stopped_beating_is_interrupted_by_another(
    owner: User,
) -> None:
    now = datetime.now(UTC)
    gone, fresh, quiet = [await _queued(owner) for _ in range(3)]
    living = uuid.uuid4()
    async with async_session_maker() as session:
        session.add(JobWorker(id=living, process=PROCESS, started_at=now, beat_at=now))
        # A worker that left no row, one that beats and carries its job, and
        # one that beats while its job has not been beaten for too long.
        for job, by, beat in (
            (gone, uuid.uuid4(), now),
            (fresh, living, now),
            (quiet, living, now - STALE_AFTER - timedelta(seconds=1)),
        ):
            job.state, job.claimed_by, job.beat_at = "running", by, beat
            session.add(job)
        await session.commit()
    worker = Worker(PROCESS, JobRunner({}))

    assert await worker.settle_stale() == 2

    assert (await _read(gone.id)).state == "interrupted"
    assert (await _read(gone.id)).message == STOPPED
    assert (await _read(fresh.id)).state == "running"
    assert (await _read(quiet.id)).state == "interrupted"


async def test_stop_reaches_the_worker_through_the_row(owner: User) -> None:
    job = await _queued(owner)
    held = _Holding()
    runner = JobRunner({held.kind: held})
    worker = Worker(PROCESS, runner)
    try:
        await worker.claim()
        await asyncio.wait_for(held.entered.wait(), timeout=10)
        async with async_session_maker() as session:
            asked = await ask_stop(session, job.id)
        assert asked is not None and asked.state == "running"

        assert await worker.honour_stops() == 1
        await runner.wait_for(job.id)

        ended = await _read(job.id)
        assert (ended.state, ended.message) == ("cancelled", "Stopped on request at 1 of 1, held")
    finally:
        await runner.aclose()


async def test_stop_before_any_worker_claimed_it_ends_it_at_once(owner: User) -> None:
    job = await _queued(owner)

    async with async_session_maker() as session:
        await ask_stop(session, job.id)

    ended = await _read(job.id)
    assert ended.state == "cancelled"
    assert await Worker(PROCESS, JobRunner({})).claim() is None


async def test_a_job_that_lost_the_database_fails_saying_so(owner: User) -> None:
    job = await _queued(owner)
    losing = _LosingTheDatabase()
    runner = JobRunner({losing.kind: losing})
    worker = Worker(PROCESS, runner)

    await worker.claim()
    await runner.wait_for(job.id)

    ended = await _read(job.id)
    assert (ended.state, ended.message) == ("failed", DATABASE_LOST)


async def test_a_job_whose_end_could_not_be_written_is_settled_once_the_database_is_back(
    owner: User, monkeypatch: pytest.MonkeyPatch
) -> None:
    job = await _queued(owner)
    losing = _LosingTheDatabase()
    runner = JobRunner({losing.kind: losing})
    worker = Worker(PROCESS, runner)

    async def unwritable(*_: object, **__: object) -> None:
        raise OperationalError("UPDATE job", {}, ConnectionRefusedError("still away"))

    monkeypatch.setattr(runner, "_finish_after_failure", unwritable)
    await worker.claim()
    await runner.wait_for(job.id)
    assert (await _read(job.id)).state == "running"

    assert await worker.settle_orphans() == 1

    ended = await _read(job.id)
    assert (ended.state, ended.message) == ("failed", DATABASE_LOST)


async def test_a_worker_is_alive_while_it_beats() -> None:
    worker = Worker(PROCESS, JobRunner({}))
    async with async_session_maker() as session:
        assert not await alive(session, PROCESS)
    await worker.register()
    async with async_session_maker() as session:
        assert await alive(session, PROCESS)
        assert not await alive(session, PROCESS, datetime.now(UTC) + STALE_AFTER * 2)
    await worker.deregister()
    async with async_session_maker() as session:
        assert not await alive(session, PROCESS)
