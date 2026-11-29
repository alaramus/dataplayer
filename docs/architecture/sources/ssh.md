# SSH

A server reached over SSH as a source, the server key a connection trusts,
the SSH keys a person signs in with, and a database reached through an SSH
connection. Read this before changing how an SSH connection signs in, what it
trusts, where a private key is kept, or how a tunnel is opened.

Decisions here: D144, D145, D146, D147, D153, D154, D266, D282, D479.

```
backend/app/adapters/
├── credentials.py      SigningKey, KeyAccess, ServerKey, PinsServerKey
└── ssh/
    ├── keys.py         the one place asyncssh reads a key: make, import, describe
    ├── options.py      password or key, the folder, the pinned server key
    ├── session.py      signing in, the kept connection, the library's failures
    ├── reports.py      read-only System reports from the authenticated session
    ├── storage.py      SftpStorage: the server's files for the explorer (explorer.md)
    ├── terminal.py     the login shell in a pty (D149, ../terminals.md)
    ├── tunnel.py       forwarders on loopback for a database's tunnel (D282)
    └── adapter.py      SshAdapter(Explorer), the terminal, registration
backend/app/adapters/tunnels.py  the tunnel field, TunnelAccess, `reach`
backend/app/connectors/
├── tunnels.py          OwnerTunnels, which databases go through a connection
├── ssh_keys.py         SshKey, OwnerKeys, which connections use a key
├── keyring.py          passphrases held in memory for a while
└── ssh_key_routes.py   /ssh-keys
frontend/src/features/sshKeys/
├── SshKeysSection.vue  the keys, on the Preferences page
├── SshKeyDialog.vue    making one, or importing one
├── UnlockKeyDialog.vue opening a key that asks, for a span of time
├── UnlockKeyButton.vue "Unlock the key", and that window
├── SourceErrorBanner.vue a failed read, with the unlock when the key is locked
├── ServerKeyField.vue  the server key in the connection form
└── keys.ts             the words for a key's state, and the form's choice of keys
```

```
GET    /api/v1/ssh-keys/
POST   /api/v1/ssh-keys/generate
POST   /api/v1/ssh-keys/import
PATCH  /api/v1/ssh-keys/{key_id}
DELETE /api/v1/ssh-keys/{key_id}
POST   /api/v1/ssh-keys/{key_id}/unlock
POST   /api/v1/ssh-keys/{key_id}/lock
POST   /api/v1/connectors/server-key
```

## D144. An SSH server is the file explorer over SFTP, from where the connection stands

Rejected: listing a folder by running `ls -la` and parsing the output, and
reading, archiving and searching with commands of its own. Instead the
source is the file explorer (D150) over a storage that speaks SFTP, so it does
what the file source does — tables, SQL over files, the editor, archives,
search, paste — and nothing runs a command on the server: no name typed into a
form ever reaches a shell. The one shell is the terminal its owner types into
([D149](../terminals.md)).

- **The explorer stands in the connection's folder**, the user's home when it
  names none, and walks down from there. A node id is the path below that
  folder, and every segment must be a plain name — the file source's rule — so
  no `..` from a client becomes a path. The folder is where browsing stands,
  not a wall: the server's own permissions decide what the user may read, and
  somebody who wants the whole disk writes `/`.
- **A link is described by what it points at**, and a broken one is left out.
  A download refuses one, and so does a folder that passes through this server
  whole — for an archive, or a copy the server cannot make itself.
- **A table, a workbook, an archive or SQL reads a local copy** (D152),
  bounded to 200 MB a file; a larger one is downloaded instead. A recording, a
  PDF, a picture or a document is read on the server by range, whatever it
  weighs. A search by content reads files up to 1 MB.
- **A write is sent beside its name and moved into place.** A new name is
  claimed with the plain rename, which refuses an existing one; a replacement
  keeps the file's own permissions, so a script stays executable, and is moved
  over atomically where OpenSSH allows. The version a document was read as is
  its modification time and size.
- **A copy is the server's own** where it offers one (`copy-data`), and passes
  through this server otherwise, within the same 200 MB.
- **A folder of a server is not offered as a connection of its own**: the draft
  would carry this connection's credentials to the browser.
- **A stored connection keeps its connection** in the resource store (D10) and
  signs in again when the server has closed it. A check always signs in afresh.
- **The library's defaults that reach outside the connection are refused**:
  no `known_hosts` file, no agent, no key from `~/.ssh`, no `~/.ssh/config`.
- **`asyncssh` is imported only by `adapters/ssh`**, checked by import-linter.

Known deviations:

- **A folder always claims children.** Asking would cost a round trip per
  folder of a listing; an empty one opens to nothing.
