"""The pipeline runner inside a test: no process, the same claim, Stop and
settling as `app.pipeline_runner` (D538).

The backend only queues a pipeline's job; a test that wants it carried out
claims it here, on the test's own loop, with the application's cache and pools.
"""

import asyncio
import uuid

from app.jobs.runner import JobRunner
from app.jobs.worker import Worker, tell_moved
from app.main import app
from app.pipelines.runner import pipeline_handlers
from app.pipelines.runs import PROCESS


class InTest:
    def __init__(self) -> None:
        self.jobs = JobRunner(
            pipeline_handlers(app.state.data_cache, app.state.resources), tell=tell_moved
        )
        self.worker = Worker(PROCESS, self.jobs)

    async def claim_all(self) -> int:
        """Carry out everything queued, as the runner's next look would."""
        return await self.worker.claim_all()

    async def started(self, job_id: uuid.UUID) -> None:
        await self.worker.claim(job_id)

    async def finished(self, job_id: uuid.UUID, seconds: float = 60.0) -> None:
        """Carry the job out if nobody has yet, honouring Stop asked through
        its row, until it ends."""
        if job_id not in await self.jobs.active_ids():
            await self.worker.claim(job_id)
        loop = asyncio.get_running_loop()
        deadline = loop.time() + seconds
        while job_id in await self.jobs.active_ids():
            assert loop.time() < deadline, f"job {job_id} did not end"
            await self.worker.beat()
            await self.worker.honour_stops()
            try:
                await asyncio.wait_for(self.jobs.wait_for(job_id), 0.1)
            except TimeoutError:
                continue

    async def aclose(self) -> None:
        await self.jobs.aclose()
        await self.worker.settle_own()
        await self.worker.deregister()


_current: InTest | None = None


def runner() -> InTest:
    """The runner of the test running now; the pipelines' conftest starts it."""
    assert _current is not None, "the pipeline_runner fixture is not in use"
    return _current


def set_current(current: InTest | None) -> None:
    global _current  # noqa: PLW0603 -- one runner a test, as one process a server
    _current = current
