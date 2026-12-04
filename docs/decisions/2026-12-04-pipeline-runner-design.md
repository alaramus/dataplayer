# Pipelines in a process of their own

Decision D538. It moves where pipelines run. What a run, a schedule and a
following do stays as D177–D180, D312–D315 and D362–D364 have it.

## Why

A pipeline that copies data every ten minutes stopped whenever the backend
did: a deploy, a crash, `docker compose stop backend` to rebuild it. The
schedule ticked in the backend's lifespan (D179), a run was a task of the
backend's job runner (D177), and a follower too (D315). After a restart the
missed times were noted and not caught up, and a run in flight was ended as
interrupted. For transfers people leave running at night that is the wrong
default.

## Decision

- One compose service, `pipeline-runner`, the backend's image with its own
  command. Not a container a pipeline: a pipeline is a row, not a deployment,
  and a hundred containers for a hundred small jobs would cost more than they
  carry.
- All of a pipeline's execution goes there: Run once now, the schedule and
  following. One path, so a run behaves the same however it was started.
- The application database is the only thing both share. No queue of its own,
  no Redis (D104): a job is already a row, and the row can carry who claimed
  it, when it last said so and whether Stop was pressed.

## How it works

- `Job` gains `process`, `claimed_by`, `beat_at` and `stop_asked_at`;
  `job_worker` holds a row per live worker. A queued job of the runner is
  claimed with `FOR UPDATE SKIP LOCKED`.
- The backend wakes the runner with `NOTIFY` after queueing and after Stop; the
  runner looks every two seconds anyway.
- The runner announces through `NOTIFY` in the transaction that moves a job.
  The backend relays it to the jobs topic. Polling stays the fallback: the
  screens already read the rows on a timer while work runs (D95, D177).
- The backend's startup sweep ends only its own jobs; the runner ends what a
  dead worker left, by a missing worker row or a heartbeat 30 seconds old.
- The runner survives the database restarting: it waits, connects again and
  says so in its log. A run cut by the outage fails saying the database could
  not be reached; times that passed meanwhile run once, late, the rest noted.
- The runner writes `pipeline-runner.log` like the other processes (D184), and
  the log panel's process filter now comes from the server.

## Declined

- **Polling alone**, as `search-keeper` does (D214): a run started from the
  canvas should show its first step within a second, and a poll fast enough
  for that is a query a second for nothing most of the time.
- **Keeping the backend able to run pipelines when no runner is there**: two
  paths, and the one rarely used would be the one that breaks.
- **Refusing to switch a pipeline on without a runner**: the switch is the
  owner's intent and is kept; the status line says nothing runs.

## Checked

Backend tests for claiming by one worker, the backend's sweep leaving runner
jobs alone, stale heartbeats, Stop through the row, a run losing the database,
the loop reconnecting, times after an outage, the runner's log process and a
masked secret. By hand in Docker: a pipeline every five minutes ran with the
backend stopped and showed in the history and the runner's log once the
backend was back. `docker compose restart db` first restarted the runner
with it, because its `depends_on` said `restart: true`; without that the
runner logged the database lost and, seven seconds later, back, in one
process.