- **A modification time counts seconds.** Two writes of one size within a
  second would look like one version, so the storage drops its copies of what
  it has just written and sets a replaced file's time at least a second past
  the one it replaced, by this server's clock. A change of the same size made by
  somebody else within the second of a read is not seen until the next one.
- **The address is the client's.** Fetching a server key opens a connection to
  a host the form names, the SSRF of D2's check-draft.

Spec: [An SSH source, its server key and its keys](../../decisions/2026-09-19-ssh-source-design.md)

## D145. A connection trusts one server key, pinned by a person before anything is sent

What stops a password or a signature going to a server that only claims to be
the one intended. Jenkins calls it "accept first connection", Bitbucket
Pipelines "fetch and add host"; this is the second, with the fingerprint shown
before anything is trusted.

- **The form asks the server for its key and shows its fingerprint** before a
  credential is typed into anything that sends it. Asking sends a greeting and
  nothing else: the key is exchanged before anybody signs in. ED25519 is asked
  for first, because `ssh_host_ed25519_key.pub` is what a person usually
  compares against; a server without one presents what it has.
- **The key is kept in the connection**, as the one `known_hosts` line it is.
  It is not a secret, so it is configuration; only the owner edits it.
- **Nothing connects while none is pinned**, and a server presenting any other
  key is refused before signing in, with a sentence that says so.
- **Trusting a new key is the owner's act** in the form: fetch, compare, trust.
  A reinstalled server is a real reason, and a silent re-pin would make the
  check worthless. The one exception is a server this application started
  itself (D153).
- **There is no "do not verify" setting.**
- **`POST /connectors/server-key`** describes the pinned key without a network
  call and, when asked, fetches the presented one and says whether they match.
  The comparison is the server's, so the client does not repeat it.

Spec: [An SSH source, its server key and its keys](../../decisions/2026-09-19-ssh-source-design.md)

## D146. SSH keys are a person's, apart from connections, and their private half is write-only

One key serves as many connections as its owner points at it, and replacing
it is one change. Coolify and Semaphore keep keys this way; Rundeck makes the
private half write-only.

- **A key is made on this server or imported.** Made is the default, ED25519
  (RSA for servers that refuse it): the private half never existed anywhere
  else, and a leaked key opens only the servers it was added to for this
  application. The public line ends in `dataplayer`, so a server's owner can
  tell which line of `authorized_keys` it is. An imported key is pasted or
  chosen as its file, which the browser reads and sends as the same text: the
  file is never uploaded, so an unencrypted private key never lands on this
  server's disk, even for a moment.
- **The private half is never read back.** No route returns it; what a person
  sees is the public line, the fingerprint and the connections that use the
  key. It is encrypted under the connector key (D4), itself encrypted under its
  passphrase when it has one.
- **A connection names a key by id**, and the driver is handed the key at the
  moment it signs in, through `AdapterContext.keys`. Only the owner's keys
  answer: a grantee reading a connection signs in with the owner's key (D33),
  and a draft signs in with its author's.
- **Which option names a key is read off the schema**, the way secrets are
  (D4): the store finds the connections that use a key without a list.
- **A key in use is not deleted**, and the refusal names the connections.
- **The keys are on the Preferences page**, and the connection form offers
  them as a choice; a field is marked `x-ui-purpose: ssh-key` and the screen
  fills the choice, so the form stays generic. The field's own list also makes
  and imports a key, copies a key's public half and deletes a key no
  connection uses, the row's buttons showing under the pointer; with no key yet
  the ways to make one stand in place of the list. Keys belong to the person,
  not to the source, so nothing about them sits on a page of the window where
  no field asks for one; a key made from the field is the one it takes.
- **`asyncssh` stays in its adapter**: the store asks `adapters/ssh/keys.py`
  what a key is, and never parses one itself.

Known deviations:

- **Anyone who holds the server's environment and its database can use a key
  kept without a passphrase, or with a stored one.** The connector key is in
  the environment. Only a passphrase that is asked for (D147) protects against
  that, and moving the connector key into a KMS is a decision about every
  credential, not this one.
- **A key is never rotated in place.** A new key is a new row.
- **A key is renamed only through the API.** The route exists; the
  Preferences page offers making, importing, unlocking and deleting.

Spec: [An SSH source, its server key and its keys](../../decisions/2026-09-19-ssh-source-design.md)

## D147. A passphrase is stored, or asked for and held in memory for 15 minutes, an hour or eight hours

AWX calls the second "prompt on launch"; `ssh-add -t` is the same idea for an
agent. It is the one mode in which a copy of the database and the environment
opens nothing.

