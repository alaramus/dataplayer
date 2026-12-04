# The pipeline runner

Read this before changing where a pipeline's run, schedule or following is
carried out, how the backend hands it over and hears back, or what the runner
does when the backend or the database goes away. What a run, a schedule and a
following do is [pipelines.md](pipelines.md); jobs in general are
[jobs.md](jobs.md).

Decisions here: D538.

## D538. Pipelines run in a process of their own, handed over through the database

- **`pipeline-runner`**, a compose service of the backend's image running
  `python -m app.pipeline_runner`, carries out every `pipeline.run` and
  `pipeline.follow` job, comes when a schedule does (D179) and keeps a follower
  for every pipeline switched on (D315). The backend keeps pipelines,
  schedules and switches, queues jobs and reads what became of them; it runs
  none. `docker compose stop backend` stops no pipeline. Both need `db`.
- **A job names the process that carries it out** (`Job.process`). Run once
  now and a switch turned on write the job `queued` for `pipeline-runner`
  under D177's and D315's bounds, which are counts of rows under an advisory
  lock, and `NOTIFY dp_job_worker`. The runner claims the oldest queued row
  under `FOR UPDATE SKIP LOCKED` (`jobs/worker.py`), so two runners never
  take one job, and wakes on the notice or every two seconds without one.
  Run once now is refused with 503, `pipelines.no_runner`, while no runner
  has beaten for 30 seconds; the status line says so first (`no_runner`).
- **A claimed job carries its worker and a heartbeat** (`claimed_by`,
  `beat_at`), and each worker a row of its own (`JobWorker`), both beaten
  every look. The backend's startup sweep ends only its own jobs (D81). A
  runner ends a job whose worker has no row or whose beat is 30 seconds old;
  at a clean stop it ends its own as interrupted, "The pipeline runner stopped
  while this was running", and `ensure_followers` queues a new follower at its
  next start.
- **Stop is a row.** `POST /jobs/{id}/cancel` on a job of another process
  sets `stop_asked_at` and wakes the runner, which cancels the task at the
  same boundaries as before (D95, D168): "Stopped on request at …". A job no
  runner claimed yet is cancelled at once. Switch off asks every unfinished
  follower to stop.
- **What the runner says reaches the screens through the backend.** Each
  commit that moves one of its jobs sends `NOTIFY dp_job_moved` with the id in
  the same transaction; the backend listens (`jobs/relay.py`), reads the row
  and announces it on the jobs topic. Each connection it writes into is sent
  as `dp_connector_written`, which the backend's read cache forgets (D103). A
  notice lost while either was down costs nothing: the screens read the rows
  again (D81, D95). The footer, the status line and the history are as they
  were.
- **The database going away is waited out.** Every look that fails with the
  database gone is tried again after 1, 2, 5 and then every 10 seconds; the
  log says once that it was lost and once when it is back. A job that fails
  for it ends "DataPlayer's database could not be reached while this was
  running", written once the database is back if it could not be then. Of the
  schedule's times that passed meanwhile, the newest runs late and the others
  are noted missed, "the database could not be reached". Times passed while
  the runner itself was off stay D179's: noted missed, "the pipeline runner
  was off", and not caught up.
  Compose does not restart the runner with `db` for this reason: its
  `depends_on` waits for a healthy `db` at the start and nothing more.
- **Its log is `pipeline-runner.log`** on `app-logs` (D184): its start and
  stop, the database lost and back, each run's start with how late it is,
  each link's outcome and time, the run's end and length, skips and misses
  with their reason, followers started and stopped. Names and counts, never a
  row, a message or a statement. An unexpected failure is written with its ref,
  which the run's sentence carries.

Known deviations:

- **The runner has transfer slots of its own** (D168): eight in the backend
  for Paste, eight in the runner for pipelines.
- **A run may stay running up to 30 seconds** after a runner is killed
  without a clean stop, until another notices its heartbeat; a restarted one
  notices it at its first look after that.
- **A queued run waits while no runner is there**: Run once now refuses, but a
  follower queued by switching on sits queued until one starts.

Spec: [Pipelines in a process of their own](../decisions/2026-12-04-pipeline-runner-design.md)
