# Settings in the interface

Date: 2026-12-07. Decision: D548. Builds on D4 (secrets split by schema),
D34 (an administrator has rights over accounts), D124 (one backend process),
D538 (the pipeline runner) and D545 (keys made once into a volume).

## The problem

An administrator's only screen was Users. Every other choice about the
installation — how long a sign-in lasts, how much a person may store, where
mail goes, how many queries one person may run — was a line in `.env`, which
means a shell on the host, an editor and a restart. A person who installed
DataPlayer from the release compose file may never have opened `.env` at all.

## D548. Overrides in the database, over a listed set

### What can be changed and what cannot

The settings fall into three kinds, and the split is the decision:

1. The keys and the database's address cannot be in the database: the
   database is opened with one and its contents decrypted with the others.
   Changing an encryption key from a form would make what it protects
   unreadable. These are hidden: the page says whether one is set.
2. The settings that describe the container around the backend — the Docker
   socket, the storage root, the network, ports, the log directory — would be
   a lie if typed elsewhere than in the compose file that makes them true.
   They are shown, read-only, with their source.
3. The rest are the installation's policy: limits, time-outs, quotas, mail,
   the agent's ceilings. These are listed, one entry each, with a group, the
   bounds a form needs and when the change takes effect.

Listing the editable ones rather than marking the others means a new setting
is safe by default: shown, never changeable until somebody decides. Hidden is
decided by type (`SecretStr`) and by a short list of plain strings that are
secrets; a test reads every setting's name and fails on one that sounds like a
secret and is shown.

### Where an override lives and how it takes effect

A row per override, nothing per default. Deleting the row returns to `.env`.

The overrides are written onto the `settings` object itself. Every module
already reads `settings.X` at the moment it needs it, so a limit read at use
changes with no change to the code that reads it; the one at start is said to
need a restart. The backend is one process (D124), so applying the change in
the request that saved it is the whole of telling the backend. The pipeline
runner, the other process reading an editable limit, re-reads the table on its
schedule tick. `search-keeper` and `metrics` read none of them.

### Restarting

Offering a restart button was considered and dropped. The backend can end
itself and be restarted by the compose policy, but the pipeline runner and the
others would keep running on what they read, and the backend in development
runs under a reloader that does not come back the same way. The page instead
says which values wait for a restart and the command that does it.

### Rejected

- **Writing `.env`.** The file is the host's. In the release it sits beside
  the compose file, outside every container.
- **Every setting editable.** See the three kinds above.
- **A second, parallel set of settings for the interface.** Two names for one
  limit drift; one object with an override layer cannot.
