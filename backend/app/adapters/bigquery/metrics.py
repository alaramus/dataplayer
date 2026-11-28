"""What the billing project's jobs did in the last hour, for dashboards (D125, D487).

One `jobs.list` per poll, which costs nothing. Each reading is of the hour
before the poll, not of the time since the last one: a source is built afresh
for a poll and keeps nothing between polls, and an hour reads the same
whatever the polls' interval.
"""

import time
from collections import defaultdict

from app.adapters.bigquery.reports import read_jobs
from app.adapters.bigquery.session import BigquerySession
from app.adapters.metrics import MetricPreset, MetricRecipe, MetricSample
from app.core.translation import N_

WINDOW_SECONDS = 3600
JOBS_READ = 5_000


class BigqueryMetrics:
    def __init__(self, session: BigquerySession) -> None:
        self._session = session

    async def metric_samples(self) -> list[MetricSample]:
        since = int((time.time() - WINDOW_SECONDS) * 1000)
        jobs, _ = await read_jobs(self._session, since, JOBS_READ)
        done = failed = 0
        billed = processed = slot_ms = 0
        by_user: dict[str, int] = defaultdict(int)
        billed_by_user: dict[str, int] = defaultdict(int)
        for job in jobs:
            statistics = job.get("statistics") or {}
            query = statistics.get("query") or {}
            status = job.get("status") or {}
            if status.get("state") != "DONE":
                continue
            if status.get("errorResult"):
                failed += 1
            else:
                done += 1
            spent = int(query.get("totalBytesBilled") or 0)
            billed += spent
            processed += int(statistics.get("totalBytesProcessed") or 0)
            slot_ms += int(statistics.get("totalSlotMs") or 0)
            user = str(job.get("user_email") or "")
            by_user[user] += 1
            billed_by_user[user] += spent
        samples = [
            MetricSample("jobs", "done", float(done)),
            MetricSample("jobs", "failed", float(failed)),
            MetricSample("bytes", "billed", float(billed), unit="B"),
            MetricSample("bytes", "processed", float(processed), unit="B"),
            MetricSample("slots", "seconds", slot_ms / 1000, unit="s"),
        ]
        for user, count in sorted(by_user.items()):
            samples.append(MetricSample("users", "jobs", float(count), label=user))
            samples.append(MetricSample("users", "billed", float(billed_by_user[user]), label=user, unit="B"))
        return samples


PRESETS: tuple[MetricPreset, ...] = (
    MetricPreset(
        key="bigquery-jobs",
        name=N_("BigQuery jobs"),
        description=N_(
            "Jobs done and failed, bytes billed and processed, slot time, and who ran them, "
            "each over the last hour of a BigQuery billing project."
        ),
        recipes=(
            MetricRecipe("timeseries", N_("Jobs in the last hour"), (0, 0, 6, 5), "jobs"),
            MetricRecipe("timeseries", N_("Bytes billed in the last hour"), (6, 0, 6, 5), "bytes", ("billed",)),
            MetricRecipe("timeseries", N_("Slot seconds in the last hour"), (0, 5, 6, 5), "slots"),
            MetricRecipe("timeseries", N_("Jobs by who ran them"), (6, 5, 6, 5), "users", ("jobs",)),
            MetricRecipe("stat", N_("Bytes processed in the last hour"), (0, 10, 4, 4), "bytes", ("processed",)),
        ),
    ),
)