- **The mode is the owner's, per key**: none, stored beside the key, or asked.
  A key that asks keeps no passphrase in the database.
- **An asked passphrase is held in this process only**, until its time is up
  or the key is locked by hand, and a restarted server holds none. The clock is
  the monotonic one, so moving the system clock keeps nothing open.
- **The key is asked for on every use**, not only on signing in, so a key that
  has been locked stops the source even while a kept connection is open.
- **A locked key is an error of its own kind**, `locked`, so a screen offers
  the passphrase rather than reporting a failure: the connection form inside
  the result of its check, a terminal above its screen, and every screen that
  shows a failed read of the source — the catalog, each viewer, the grid, a
  record, a chart, the details and the structure — through one
  `SourceErrorBanner`, so no screen can be added that reports a locked key as
  a dead end. Which key to open is found in the server's own list of which
  connections use which key, so only the owner is offered it. Unlocking
  re-reads what failed, and a `locked` answer is not retried, since asking
  again answers the same.
- **Unlocking checks the passphrase first**, so a mistyped one is said there.

Known deviations:

- **The keyring is a module, not something passed in.** Every place a source
  is built needs it, the health monitor among them, and that is made by a
  topic factory that takes nothing. It holds no connection and runs no task,
  and the backend is one process (D124).
- **A shared connection stops for its grantees while its owner's key is
  locked.** That is the time limit working, and the grantee cannot unlock it.
- **A query run and the relationship diagram say it without the button.** A
  run's failure is part of its history rather than a read to repeat, and the
  diagram gathers the failures of several reads into one sentence.
- **A source keeps the key it read for 30 seconds.** A listing is many requests
  of the server and each would read the database again. The keyring is still
  asked on every use, so locking takes effect at once; a changed passphrase
  mode waits out the 30 seconds.

Spec: [An SSH source, its server key and its keys](../../decisions/2026-09-19-ssh-source-design.md)

## D153. An SSH server this application started trusts the key it presented first

The catalog starts one like a PostgreSQL (D80): a template in
`services/templates.py`, the image `lscr.io/linuxserver/openssh-server` pinned
by tag, the one volume on its home `/config`, the account `dataplayer` with a
password made up here, and a connector filled from the same plan.

- **The key is pinned by the job, not by a person.** Nothing knows it before
  the container has made one, so the readiness probe asks for it first and
  answers with the options the source then succeeded with; the job saves those.
  The container was made moments before and is reached by its name on this
  server's own network, the path a PostgreSQL service is sent its password
  along with nothing checked. Every later connection is checked against it.
- **Which field holds the key is read off the schema**, by the purpose the
  form already uses (`ssh-host-key`), the way key references are (D146).
- **The key is asked for once it answers.** OpenSSH shuts out an address that
  keeps connecting without signing in, and asking for a key is that; a port
  nothing listens on yet refuses without counting.
- **An automatic start fills the home** with the sample files a development
  stack seeds into a personal home, written through the explorer's own storage
  from `explorer/samples.py`.
- **Its address is `ssh://user@127.0.0.1:port`**, written by the adapter, and
  stays without a password when the password is handed over: no SSH client
  takes one in an address (D89).

Known deviations:

- **The image is the one the development override runs**, with `latest` there
  and a pinned tag here.

Spec: [An SSH server this application starts](../../decisions/2026-09-19-ssh-service-design.md)

## D154. A started SSH server may be signed into with one of its owner's keys

A person who keeps their keys here (D146) has no reason to be handed a
password for a machine they started.

- **It is a fourth way to decide the password**, beside made up, typed and
  none (D88): `{kind: "key", key_id}` in a chosen start. The request names
  the key by id, as a connection does, and only the requester's own answers.
- **The template has a shape for it.** The image is told the public half as
  `PUBLIC_KEY` and turns password sign-in off; no password is made up at all.
  Without one the image lets its user use `sudo` freely, which inside a
  machine only that key opens is its owner acting on it. The connector signs
  in with `auth_method: key` and names the key, so it is listed among the
  connections that use it and the key cannot be deleted under it.
- **The public half is read when the server is started**, by the job rather
  than the request, so a retry starts it with the key as it is and a key
  deleted in between fails the job with a sentence that says so.
- **A locked key is refused before anything starts**, as `locked` (D147): the
  job signs in the moment the server answers, and a key waiting for its
  passphrase would fail that a minute later instead.
- **The job reads and fills the server as its owner**, with the owner's keys
  in the adapter's context; readiness and sample data got none before.
- **The window that says where it listens has no password to hand over**, and
  says that the key signs in.

Known deviations:

