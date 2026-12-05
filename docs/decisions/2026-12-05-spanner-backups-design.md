# Spanner's own backups

Decisions D540 and D541. They add an instance's backups to the Spanner source
(D527–D534); backup schedules are not part of them.

## Why

D534 left backups out: the free instance and the emulator have none, so
nothing could have checked them. A paid instance does, and people who keep a
production database in Spanner restore from its backups, copy them to another
region and move their expiry — all in the console of Google Cloud until now.

## The choice against the obvious one

DataPlayer already has backups (D87): a dump program in a container writes a
file into the owner's storage, and putting it back replays the file. The
obvious move was to implement `SupportsBackup` for Spanner. It was rejected:

- A Spanner backup never leaves Spanner. Made through D87 it would be a read
  of every row through here, slow and billed as reads, for a file only
  DataPlayer could put back.
- It would lose what Spanner's backups are for: a version time inside the
  retention window, an expiry Spanner enforces, the instance's encryption,
  copies between instances and regions, and a restore that starts in minutes
  whatever the size.
- People would see two kinds of backup of one database, and only one of them
  in Google Cloud's console.

So a backup is an object of the instance, shown and acted on where it lives.

## Decision

- **D540.** An instance that keeps backups shows **Backups** first among its
  databases; each backup is a node of a new kind, `backup`, opened as a view
  (D419) and as JSON. Ids hold a slash (`inst/backups/name`), which no other
  Spanner id does. A free instance and the emulator show no folder.
- **D541.** Back up, Restore to a new database and Copy to an instance are
  owned jobs of one target (D123), cancelled in Spanner on Stop. Change expiry
  and Delete answer at once; Delete is previewed and blocked while a restore
  or a copy still reads the backup. The Operations report (renamed from
  Structure changes) carries backup, copy, restore and optimize operations.

## What was found on a paid instance

`dp-spanner-paid`, regional-europe-west1, 100 processing units, Standard
edition, on 2026-12-05:

- A backup of a database of three rows took 25 minutes; its operation said
  no percentage until it ended at 100.
- A ready backup of an empty-sized database arrives without `sizeBytes`.
- The free instance lists backups as `{}` and refuses one with
  `FAILED_PRECONDITION`, "not supported for free instances".
- The emulator answers 501 with `{"code": 12}` to every backup path,
  `backupOperations` and `databaseOperations` included.

## Not done

- A running unit's percentage in Activity: the job protocol carries outcomes.
- Backup schedules, incremental backups and customer-managed encryption keys
  on a new backup.
