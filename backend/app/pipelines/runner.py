"""The pipeline runner: every run, schedule and following of a pipeline, in a
process of its own (D538).

`python -m app.pipeline_runner` assembles it, the compose service
`pipeline-runner`. The backend keeps pipelines and schedules, queues a run as a job row and reads
what became of it; this process claims the row, carries it out, comes when a
schedule does and follows the topics of every pipeline switched on. Stopping
the backend stops none of it. The one thing both need is the database: while
it is away this process waits and connects again rather than exiting.
"""

import logging
import uuid

from app.adapters.cache import CacheHealth, DataCache
from app.adapters.resources import ResourceStore
from app.core.db import async_session_maker, database_lost, notify
from app.jobs.runner import JobHandler, JobRunner
from app.jobs.worker import WRITTEN, Worker
from app.pipelines.handler import handlers
from app.pipelines.scheduler import LATE, Scheduler
from app.pipelines.switch import ensure_followers
from app.search import kept
from app.transfers.handler import RunTransfer

logger = logging.getLogger(__name__)


class TellingCache:
    """The runner's read cache, which also tells the backend's what it wrote
    into: a memory cache is one per process (D103)."""

    def __init__(self, inner: DataCache) -> None:
        self._inner = inner
        self.get_or_load = inner.get_or_load
        self.observe = inner.observe

    async def invalidate_connector(self, connector_id: uuid.UUID) -> None:
        await self._inner.invalidate_connector(connector_id)
        try:
            async with async_session_maker() as session:
                await notify(session, WRITTEN, str(connector_id))
                await session.commit()
        except Exception as failure:
            # Not said is not wrong: the backend's entry expires by itself.
            if not database_lost(failure):
                raise

    async def health(self) -> CacheHealth:
        return await self._inner.health()

    async def aclose(self) -> None:
        await self._inner.aclose()


def pipeline_handlers(cache: DataCache, resources: ResourceStore) -> dict[str, JobHandler]:
    transfers = RunTransfer(cache, resources, kept.names_changed)
    return handlers(cache, resources, transfers)


class PipelineRunner:
    """One look at everything the runner owes: a heartbeat, what stopped, what
    was asked to stop, what came due and what is queued. Separate from the
    loop so a test can take one look without a process."""

    def __init__(self, jobs: JobRunner, worker: Worker, scheduler: Scheduler) -> None:
        self.jobs = jobs
        self.worker = worker
        self.scheduler = scheduler

    async def start(self) -> None:
        await self.worker.register()
        await self.worker.settle_stale()
        missed = await self.scheduler.settle_missed()
        if missed:
            logger.info("Noted %d schedules missed while the runner was off", missed)

    async def look(self, *, schedule: bool, missed_because: str = LATE) -> None:
        await self.worker.beat()
        await self.worker.settle_stale()
        await self.worker.settle_orphans()
        await self.worker.honour_stops()
        if schedule:
            await self.scheduler.tick(missed_because)
            await ensure_followers()
        await self.worker.claim_all()

    async def stop(self) -> None:
        await self.jobs.aclose()
        stopped = await self.worker.settle_own()
        if stopped:
            logger.info("Marked %d jobs interrupted as the runner stopped", stopped)
        await self.worker.deregister()
