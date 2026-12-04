"""Jobs carried out by a process other than the backend (D538).

The backend writes such a job down `queued`, names the process that is to
carry it out and wakes it; that process claims it under `FOR UPDATE SKIP
LOCKED`, says every few seconds that it still carries it, and reads Stop from
the row. A job whose worker stopped saying so is ended by whichever worker
notices; the backend's startup sweep never touches one (D81).
"""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from sqlmodel import col, delete, exists, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.db import async_session_maker, notify
from app.core.translation import N_, say
from app.jobs.models import TERMINAL, Job, JobProcess, JobWorker
from app.jobs.runner import JobRunner

logger = logging.getLogger(__name__)

# The backend wakes a worker: the payload is the process meant.
WAKE = "dp_job_worker"
# A worker says a job moved: the payload is the job's id.
MOVED = "dp_job_moved"
# A worker wrote into a connection: the payload is its id, so the backend's
# own read cache forgets it (D103).
WRITTEN = "dp_connector_written"

BEAT_SECONDS = 5.0
# Six beats missed: long enough for a pause in the database, short enough
# that a run nobody carries does not sit in the footer for long.
STALE_AFTER = timedelta(seconds=30)

# No request settles these: written in English (D226).
STOPPED = N_("The pipeline runner stopped while this was running")
STOPPED_BEFORE = N_("Stopped before it finished")


def _utc_now() -> datetime:
    return datetime.now(UTC)


async def wake(session: AsyncSession, process: JobProcess) -> None:
    """Wake the worker when the caller commits."""
    await notify(session, WAKE, process)


async def tell_moved(session: AsyncSession, job: Job) -> None:
    """`Tell` for a worker's runner: the backend relays it to the owner's socket."""
    await notify(session, MOVED, str(job.id))


async def alive(session: AsyncSession, process: JobProcess, now: datetime | None = None) -> bool:
    """Whether a worker of this process has said it lives lately."""
    moment = now or _utc_now()
    found = await session.exec(
        select(JobWorker.id)
        .where(JobWorker.process == process, col(JobWorker.beat_at) > moment - STALE_AFTER)
        .limit(1)
    )
    return found.first() is not None


async def ask_stop(session: AsyncSession, job_id: uuid.UUID) -> Job | None:
    """Stop asked through the row. One nobody claimed yet ends here and now;
    one claimed is stopped by its worker at its next look. Commits."""
    job = await session.get(Job, job_id, with_for_update=True, populate_existing=True)
    if job is None or job.state in TERMINAL:
        await session.commit()
        return job
    now = _utc_now()
    if job.claimed_by is None:
        job.state, job.message, job.finished_at = "cancelled", say(STOPPED_BEFORE), now
    else:
        job.stop_asked_at = now
    session.add(job)
    await notify(session, MOVED, str(job.id))
    await notify(session, WAKE, job.process)
    await session.commit()
    await session.refresh(job)
    return job