- **A key that locks while the server is starting fails the job** after its
  timeout, with the ordinary "did not answer in time".
- **Only the SSH server takes a key.** A key is a way into a machine; the
  databases keep their passwords.

Spec: [An SSH server this application starts](../../decisions/2026-09-19-ssh-service-design.md)

## D266. SSH reports connection and filesystem facts without running commands

The catalog starts with a `System` section and two read-only reports:

- **Connection** shows the saved host, port, user, authentication method and
  folder, the pinned server key's algorithm and fingerprint, the SSH server
  banner, and negotiated SSH algorithms plus SFTP version and remote-copy
  support when the library reports them. It never displays passwords, private
  keys or the public key material itself.
- **Filesystem** asks SFTP for `statvfs` at the configured browsing root and
  shows capacity, available space and inode counts. If the server does not
  provide these statistics, the report says so.

Both reports use the already authenticated SSH/SFTP session. They issue no
remote shell commands, preserving D144's boundary that only a person-typed
terminal opens a shell.

Spec: [SSH system reports](../../decisions/2026-10-25-ssh-system-reports-design.md)

## D282. A database names one of its owner's SSH connections as its tunnel

PostgreSQL and TimescaleDB, MySQL and MariaDB, ClickHouse and Redis declare
`ssh_tunnel`: the id of an SSH connection, or empty for directly. Rejected:
SSH fields in every database form, which would pin a bastion's key once per
database and make replacing a key as many edits as there are databases.

- **The host is the database's as the SSH server sees it.** The connection
  string, a copy's "same server" and every sentence name it; what a database
  is called internally adds the tunnel, because `db` seen from a bastion is
  not `db` seen from here.
- **A driver asks `AdapterContext.tunnels` where to dial** before every
  connection, and gets the address or a port on `127.0.0.1`. It never holds an
  SSH session; `asyncssh` stays in its adapter.
- **One forwarder per SSH server, account and target**, each connection to it
  a `direct-tcpip` channel of one signed-in session. Signing in and one probe
  channel happen when the address is asked for, so a refused key, a server
  with `AllowTcpForwarding no` or a target it cannot reach is said there. A
  dropped session is signed into again on the same port, so a pool keeps
  working; a forwarder unused for ten minutes closes.
- **Always the owner's SSH connection**, switched on and of type SSH; a
  grantee goes through it without being able to open it (D33, D146). A locked
  key answers `locked` before anything dials (D147).
- **An SSH connection a database goes through is not deleted**, and the
  refusal names the databases.
- **The development `sshd` forwards**: `deploy/sshd/allow-forwarding.sh`
  turns `AllowTcpForwarding` on, and CI does the same to its service.

Known deviations:

- **The forwarders are a module, as the keyring is.** The health monitor, the
  metrics collector and the search-keeper build sources with no resource
  store, and a forwarded port must outlive the pool that dials it. Each is
  bound to the event loop that made it.
- **A forwarded port is open to anything inside the backend's container**,
  as DBeaver's local forward is to the machine; the database still asks for
  its own credentials.
- **A backup does not go through a tunnel**: its program runs in a container
  of its own, which cannot reach this process's loopback. Neither does
  ClickHouse over HTTPS, whose certificate names the server, nor a tunnel
  through another tunnel.

Spec: [A database reached through an SSH connection](../../decisions/2026-10-30-ssh-tunnel-design.md)

## D479. "Reach through": the way to a server chosen before its host

The field D282 declares is read as **Reach through**, not "SSH tunnel": an
SSH connection is one carrier and a Kubernetes cluster another (D474). Its
stored name stays `ssh_tunnel`. Which types carry what is their capability,
never a list in the form: `tunnel` (`ForwardsPorts`), `socket_tunnel`
(`ForwardsSockets`) and `tunnel_targets` (`ListsTunnelTargets`). The field
says what it needs in `x-ui-tunnel` — a port, with the names of the host and
port fields it governs, or a socket (Docker's SSH connection, D405) — and the
form offers only the owner's connections that carry it, each as
"type · name", and draws it before the row of its host.

With a carrier chosen, the host says whose view it is ("The host as bastion
sees it"); one that lists where it leads (`GET
/connectors/{id}/tunnel-targets`, `own`) turns the host into a choice of its
places, a host typed before kept among them, and choosing one sets the port
to the place's first unless the port is already one of its ports. A
Kubernetes cluster lists its Services, then its running pods, at most 500, a
kind it may not list left out; a place leading to a pod whose image a type
declares (D417) says the type and offers that server's port first.

Spec: [2026-11-28-kubernetes-source-design.md](../../decisions/2026-11-28-kubernetes-source-design.md)
