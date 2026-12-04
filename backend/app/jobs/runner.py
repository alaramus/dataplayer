"""Carrying out an accepted job, and picking up after a restart.

The request that accepted a job has answered long ago; everything here runs in
a task with a session of its own. Nothing waits for a pull, and nothing about
the outcome is kept in memory — a job's state is its row, so another process
can read it and a restart can end it honestly (D81).
"""

import asyncio
import logging
import uuid
from collections.abc import Awaitable, Callable, Mapping
from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Annotated, Protocol, cast, runtime_checkable

from fastapi import Depends, Request
from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.db import async_session_maker, database_lost
from app.core.logs import record_failure, with_ref
from app.core.translation import N_, say
from app.jobs.models import TERMINAL, Job, JobKind, JobState
from app.jobs.topic import JobEvent, announce
from app.realtime.topics import TopicSet

logger = logging.getLogger(__name__)

# Said about a job in its own transaction, before the commit that moves it: how
# a process without the sockets tells the backend (D538).
Tell = Callable[[AsyncSession, Job], Awaitable[None]]

# What a run reads when this application's own database went away under it.
DATABASE_LOST = N_("DataPlayer's database could not be reached while this was running")


class JobFailed(Exception):
    """What a handler raises when the work cannot be done.

    Its message is shown to the owner, so it is the handler's own sentence
    about the situation and never a daemon's — an engine's error text names
    paths, sockets and image digests of the machine this runs on.
    """


@runtime_checkable
class JobHandler(Protocol):
    """What one kind of work is: its steps, and how to do them.

    A protocol rather than a base class, and one object per kind rather than a
    branch inside the runner: adding a kind of work is a new handler and a line
    of assembly, not an edit to the thing that runs everything.
    """

    # Read-only members, so a handler may declare them as class constants —
    # which is what they are. A protocol whose attributes are settable would
    # demand that every handler be able to change its own kind.
    @property
    def kind(self) -> JobKind: ...

    # The steps this kind of work goes through, in order, in the English a
    # person reads, worded as the row is written (D226). Declared so that
    # progress is a position in a list somebody wrote rather than a number
    # somebody made up.
    @property
    def steps(self) -> tuple[str, ...]: ...

    async def carry_out(self, job: Job, progress: Progress) -> str: ...


@runtime_checkable
class ExplainsStop(Protocol):
    """A handler that says in its own words how far a stopped job got.

    Asked after the job was stopped on request, of the row as the handler
    left it: "Stopped before it finished" says nothing about the three files
    that did arrive (D168).
    """

    def stopped_message(self, job: Job) -> str | None: ...


class Progress:
    """How a handler says where it has got to.

    Writes the step to the row before announcing it, so a client that arrives
    by polling and a client that arrives by socket are told the same thing.
    """

    def __init__(
        self,
        *,
        session: AsyncSession,
        job: Job,
        topics: TopicSet | None,
        steps: tuple[str, ...],
        tell: Tell | None = None,
    ) -> None:
        # Public: the handler writes its own rows in the same session and in
        # the same transaction as the progress it reports, so a step that was
        # announced and a change that was not cannot come apart.
        self.session = session
        self._job = job
        self._topics = topics
        self._steps = steps
        self._tell = tell

    async def reached(self, step: str) -> None:
        """Say which declared step is being done now.

        A step the handler did not declare is a mistake in the handler, and
        raising here is better than quietly showing a person a step that is
        not in the list they were promised.
        """
        if step not in self._steps:
            raise ValueError(f"{step!r} is not a step of {self._job.kind}")
        # Stored worded, in the language of whoever started the job (D226).
        self._job.step = say(step)
        self._job.step_index = self._steps.index(step) + 1
        self._job.step_count = len(self._steps)
        self.session.add(self._job)
        if self._tell is not None:
            await self._tell(self.session, self._job)
        await self.session.commit()
        await self._announce()

    async def _announce(self) -> None:
        if self._topics is None:
            return
        await announce(self._topics, self._job.owner_id, event_of(self._job))


def event_of(job: Job) -> JobEvent:
    # The two columns are strings, and every value written to them comes from
    # the two closed sets above: nothing outside this package writes a job.
    return JobEvent(
        job_id=job.id,
        kind=cast(JobKind, job.kind),
        subject_id=job.subject_id,
        state=cast(JobState, job.state),
        step=job.step,
        step_index=job.step_index,
        step_count=job.step_count,
        message=job.message,
    )


