"""What another process says about its jobs, relayed to the sockets (D538).

A worker has no sockets: it commits a job's move with a `NOTIFY`, and this
task, in the backend, reads the row and announces it on the jobs topic as the
backend's own runner would. A notice lost while the connection was down costs
nothing: the screens read the rows again (D81, D95).
"""

import asyncio
import logging
import uuid
from collections.abc import AsyncIterator
from contextlib import asynccontextmanager

from app.adapters.cache import DataCache
from app.core.db import async_session_maker, database_lost, listening
from app.jobs.models import Job
from app.jobs.runner import event_of
from app.jobs.topic import announce
from app.jobs.worker import MOVED, WRITTEN
from app.realtime.topics import TopicSet

logger = logging.getLogger(__name__)

# How long a listening connection waits before it looks again, and how long a
# lost one waits before it is opened again.
WAIT_SECONDS = 5.0
RETRY_SECONDS = 5.0


async def relay(topics: TopicSet, cache: DataCache, channel: str, payload: str) -> None:
    try:
        about = uuid.UUID(payload)
    except ValueError:
        return
    if channel == WRITTEN:
        await cache.invalidate_connector(about)
        return
    async with async_session_maker() as session:
        job = await session.get(Job, about)
    if job is not None:
        await announce(topics, job.owner_id, event_of(job))


async def _forever(topics: TopicSet, cache: DataCache) -> None:
    lost = False
    while True:
        try:
            async with listening([MOVED, WRITTEN]) as listener:
                if lost:
                    logger.info("Listening to the pipeline runner again")
                    lost = False
                while True:
                    for notice in await listener.notices(WAIT_SECONDS):
                        await relay(topics, cache, notice.channel, notice.payload)
        except asyncio.CancelledError:
            raise
        except Exception as failure:
            if not database_lost(failure):
                logger.exception("Relaying the pipeline runner's jobs failed")
            elif not lost:
                logger.warning("Lost the connection the pipeline runner is heard on")
            lost = True
        await asyncio.sleep(RETRY_SECONDS)


@asynccontextmanager
async def relaying(topics: TopicSet, cache: DataCache) -> AsyncIterator[None]:
    task = asyncio.create_task(_forever(topics, cache))
    try:
        yield
    finally:
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