class Worker:
    """One process carrying out the queued jobs of its kind of process.

    The clock is given, so a test can say what time it is.
    """

    def __init__(
        self,
        process: JobProcess,
        runner: JobRunner,
        now: Callable[[], datetime] = _utc_now,
    ) -> None:
        self.id = uuid.uuid4()
        self.process = process
        self._runner = runner
        self._now = now

    async def register(self) -> None:
        now = self._now()
        async with async_session_maker() as session:
            row = await session.get(JobWorker, self.id)
            if row is None:
                row = JobWorker(id=self.id, process=self.process, started_at=now, beat_at=now)
            row.beat_at = now
            session.add(row)
            await session.commit()

    async def deregister(self) -> None:
        async with async_session_maker() as session:
            await session.exec(delete(JobWorker).where(col(JobWorker.id) == self.id))
            await session.commit()

    async def beat(self) -> None:
        """Say this worker lives, and carries what it claimed."""
        now = self._now()
        async with async_session_maker() as session:
            row = await session.get(JobWorker, self.id)
            if row is None:
                row = JobWorker(id=self.id, process=self.process, started_at=now, beat_at=now)
            row.beat_at = now
            session.add(row)
            await session.exec(
                update(Job)
                .where(col(Job.claimed_by) == self.id, col(Job.state).not_in(TERMINAL))
                .values(beat_at=now)
            )
            await session.commit()

    async def claim(self, job_id: uuid.UUID | None = None) -> Job | None:
        """The oldest queued job of this process nobody claimed, claimed; or the
        one named. Two workers asking at once never get the same one."""
        now = self._now()
        async with async_session_maker() as session:
            statement = (
                select(Job)
                .where(
                    Job.process == self.process,
                    Job.state == "queued",
                    col(Job.claimed_by).is_(None),
                )
                .order_by(col(Job.created_at), col(Job.id))
                .limit(1)
                .with_for_update(skip_locked=True)
            )
            if job_id is not None:
                statement = statement.where(Job.id == job_id)
            job = (await session.exec(statement)).first()
            if job is None:
                await session.commit()
                return None
            job.claimed_by, job.beat_at = self.id, now
            session.add(job)
            await session.commit()
        await self._runner.launch(job)
        return job

    async def claim_all(self) -> int:
        claimed = 0
        while await self.claim() is not None:
            claimed += 1
        return claimed

    async def honour_stops(self) -> int:
        """Stop what was asked to stop through the row; how many."""
        async with async_session_maker() as session:
            asked = list((await session.exec(
                select(Job.id).where(
                    col(Job.claimed_by) == self.id,
                    col(Job.stop_asked_at).is_not(None),
                    col(Job.state).not_in(TERMINAL),
                )
            )).all())
        stopped = 0
        for job_id in asked:
            if await self._runner.cancel(job_id):
                stopped += 1
        return stopped

    async def settle_orphans(self) -> int:
        """End this worker's own jobs that nothing here carries any more: their
        task ended while the database could not be written."""
        active = await self._runner.active_ids()
        unwritten = self._runner.unsettled()
        async with async_session_maker() as session:
            orphans = list((await session.exec(
                select(Job).where(
                    col(Job.claimed_by) == self.id,
                    col(Job.state).not_in(TERMINAL),
                    col(Job.state) != "queued",
                )
            )).all())
            settled: set[uuid.UUID] = set()
            for job in orphans:
                if job.id in active:
                    continue
                state, message = unwritten.get(job.id, ("interrupted", say(STOPPED)))
                job.state, job.message, job.finished_at = state, message, self._now()
                session.add(job)
                await tell_moved(session, job)
                settled.add(job.id)
            await session.commit()
        # Forgotten only once written: a look while the database is still away
        # keeps them for the next.
        self._runner.settled(set(unwritten))
        return len(settled)

    async def settle_stale(self) -> int:
        """End the jobs of this process claimed by a worker that is gone, or
        has not said it carries them for `STALE_AFTER`."""
        now = self._now()
        living = select(JobWorker.id).where(
            JobWorker.id == Job.claimed_by, col(JobWorker.beat_at) > now - STALE_AFTER
        )
        async with async_session_maker() as session:
            stale = list((await session.exec(
                select(Job).where(
                    Job.process == self.process,
                    col(Job.claimed_by).is_not(None),
                    col(Job.claimed_by) != self.id,
                    col(Job.state).not_in(TERMINAL),
                ).where(
                    ~exists(living) | (col(Job.beat_at) < now - STALE_AFTER)
                )
            )).all())
            for job in stale:
                job.state, job.finished_at = "interrupted", now
                job.message = STOPPED
                session.add(job)
                await tell_moved(session, job)
            await session.exec(
                delete(JobWorker).where(
                    col(JobWorker.process) == self.process,
                    col(JobWorker.id) != self.id,
                    col(JobWorker.beat_at) < now - STALE_AFTER,
                )
            )
            await session.commit()
        if stale:
            logger.warning(
                "Marked %d jobs interrupted: the worker carrying them stopped", len(stale)
            )
        return len(stale)

    async def settle_own(self) -> int:
        """At a clean stop: what this worker still carried ends interrupted."""
        now = self._now()
        async with async_session_maker() as session:
            own = list((await session.exec(
                select(Job).where(
                    col(Job.claimed_by) == self.id, col(Job.state).not_in(TERMINAL)
                )
            )).all())
            for job in own:
                job.state, job.message, job.finished_at = "interrupted", STOPPED, now
                session.add(job)
                await tell_moved(session, job)
            await session.commit()
        return len(own)

