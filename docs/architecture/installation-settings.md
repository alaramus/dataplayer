# Settings an administrator changes

Read this before adding a setting to `app/core/config.py`, before letting the
interface change one, or before changing what Administration's Server settings
section shows. Accounts are [access.md](access.md); where `.env` comes from is
[release.md](release.md) and [backend.md](backend.md).

Decisions here: D548.

## D548. An administrator overrides a listed set of settings in the database, every other one is shown or hidden

- **Every setting is one of three kinds**, decided in
  `app/core/installation.py`:
  - *editable* — listed in `EDITABLE` with its group, its bounds and when it
    takes effect. Limits, time-outs, quotas, mail, the agent's ceilings.
  - *hidden* — a `SecretStr` by its type, or a plain string named in
    `HIDDEN`: the keys, the database's address, the cache's address and
    password, the first administrator's password. The page says only whether
    one is set.
  - *shown* — everything else, read-only, by its variable's name.
    These are tied to the compose file and the machine (`DOCKER_SOCKET`,
    `SERVICES_ENABLED`, `USER_STORAGE_ROOT`, ports): a value typed into the
    interface would not change the container around it.

  A new setting is *shown* unless it is listed; a test fails on a setting
  whose name says key, password, secret or address and that is neither hidden
  nor named in the test as harmless.
- **An override is a row of `installation_setting`**: the name, the value as
  JSON or, for a secret (`SMTP_PASSWORD`), sealed under the connector key
  (D4), when and by whom. No row is the value from `.env` or the default.
  The order is default → environment → override; deleting the row is
  "back to `.env`".
- **A value is checked by the field's own type and bounds**, plus the bounds
  the entry adds, through the same Pydantic annotation the environment goes
  through. The client is sent the type and the bounds and checks nothing of
  its own beyond them.
- **Overrides are written onto the one `settings` object**, so code keeps
  reading `settings.X` and knows nothing of this. The backend loads them
  first thing in its lifespan, before anything sizes itself from a setting,
  and applies a change at once (D124: there is no second backend to tell).
  The pipeline runner loads them at its start and again on every schedule
  tick, so a limit it reads is current within `SCHEDULE_TICK_SECONDS`.
- **`now` or `restart` is said per setting.** `now` is read where it is used;
  `restart` is read once when the process starts (the result store, the
  transaction lease, the search's limits). For a `restart` one the page says
  when the value asked for differs from the one in effect, and the change
  waits for `docker compose restart backend`. The interface offers no
  restart: the backend cannot restart the other processes, and half a restart
  is worse than none.
- **A row says what the setting does and when a change takes effect,
  nothing else.** Where the value came from and the variable's name are
  answered by the API (`source`, `base_value`) and not drawn: they were noise
  to the person changing it. A setting changed here offers its original value
  back. When a change takes effect is a badge beside the title.
- **One Save for every change.** A changed row waits, across the screens,
  until Save sends all of them in one `PATCH`: checked together and written
  in one transaction, so a refused value saves none. A switch is a change
  like a field, not saved as it turns.
- **A screen per group.** Administration lists the groups under Server settings
  (`/admin/settings/mail`), and the last of them is the read-only table:
  forty settings on one page were too many to find one in. A section of the
  kit may have parts (`PageSection.children`) for this reason.
- **A browser does not fill them.** The mail server's user and password are
  not this site's sign-in: the fields say `autocomplete="off"` and
  `new-password`, and the attributes the password managers read.
- **Superusers only.** `GET /installation/settings`,
  `PATCH /installation/settings`, `DELETE /installation/settings/{name}`
  answer 403 to anybody else, 404 to a name that is not a setting and 422 to
  one that is not editable or a value out of bounds, naming it. A secret is never sent
  back, nor what `.env` holds for it.

Rejected: writing `.env` from the backend. The file belongs to the host and
reaches the container as environment; the container cannot write it, and three
other processes read the same settings. Rejected too: every setting editable.
The keys cannot live in the database they open, and the compose-bound ones
would show a value the installation is not running.

### Known deviations

- Settings read at import time (a route's query default such as
  `QUERY_PAGE_DEFAULT_ROWS`) are not editable: an override is loaded after the
  import and would never apply.
- `search-keeper` and `metrics` load no overrides: none of the editable
  settings is read there.

Spec: [Settings in the interface](../decisions/2026-12-07-installation-settings-design.md)