@dataclass
class _Active:
    task: asyncio.Task[None]
    owner_id: uuid.UUID
    started: asyncio.Event


class JobRunner:
    """The jobs this process is carrying out.

    Process-local, like the query runner and for the same reason: a task does
    not cross a process. What crosses is the row.
    """

    def __init__(self, handlers: Mapping[str, JobHandler], *, tell: Tell | None = None) -> None:
        self._handlers = dict(handlers)
        self._tell = tell
        # Jobs whose end could not be written, the database gone: written by
        # whoever settles them once it is back (D538).
        self._unsettled: dict[uuid.UUID, tuple[JobState, str]] = {}
        self._active: dict[uuid.UUID, _Active] = {}
        # Which of them were asked to stop. Without this, a task that ends in
        # CancelledError cannot tell "somebody pressed stop" from "the process
        # is going away", and the two settle differently: one is a decision,
        # the other is something to pick up at the next start.
        self._cancelling: set[uuid.UUID] = set()
        self._lock = asyncio.Lock()

    def handler_for(self, kind: JobKind) -> JobHandler:
        """The one object that knows how to do this kind of work.

        A missing handler is a programming error rather than a client's: the
        kinds are a closed set, and the assembly names one object for each.
        """
        try:
            return self._handlers[kind]
        except KeyError:
            raise RuntimeError(f"No handler for job kind: {kind}") from None

    def steps_of(self, kind: JobKind) -> tuple[str, ...]:
        return self.handler_for(kind).steps

    async def launch(self, job: Job, topics: TopicSet | None = None) -> None:
        """Start carrying out a job that has already been written down."""
        started = asyncio.Event()
        async with self._lock:
            task = asyncio.create_task(self._carry_out(job.id, job.kind, topics, started))
            self._active[job.id] = _Active(
                task=task, owner_id=job.owner_id, started=started
            )

    async def cancel(self, job_id: uuid.UUID) -> bool:
        """Ask a job this process is carrying out to stop. False if it is not.

        What the work had already done is left as it stands: a half-made
        service is a thing to retry or remove, and undoing it here would be
        this application guessing at what somebody wanted kept (D84).
        """
        async with self._lock:
            active = self._active.get(job_id)
            if active is None:
                return False
            if job_id in self._cancelling:
                return True
            self._cancelling.add(job_id)
        # A task cancelled before its first instruction never enters its
        # cleanup. Let it establish the cancellation handler first.
        await active.started.wait()
        active.task.cancel()
        return True

    async def active_ids(self) -> set[uuid.UUID]:
        async with self._lock:
            return set(self._active)

    def unsettled(self) -> dict[uuid.UUID, tuple[JobState, str]]:
        """The ends that could not be written yet."""
        return dict(self._unsettled)

    def settled(self, job_ids: set[uuid.UUID]) -> None:
        """Those ends written after all."""
        for job_id in job_ids:
            self._unsettled.pop(job_id, None)

    async def active_count(self, owner_id: uuid.UUID) -> int:
        async with self._lock:
            return sum(1 for job in self._active.values() if job.owner_id == owner_id)

    async def wait_for(self, job_id: uuid.UUID) -> None:
        """Wait for one job this process started. For tests and for shutdown.

        `wait` rather than awaiting the task: a job that was cancelled ends in
        CancelledError, and awaiting it would cancel whoever was waiting for
        it — which is the opposite of what watching something means.
        """
        async with self._lock:
            active = self._active.get(job_id)
        if active is not None:
            await asyncio.wait([active.task])

    async def aclose(self) -> None:
        async with self._lock:
            active = list(self._active.values())
        for job in active:
            await job.started.wait()
            if not job.task.cancelling():
                job.task.cancel()
        for job in active:
            try:
                await job.task
            except (asyncio.CancelledError, Exception):  # noqa: BLE001
                # Shutting down. Whatever could not end tidily is left to the
                # startup sweep, which marks it interrupted.
                continue

    async def _carry_out(
        self, job_id: uuid.UUID, kind: str, topics: TopicSet | None,
        started: asyncio.Event,
    ) -> None:
        started.set()
        try:
            await self._execute(job_id, kind, topics)
        except asyncio.CancelledError:
            async with self._lock:
                asked = job_id in self._cancelling
            if not asked:
                raise
            # Cancellation may have interrupted a database operation. Let
            # that session unwind, then settle through a fresh transaction.
            await self._finish_after_failure(
                job_id, "cancelled", say("Stopped before it finished"), topics,
                explains=self._handlers.get(kind),
            )
        except JobFailed as refusal:
            await self._finish_after_failure(job_id, "failed", str(refusal), topics)
        except Exception as failure:
            if database_lost(failure):
                logger.warning("Job %s (%s) lost the database", job_id, kind)
                message = say(DATABASE_LOST)
            else:
                ref = record_failure(logger, f"Job {job_id} ({kind}) failed", failure)
                message = with_ref(say("The job could not be completed"), ref)
            try:
                await self._finish_after_failure(job_id, "failed", message, topics)
            except Exception as unwritten:
                if not database_lost(unwritten):
                    raise
                self._unsettled[job_id] = ("failed", message)
        finally:
            async with self._lock:
                self._active.pop(job_id, None)
                self._cancelling.discard(job_id)

    async def _finish_after_failure(
        self, job_id: uuid.UUID, state: JobState, message: str,
        topics: TopicSet | None, *, explains: JobHandler | None = None,
    ) -> None:
        async with async_session_maker() as session:
            job = await session.get(Job, job_id)
            if job is not None and job.state not in TERMINAL:
                if isinstance(explains, ExplainsStop):
                    message = explains.stopped_message(job) or message
                await self._settle(session, job, state, message, topics)

    async def _execute(
        self, job_id: uuid.UUID, kind: str, topics: TopicSet | None
    ) -> None:
        handler = self._handlers.get(kind)
        async with async_session_maker() as session:
            job = await session.get(Job, job_id)
            if job is None:
                return
            if handler is None:
                # Nothing can do this work in this process. Said as a failure
                # rather than left queued for ever.
                await self._settle(
                    session, job, "failed", say("This server cannot carry out that job"),
                    topics,
                )
                return
            await self._begin(session, job, handler, topics)
            progress = Progress(
                session=session, job=job, topics=topics, steps=handler.steps, tell=self._tell
            )
            message = await handler.carry_out(job, progress)
            await self._settle(session, job, "succeeded", message, topics)

    async def _begin(
        self,
        session: AsyncSession,
        job: Job,
        handler: JobHandler,
        topics: TopicSet | None,
    ) -> None:
        job.state = "running"
        job.started_at = datetime.now(UTC)
        job.step_count = len(handler.steps)
        session.add(job)
        if self._tell is not None:
            await self._tell(session, job)
        await session.commit()
        await session.refresh(job)
        if topics is not None:
            await announce(topics, job.owner_id, event_of(job))

    async def _settle(
        self,
        session: AsyncSession,
        job: Job,
        state: str,
        message: str | None,
        topics: TopicSet | None,
    ) -> None:
        job.state = state
        job.message = message
        job.finished_at = datetime.now(UTC)
        if state == "succeeded":
            job.step_index = job.step_count
        session.add(job)
        if self._tell is not None:
            await self._tell(session, job)
        await session.commit()
        await session.refresh(job)
        if topics is not None:
            await announce(topics, job.owner_id, event_of(job))


