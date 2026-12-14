# Updating the application from the interface (D553)

A person who started DataPlayer from Docker Hub should be able to update it
from Administration, without returning to the host. This spec is the argument
behind D553 in [release.md](../architecture/release.md); the statement itself
lives there.

## What exists today

- A release is one image (`alaramus/dataplayer`, tags `1.2.3` and `latest`)
  and one compose file the website's setup fills in (D544). Updating is
  `docker compose pull && docker compose up -d` on the host; six services
  share the image, and `prestart` migrates before the rest start.
- The backend has no Docker socket in the release file: that line stays
  commented unless managed services are wanted (D82, D86). The image carries
  no version of the application at all — the tag lives only in the release
  workflow — so nothing in a running installation can say which version it is.
- Long work is a job row (D81). A job a process other than the backend carries
  is claimed by that process as a *worker* (D538): the pipeline runner is the
  existing example, and a backend restart settles only its own jobs.

## The decision

**An `updater` service, in the same image, in the local release file.**
It is a long-lived process (`python -m app.updater`) beside `metrics`,
`search-keeper` and `pipeline-runner` — not a one-shot like `prestart`,
which runs its migrations and exits. It holds the Docker socket and a
read-write mount of the folder the compose file lives in; the backend holds
neither (managed services may still mount the socket in the backend, a
separate decision with a separate switch, D82).

**The offer is the administrator's, and says why when it cannot be used.**
Administration gains an *Update* section of its own, beside Users and
Server settings and the administrator's alone like them (D549) — a screen
buried among the settings screens is found only by somebody who already
knows to look there:

- *Local* (one's own computer or a company network): the current version, a
  check against the newest release, and one button. The check asks the
  GitHub release of `alaramus/dataplayer` — the release workflow already
  publishes the image and the compose file there (D544) — and compares
  versions. It is asked for, on the button; no background polling and no
  phoning home.
- *Internet*: no updater service in the generated file at all, and the
  screen says so, with the command to run on the host instead. Hiding the
  screen would leave the administrator guessing (D82: a screen that offers
  what will be refused lies; one that hides what exists confuses). The API
  refuses the same way — the disabled button is not the guard.
- *Checkout*: the same honesty, other words: this installation is rebuilt
  from sources on the host, there is no image to pull.

Which place an installation is in is a setting the compose file writes
(`DEPLOYMENT_PLACE`, shown, never editable — D548's shown kind, because it
is tied to the compose file and the machine). The website's setup derives it
from the same answer it already asks — where the installation runs — so the
person installing answers nothing new. The downloaded template, which
defaults to `http://localhost:8000`, defaults to *local*.

**Pressing the button writes a job; the updater carries it.** The route is
the administrator's, refuses unless the place is local, re-checks the newest
release rather than trusting a version the client named, and writes an
`installation.update` job owned by the administrator with
`process = "updater"`. One at a time is enforced by the job admission, not
by the screen. Progress is named steps in the footer, as every job's is
(D95), and the row is the authority after the backend comes back (D81).

## What the updater does

The updater cannot be the backend: the process that updates dies when its
own container is replaced, and a carried-out-by-the-backend job is settled
`interrupted` by the next start (D81). So the updater recreates the stack
through the Engine API, from each running container's own inspected
configuration — image replaced, name, networks, volumes, env and labels
carried over — in the order the stack's own `depends_on` declares:

1. pull `alaramus/dataplayer:<newest>` and pin its digest;
2. if a `DATAPLAYER_VERSION=` pin sits in the `.env` beside the compose
   file, move it to the new version, so a later manual `docker compose up`
   does not quietly reinstall the old one;
3. recreate and run `keys`, then `prestart`, to completion — a failed
   migration stops here, with the old version still serving;
4. recreate the backend and wait for its health check to answer;
5. recreate `metrics`, `search-keeper` and `pipeline-runner`;
6. start a replacement updater from the new image, then remove its own
   old container. The job is settled *succeeded* before that last step, so
   nothing is left waiting on a dead process.

If the new backend does not answer, the same recreation runs backwards with
the image references recorded before the pull, and the job ends *failed*
saying the previous version was restored — or, when even that does not
answer, saying to restore it from the host.

Two deliberate properties:

- **The updater never accepts an image a client named.** The route resolves
  the newest release itself; the job carries only the version it resolved,
  and the updater pulls that version of the one release repository. A
  stolen administrator session can install the newest official version,
  not an arbitrary image on the host. The socket this costs is the whole
  host (D86), which is why this service exists only where the person who
  runs the installation is the person who runs the machine — and why the
  internet installation does not get one.
- **Recreation is through the daemon, not `docker compose`.** The image
  ships no compose CLI, and a compose invocation inside the updater would
  have to resolve the host folder's paths through the daemon. Recreating
  from inspect keeps the running installation's actual configuration —
  including answers the website baked into its file. The price is in the
  deviations below.

## Rejected

- **The backend updates itself over its managed-services socket.** It dies
  mid-job (above), `SERVICES_ENABLED` is a different switch for a different
  power (D82) and must stay independent — a local installation that never
  uses managed services must still update — and the engine's call set is
  deliberately bounded to this application's own labelled containers (D86);
  the stack's containers are not.
- **A ready-made watcher (Watchtower and its kin).** It would recreate
  containers by label on its own schedule: no version check or confirmation
  in the interface, no `keys`/`prestart` ordering, no health-gated rollback,
  and a third party's container holding the socket instead of a small
  process of this image.
- **Behind an opt-in profile.** A person who can return to the host to
  switch it on can run the pull command there; the button then serves
  nobody. Local means always; internet means never, which is why the place
  is decided by the setup's existing question, not a new one.
- **Hiding the screen where it cannot be used.** Rejected at the top: the
  administrator must learn *that* it is blocked, *why*, and the command
  that does it by hand — otherwise the support question is "where did the
  update button go".

## Known deviations

- **Only the official repositories can be checked.** The newest version is
  read from `alaramus/dataplayer`'s GitHub releases, which is where D544
  publishes. An installation running a differently named image
  (`DATAPLAYER_IMAGE`) is told the check is unavailable rather than being
  offered an update the updater could not pull. Checking a custom registry
  is future work, not a silent fallback.
- **A new compose file is not applied by an update.** Recreating from
  inspect preserves the file the installation actually runs; answers the
  website baked into it would be lost by replacing the file. A release that
  changes `release/compose.yml` therefore reaches an installation only when
  its administrator re-downloads the file (or re-runs the website setup) —
  releases must keep working with the previous file, and the `.env` pin is
  still moved so the old file at least names the new image.
- **Rollback restores code, not data.** A migration that ran is not undone;
  rolling back to an image whose schema expectations the migrated database
  no longer meets can fail, and then the job says to restore from the host.
  The confirmation dialog says the database change cannot be undone before
  the administrator presses the button.
- **Stop does not stop an update in flight.** Once the updater claims the
  job, asking to stop is answered at the next step boundary before anything
  was replaced, and ignored after: a half-recreated stack is worse than a
  finished update (the backend's own jobs leave completed effects in place
  on cancel, D81). A queued, unclaimed job cancels as any other.
- **No image signature is verified** — the known deviation D86 already
  carries for pulled images. The digest is pinned from the pull for the
  duration of the update, and the repository is fixed; signing the release
  image would close this for every pull, not only this one.

Spec: [Updating the application from the interface](../decisions/2026-12-14-self-update-design.md)
