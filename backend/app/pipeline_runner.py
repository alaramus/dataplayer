"""The pipeline runner's process, assembled (D538): `python -m app.pipeline_runner`.

What it does on each look is `app.pipelines.runner`; this is the loop around
it, the cache and pools it owns, and staying alive while the database is away.
"""

import asyncio
import logging
import signal
import sys
import time

from app.adapters.caches import build_data_cache
from app.adapters.resources import ResourceStore
from app.core import installation, logs
from app.core.config import settings
from app.core.db import async_session_maker, database_lost, listening, loop_factory
from app.core.logs import record_failure
from app.jobs.runner import JobRunner
from app.jobs.worker import WAKE, Worker, tell_moved
from app.pipelines.runner import PipelineRunner, TellingCache, pipeline_handlers
from app.pipelines.runs import PROCESS
from app.pipelines.scheduler import DATABASE_LOST, LATE, Scheduler
from app.services.crud import user_networks
from app.services.docker import DockerEngine
from app.services.engine import (
    SWITCHED_OFF_MESSAGE,
    NetworkJoins,
    NoEngine,
    ServiceEngine,
)

logger = logging.getLogger("app.pipeline_runner")

# How long it waits for a wake before it looks anyway: Stop and a queued run
# arrive by NOTIFY, and this is what is left when one is lost.
LOOK_SECONDS = 2.0
# How long it waits before connecting again, the longer the outage.
RETRY_SECONDS = (1.0, 2.0, 5.0, 10.0)


async def _read_settings(*, starting: bool) -> None:
    """The administrator's overrides (D548), at the start and on every tick."""
    async with async_session_maker() as session:
        await installation.load(session, starting=starting)


async def _join_networks(joins: NetworkJoins) -> None:
    """Put this process on the networks of services now running (D86)."""
    async with async_session_maker() as session:
        networks = await user_networks(session)
    await joins.sync(networks)


async def serve() -> None:
    try:
        await _read_settings(starting=True)
    except Exception as failure:
        # Not a reason to stay down: the first tick reads them again.
        record_failure(logger, "The settings' overrides could not be read", failure)
    cache = TellingCache(build_data_cache())
    resources = ResourceStore(
        max_entries=settings.POOL_MAX_POOLS,
        max_idle_seconds=settings.POOL_MAX_IDLE_SECONDS,
    )
    jobs = JobRunner(pipeline_handlers(cache, resources), tell=tell_moved)
    runner = PipelineRunner(jobs, Worker(PROCESS, jobs), Scheduler())
    # A pipeline reaches a service by container name only on its owner's
    # network, and this process is not on it until it asks (D86). Asked on
    # the same tick the settings are read, so a service started a moment
    # ago is reachable without waiting for a restart.
    engine: ServiceEngine = (
        DockerEngine(settings.DOCKER_SOCKET)
        if settings.SERVICES_ENABLED
        else NoEngine(SWITCHED_OFF_MESSAGE)
    )
    joins = NetworkJoins(engine)
    logger.info("Pipeline runner started as worker %s", runner.worker.id)
    started = False
    lost_at: float | None = None
    failures = 0
    next_tick = 0.0
    try:
        while True:
            try:
                async with listening([WAKE]) as listener:
                    if not started:
                        await runner.start()
                        started = True
                    missed_because = LATE
                    if lost_at is not None:
                        logger.info(
                            "The database is back after %.0f s", time.monotonic() - lost_at
                        )
                        lost_at, next_tick, missed_because = None, 0.0, DATABASE_LOST
                    failures = 0
                    while True:
                        schedule = time.monotonic() >= next_tick
                        if schedule:
                            await _read_settings(starting=False)
                            await _join_networks(joins)
                        await runner.look(schedule=schedule, missed_because=missed_because)
                        if schedule:
                            next_tick = time.monotonic() + settings.SCHEDULE_TICK_SECONDS
                            missed_because = LATE
                        await listener.notices(LOOK_SECONDS)
            except asyncio.CancelledError:
                raise
            except Exception as failure:
                if not database_lost(failure):
                    record_failure(logger, "The pipeline runner's look failed", failure)
                elif lost_at is None:
                    lost_at = time.monotonic()
                    logger.warning("Lost the connection to the database; trying again")
            await asyncio.sleep(RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)])
            failures += 1
    finally:
        try:
            await runner.stop()
        except Exception as failure:
            if not database_lost(failure):
                record_failure(logger, "The pipeline runner could not stop tidily", failure)
        await cache.aclose()
        await resources.aclose()
        logger.info("Pipeline runner stopped")


async def _until_stopped() -> None:
    task = asyncio.create_task(serve())
    if sys.platform != "win32":
        # `docker compose stop` sends SIGTERM: the runner ends its jobs as
        # interrupted rather than leaving them for the stale heartbeat.
        loop = asyncio.get_running_loop()
        for signum in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(signum, task.cancel)
    try:
        await task
    except asyncio.CancelledError:
        pass


def main() -> None:
    logs.configure("pipeline-runner")
    asyncio.run(_until_stopped(), loop_factory=loop_factory)


if __name__ == "__main__":
    main()
