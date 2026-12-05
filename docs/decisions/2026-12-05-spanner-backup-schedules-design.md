# Spanner's backup schedules

Decision D542. It adds backup schedules to the Spanner source's backups
(D540–D541), which had left them out.

## Why

Checking backups on a paid instance found that Spanner had already given each
new database a schedule of its own, `default_daily_full_backup_schedule`: a
full backup every day, kept seven days. So every database there was being
backed up by something DataPlayer did not show, and a person could neither
see when nor stop it without the console of Google Cloud.

## What Spanner answered

Tried on a STANDARD instance of 100 processing units before anything was
written:

- A schedule is `databases/{db}/backupSchedules/{id}`: a crontab, a
  retention, a full or an incremental backup spec, an encryption config.
  Creating and changing it answer at once; there is no operation.
- `timeZone` is accepted and dropped: Europe/Berlin and an invented zone both
  came back UTC. `CRON_TZ=` in the text is an invalid crontab.
- A crontab more often than every twelve hours is refused with
  `INVALID_ARGUMENT`, a retention past 8784 hours too, a name taken with 409.
- Incremental backups are refused below the Enterprise edition with
  `FAILED_PRECONDITION`.
- `PATCH` with `updateMask=spec.cron_spec.text,retention_duration` changes
  both.
- The emulator answers 501 with no message, as it does to backups.

## The choices

- **Where.** A schedule belongs to a database, but a person looks for it
  beside the backups it makes. It is shown in a folder **Schedules** first in
  the instance's Backups folder, holding every database's, rather than under
  each database, whose children are its schemas.
- **The id.** `inst/schedules/db/name`. Putting it under `inst/backups/` was
  rejected: a backup may be called `schedules`, and then two nodes would
  share an id.
- **No job.** Every request answers at once, so the three actions are plain
  actions, unlike making a backup (D541).
- **UTC only.** The form says UTC and sends no zone, since Spanner would drop
  it silently and the schedule would run at another hour than the one asked.
- **Words, not a crontab.** The first form asked for a crontab, `0 3 * * *`,
  and its first reader could not tell what to write. It asks instead how
  often (every day, twice a day, weekly, monthly) and a time from a clock,
  with the browser's own time beside the UTC one; a crontab stays the last
  choice. A form of variants, one model per choice, was rejected: action
  forms draw plain fields, and a field shown under another's value is a
  smaller addition to the form than variants would be.
- **Refused before sending** where the rule is plain: a taken name, a missing
  database, incremental backups on STANDARD, a crontab without five fields.
  Judging the twelve-hour rule here would mean a crontab interpreter of our
  own; Spanner's message says it well enough.

## Not here

Linking a schedule to the backups it made, the creation window,
customer-managed encryption keys.