async def recover_interrupted(session: AsyncSession) -> int:
    """End what a stopped process left running.

    A job whose row says `running` while nothing is running it is a lie a
    client would wait on for ever. Nothing is replayed: what a half-finished
    create left behind is a question for whoever looks at the service, and
    starting it again by ourselves is how one container becomes two.
    """
    # Only this process's own: another's are its to settle (D538).
    statement = select(Job).where(col(Job.state).not_in(TERMINAL), Job.process == "backend")
    stranded = list((await session.exec(statement)).all())
    if not stranded:
        return 0
    await session.exec(
        update(Job)
        .where(col(Job.id).in_([job.id for job in stranded]))
        .values(
            state="interrupted",
            # No request at startup: written in English.
            message=N_("The server stopped while this was running"),
            finished_at=datetime.now(UTC),
        )
    )
    await session.commit()
    return len(stranded)


def get_runner(request: Request) -> JobRunner:
    """The runner of the running application.

    Through the application rather than a module global, for the same reason
    the resource store is: what outlives a request belongs to the application.
    """
    runner = request.app.state.job_runner
    if not isinstance(runner, JobRunner):
        raise RuntimeError("The application has no job runner; is the lifespan running?")
    return runner


JobRunnerDep = Annotated[JobRunner, Depends(get_runner)]
