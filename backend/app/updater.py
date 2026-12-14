"""The updater's process, assembled (D553): `python -m app.updater`.

What an update is is `app.updates.handler`; this is the loop around it, in
the pipeline runner's shape (D538): claim the queued job of this process,
carry it, and — when the job says the replacement updater is already
started — take this container away and stop. Settled jobs are its own to
settle; the backend's startup sweep never touches them (D81).
"""

import asyncio
import logging
import signal
import socket
import sys
import time
import uuid

from app.core import logs
from app.core.config import settings
from app.core.db import async_session_maker, database_lost, loop_factory
from app.core.logs import record_failure
from app.jobs.models import Job, JobProcess
from app.jobs.runner import JobRunner
from app.jobs.worker import BEAT_SECONDS, Worker, tell_moved
from app.updates.docker import StackDocker
from app.updates.handler import UpdateHandler

logger = logging.getLogger("app.updater")

PROCESS: JobProcess = "updater"
# How long it waits for work before it looks anyway: a job arrives by
# NOTIFY's wake, and this is what is left when one is lost.
LOOK_SECONDS = 2.0
RETRY_SECONDS = (1.0, 2.0, 5.0, 10.0)


async def _beating(worker: Worker) -> None:
    while True:
        await asyncio.sleep(BEAT_SECONDS)
        await worker.beat()


async def _replaced(job_id: uuid.UUID) -> bool:
    """Whether the job just carried asked this process to replace itself."""
    async with async_session_maker() as session:
        job = await session.get(Job, job_id)
        return bool(job is not None and (job.parameters or {}).get("replacing_updater"))


async def serve() -> None:
    stack = StackDocker.at(settings.DOCKER_SOCKET, settings.COMPOSE_PROJECT_NAME)
    handler = UpdateHandler(stack, deployment_dir=settings.SELF_UPDATE_DEPLOYMENT_DIR)
    jobs = JobRunner({handler.kind: handler}, tell=tell_moved)
    worker = Worker(PROCESS, jobs)
    logger.info("Updater started as worker %s", worker.id)
    beat = asyncio.create_task(_beating(worker))
    failures = 0
    started_at = time.monotonic()
    try:
        await worker.register()
        while True:
            try:
                await worker.settle_stale()
                job = await worker.claim()
                if job is None:
                    failures = 0
                    await asyncio.sleep(LOOK_SECONDS)
                    continue
                await jobs.wait_for(job.id)
                failures = 0
                if await _replaced(job.id):
                    # The replacement is started and this job is settled:
                    # take this container away, which ends this process.
                    logger.info("Updater replacing itself after job %s", job.id)
                    try:
                        await stack.remove(socket.gethostname())
                    except Exception as failure:
                        record_failure(logger, "This updater could not remove itself", failure)
                    return
            except asyncio.CancelledError:
                raise
            except Exception as failure:
                if not database_lost(failure):
                    record_failure(logger, "The updater's look failed", failure)
                await asyncio.sleep(RETRY_SECONDS[min(failures, len(RETRY_SECONDS) - 1)])
                failures += 1
    finally:
        beat.cancel()
        try:
            await jobs.aclose()
        except Exception as failure:
            if not database_lost(failure):
                record_failure(logger, "The updater's jobs could not stop tidily", failure)
        try:
            await worker.settle_own()
            await worker.deregister()
        except Exception as failure:
            if not database_lost(failure):
                record_failure(logger, "The updater could not settle its own jobs", failure)
        logger.info("Updater stopped after %.0f s", time.monotonic() - started_at)


async def _until_stopped() -> None:
    task = asyncio.create_task(serve())
    if sys.platform != "win32":
        # `docker compose stop` sends SIGTERM: the updater ends what it
        # carried as interrupted rather than leaving it for a stale beat.
        loop = asyncio.get_running_loop()
        for signum in (signal.SIGTERM, signal.SIGINT):
            loop.add_signal_handler(signum, task.cancel)
    try:
        await task
    except asyncio.CancelledError:
        pass


def main() -> None:
    logs.configure("updater")
    asyncio.run(_until_stopped(), loop_factory=loop_factory)


if __name__ == "__main__":
    main()
