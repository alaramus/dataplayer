# The source contract

For adding a source type, or changing what every source must answer. Every type, and
where the code they share sits: [README.md](README.md). What
a catalog shows of a node, and searching it, are in [catalog.md](catalog.md).

Timescale extension support is in [timescale.md](timescale.md): one PostgreSQL
identity, an instance-level feature answer alongside D13, and typed relation
specialisations. That file states what is implemented; this one does not keep a
second copy of it.

Decisions here: D1, D13, D183, D264, D377, D378, D510, D2, D2b, D2a, D98, D21, D2c, D8, D2d, D20.

## D1. A source type is registered in code

A driver class plus a Pydantic options schema next to it, registered by a
decorator. Storing a driver class name in a row was rejected: it leaves the
options with no typing and gathers them into one ever-growing file.

- There is no `adapter` table; `Connector.adapter_type` is a plain string key.
- Adding a source type needs no migration.
- A driver is imported when its type is first asked for: `registry.get`
  imports `app.adapters.<package>.adapter`, named in `registry.DRIVERS`, and
  `all_types` imports them all. Neither `app.adapters` nor a driver package's
  `__init__` imports a driver, so importing `ssh.keys` does not load the
  explorer and its DuckDB. A cloud account's provider loads the same way, by
  `issuer_for`. The backend loads every driver at its start (`app.main`); the
  metrics collector, the pipeline runner and the search keeper load only the
  drivers of connections they touch, which took each from about 340 MB to 140–160 MB.
  Tests hold that each package registers the type it is named for and that
  those three processes import no driver at their start.
- The SDK itself loads later than the type: a driver's imports of its SDK are
  `lazy import` (PEP 810), so even `all_types` at the backend's start registers
  types without holding SDKs; the SDK arrives when a session is first made or
  a name is first used inside a method. A name used at class creation — a base
  class, a module-level table of the driver's classes, a dataclass field's
  type — would load it with the type, so those are built on first use, moved
  to a module imported only then (`cassandra/policies`, `mysql/cursors`), or
  imported under `TYPE_CHECKING` with a quoted annotation. `httpx` and
  `psycopg` are the exception: the application itself uses them in every
  process. Measured in the backend container, importing `app.main` went from
  about 5.3 s and 372 MB peak to 2.1 s and 243 MB, and a running backend from
  422 MiB to 330 MiB.

Spec: [The connector registry and the adapter contract](../../decisions/2026-08-15-connector-registry-design.md)

## D13. A source type describes itself

`GET /adapter-types` answers from the class, before any connector exists, so a
capability list cannot drift from what the driver implements.

- `@register` takes a category — a `Literal`, so a typo does not compile — and
  a description.
- `capabilities_of` derives capabilities by `issubclass` against the capability
  protocols and from the titles of the action classes the driver declares.
  Nothing lists them by hand.
- A capability carries a title and, where a screen has had to ask about it, a
  `code` from a closed set to switch on. The titles are not what the catalog
  of types shows a person: that is the guide's short lists (D183). Codes are added when a question
  is asked rather than in advance; today there are nine, listed once as
  `CapabilityCode`, `search` and `content_search` among them
  ([D76](catalog.md#d76-a-search-is-a-read-of-the-catalog-and-the-words-are-the-filters)).
- `DeclaresActions` is a classmethod, not a `ClassVar`: a protocol holding data
  cannot be used with `issubclass`, and reaching for the attribute with
  `getattr` would be the `hasattr` dispatch [D9](actions.md) removed.
- The type catalog and the connection form are two windows rather than two
  steps, so editing an existing connection opens its form with no choice of
  type behind it.

Known deviations:

- **A capability is coarser than what a source does.** "Read rows" is true of
  PostgreSQL and of a file and says nothing about the file having no index to
  sort by. The finer answer is in `FetchResult`, which belongs to a connection
  rather than to a type.
- **A capability describes a type, not a node.** The file driver declares
  `Delete`, and the root of a connector may not be deleted.
- **A type's description is unchecked free text.** An empty string passes.
- **The catalog search knows no morphology.** Substring matching over name,
  category, description and the guide's short lists, so "migrations" does not
  find "migration" and a Russian word finds nothing.
- **Three categories, and three types.** Built for the registry D1
  anticipates.

Spec: [The catalog of source types, and creating a connection](../../decisions/2026-08-23-adapter-catalog-design.md)

## D183. A source type has a page in the user's guide, and the catalog reads its short lists from it

The catalog of types showed the derived capabilities as chips: thirty-two for
PostgreSQL, "Locate a node" and "Describe a relation" among them, and "Add
columns", "Drop columns" and "Edit rows" where a person means one thing. A list
of functions is what the driver can do; what a person choosing a source needs
is what they will be able to see and change, in their words.

- The user's guide is Markdown pages in `backend/app/guide/pages/`, about how
  the application works for the person using it, not about the code. One page
  per source type, `source-<type>.md`, and pages about the application,
  `connections.md` first. The agent reads the same pages through `read_guide`
  ([D359](../ai.md#d359-the-agent-reads-the-users-guide-through-a-tool)).
- A source page opens with `## What you can see` and `## What you can change`.
  Their top-level bullets, one line each, are `can_see` and `can_change` on
  `GET /adapter-types`, read by the server from the page: the catalog and the
  guide say one thing, written once.
- `capabilities_of` stays as it was, for the codes screens switch on (D13).
  The short lists are prose and nothing switches on them.
- `GET /guide/` lists the pages and `GET /guide/{key}` answers one. A key is a
  file's stem, looked up among the pages read at start and never joined onto a
  path (D8).
- A translation is `pages/<language>/<key>.md` under the same key; the
  request's language is served where it has a page, the English otherwise, and
  the short lists come from the page served (D227).
- **Guide** in the catalog's panel opens one guide window on the type's page.
  Links between pages are `other-page.md` and turn the same window; a second
  **Guide** turns it too. It is a floating window, so it stays while the
  connection is filled in.
- The same window is the **Help Center**, opened from the user menu or by F1
  on the page last read, the overview at first. Its left column lists every
  page under its section — the application's, then the sources' — in the order
  `GET /guide/` gives, with the page being read opened onto its `## `
  headings. Its search asks the search's guide provider on a lane of its own
  (D197, D200), so it finds what the header's field finds; while it has
  words, the column lists what was found instead of the contents.
- Tests hold that every registered type has a page with at least one thing to
  see, that a short item fits one line of the panel, and that every link names
  a page.

Known deviations:

- **The guide is written by hand.** A driver that stops doing something keeps
  its bullet until somebody edits the page; the capability list beside it
  cannot drift, and the guide can.
- **Translated pages lag behind English.** Russian, German, French, Chinese, Hindi,
  Spanish and Arabic pages exist (D227); a page a language lacks, or a new one, is shown in
  English.

Spec: [A user's guide, and the catalog's short lists](../../decisions/2026-09-28-user-guide-design.md)

## D264. A source type may show a card per product

A type that speaks to several products declares **faces** where it is
registered: the catalog's cards for it, each with a key, a title and the
service templates it offers. `mysql` shows MySQL and MariaDB (D228). Every card
is the type — the same form, the same driver, a connection of that type, the
server saying which product it is — so no second type exists to be chosen
wrongly. A card draws its own logo, opens the form under its own name and
offers only its own server (D244); categories count cards, and the search of
types matches a card's title as a name. A type without faces is its own card.

A connection keeps the card it was made from as its `face`: the card the
connection window was opened from, or the card whose template a service was
started from; one its type does not have is refused. A type without faces is
its own card, so its name is accepted and nothing is kept. Lists, tabs and windows
draw the connection as that card, MariaDB rather than MySQL, ScyllaDB rather
than Cassandra. A connection with none is drawn as its type.

Spec: [A source type shown as a card per product](../../decisions/2026-10-25-catalog-faces-design.md)

## D377. A product that is the original under another name is a card

Valkey and KeyDB are cards of `redis`, Redpanda of `kafka`, Percona Server of
`mysql`, and TimescaleDB, Citus and ParadeDB of `postgres`. Each has its logo and
a service template of its own image. A server that names itself is shown
by that name in its version: Valkey by `server_name`, KeyDB by its program,
Percona by `@@version_comment`. Citus and ParadeDB show as extensions (D119).
Redpanda's version is not shown, as Kafka's is not.

Hosted servers are cards with no template: Supabase and Neon, and Amazon RDS,
Azure Database and Cloud SQL once for PostgreSQL and once for MySQL. A card
fills in what its provider always names the same and says where the rest is
found. Sign-in is by password; a cloud's own sign-in is a later stage.
AlloyDB is both kinds at once, with an IAM sign-in of its own (D492).

- **A broker told its own name.** Redpanda's image hands its arguments to
  `rpk` with no shell, so it cannot read its address as Kafka's command does
  (D311). A template's command may hold `OwnName`, the container's name that
  the server decides, and Redpanda announces `<name>:9092`.
- **Smoke tests run locally.** Each product's image is in
  `compose.override.yml` behind `tools`, and its tests skip without it, even
  under `--require-services`. CI does not run them.
- **Logos.** Percona's mark is published in one colour, so the colour on its
  card was chosen here.

Spec: [Stage one of the sources roadmap: cards only](../../decisions/2026-11-17-stage-one-cards-design.md)

## D378. A product that answers its type differently is a card with a list

Dragonfly is a card of `redis` and TiDB a card of `mysql`. Each has a
template of its own image. The adapter recognises the product from what the
server says, works around what it does differently, and refuses what it
lacks with a sentence rather than a driver's error. The rule is that the
basic path works: connecting, the catalog, reading and editing rows, the
console. Anything else that fails is refused.

- **Dragonfly** refuses a `HELLO` sent before `AUTH`, which Redis answers.
  The Redis driver speaks RESP3, and so Redis 6 at least. A password is
  therefore sent with the `default` user inside `HELLO`. Everything else
  is as on Redis, and the version reads "Dragonfly 2.1.0".
- **TiDB** is its own flavour of `mysql`, numbered by its own release, 7.5
  and later. Its checks are read without `ENFORCED`, and are kept only while
  `tidb_enable_check_constraint` is on. It keeps processes, variables and
  status in `information_schema`, as MariaDB does. Backups, the plan as JSON
  and the sample data are refused. Its template's entrypoint is a shell
  that writes root's password into the file TiDB reads on its first start.
  The password is passed as an argument and quoted for SQL inside the
  script. A template that runs a shell rather than the image's own
  entrypoint names it in `entrypoint`, and one whose product has no sample
  data says so with `sample_data`.

Known deviations:

- **A read on TiDB is not kept from writing by the server.** TiDB takes
  `READ ONLY` as a word and nothing more. A read as of now would refuse
  writes, but it misses what was committed a moment earlier, so a read
  is an ordinary transaction that is always rolled back. The class of a
  statement keeps writes and DDL out of it, as before.
- **Stop does not end a statement on TiDB as it does on MySQL.** TiDB
  takes the `KILL QUERY`, but what comes back is not the interruption the
  console reports as cancelled.
- **TiDB's dashboard shows only the size.** `SHOW GLOBAL STATUS` has few
  of MySQL's counters; TiDB's own metrics are in Prometheus.

Spec: [Stage two of the sources roadmap: Dragonfly and TiDB](../../decisions/2026-11-17-stage-two-quirks-design.md)


## D510. Amazon's databases are cards of the types that speak to them

Aurora PostgreSQL and Aurora MySQL are cards of `postgres` and `mysql`: RDS's
authorities verified, a password or AWS IAM (D453), and a note on the writer
and reader endpoints; the RDS cards no longer say "Aurora too". DocumentDB is
a card of `mongodb` with RDS's authorities. DocumentDB refuses the retryable
writes every MongoDB driver turns on, so `retryWrites` is off for a host named
`*.docdb.amazonaws.com` or `*.docdb-elastic.amazonaws.com`, read from the
address rather than asked: the host is the cluster's own name through a tunnel
too. For the same reason the form no longer shows MongoDB's DNS seed list
(D457); the card, a pasted address or an Atlas cluster's name sets it. Keyspaces is a card of `cassandra` on
`cassandra.<region>.amazonaws.com:9142` over verified TLS at `LOCAL_QUORUM`,
signed in with an IAM user's service-specific credentials.

Each AWS card wears its service's icon from AWS's architecture set (RDS,
Aurora, DocumentDB, Keyspaces, S3, CloudWatch, EKS) rather than the one AWS
logo D377 gave hosted cards. AWS publishes the set for architecture diagrams
and other materials and says nothing of a product's interface; that is to be
settled before the application is published.

Known deviations:

- **No SigV4 for Keyspaces, no IAM for DocumentDB.** Both need their own
  plugin or mechanism; the cards sign in with a password.
- **Not tried against AWS.** The cards are checked against their forms and
  DocumentDB's client options only.

Spec: [AWS beside Google Cloud](../../decisions/2026-11-30-aws-sources-design.md)
## D2. Capabilities are optional protocols

A queue has no columns and an object store has no SQL, so a contract demanding
everything would force meaningless implementations.

- `DataAdapter` requires only `check_connection()`.
- Everything else is a separate `runtime_checkable` protocol — `SupportsCatalog`,
  `SupportsContent`, `SupportsFetch`, `SupportsActions`,
  `SupportsConnectionString`, `ParsesConnectionString` — that a route checks
  before using.
- An adapter that lacks a capability answers 501 instead of faking it.

Known deviations:

- **SSRF in `check-draft`, guarded only when the installation lists hosts.**
  The endpoint opens a TCP connection to an address supplied by the client,
  which lets an authenticated user map the internal network by response
  timing and error kind. Mitigated by a hard timeout and uniform error
  messages, and by the host allow-list `CONNECTOR_CHECK_ALLOWED_HOSTS`:
  host names, IP addresses and CIDR networks, comma-separated. Empty allows
  every address, which is what checking a connection ordinarily means.
  Listed, both check routes — the draft's and a saved connector's — refuse
  a host the list does not name before anything dials, and a name is
  allowed only when every address it resolves to is listed. The monitor's
  rounds and the data paths still dial what a saved connection says, and a
  driver re-resolves a name after the check, so the rebinding window D360
  names stands.
- **A source that has no catalog has not been seen.** Both types implement every
  capability, so nothing has yet had to say "this one has nothing to browse".
  The mechanism does not stand in the way, but the branch is untested and there
  is no wording for it.

Spec: [The connector registry and the adapter contract](../../decisions/2026-08-15-connector-registry-design.md)

## D2b. A driver is composed of capability modules

Splitting a driver by inheritance, with backups, monitoring, extensions,
replication and the producer moved into files of their own, still leaves one
class that every capability grows. One cut cannot absorb growth along many
capability axes at once.

- `postgres/session.py` knows how to reach the server and nothing else;
  `postgres/catalog.py` knows what to ask and nothing about connections;
  `postgres/adapter.py` is a thin facade.
- A new capability is a new module, not more lines in one class.

Known deviations:

- **It rests on review.** Nothing checks that a capability module keeps out of
  connection handling.

Spec: [The connector registry and the adapter contract](../../decisions/2026-08-15-connector-registry-design.md)

## D2a. Nodes differ by kind, not by source family

Grouping sources into families was rejected: the boundary is arbitrary for
ClickHouse, Kafka, Sheets or parquet-on-S3, and a misclassified source breaks.
One source may hold nodes of several kinds.

- `list_children()` walks a tree one level at a time.
- `CatalogNode` is a discriminated union; only `id`, `name` and `has_children`
  are shared, so a key cannot pick up a second meaning — a `schema` field
  holding a PostgreSQL schema name for one source and the literal
  `"directory"` for S3.
- Adding a kind means adding a class to the union.
- `list_children()` raises `AdapterError` rather than returning an empty list on
  failure: an empty node and a broken query must stay distinguishable.

Known deviations:

- **Catalog children are not paginated.** Bounded for PostgreSQL. A directory is
  not, so the file source refuses to list one holding more than 2000 entries
  rather than truncating silently. Adding a cursor changes the contract for
  every adapter.

Spec: [The catalog of a data source](../../decisions/2026-08-15-catalog-design.md)

## D98. Framework detection belongs to the schema's catalog metadata

- `SchemaNode.frameworks` carries typed detections with a framework id, title
  and literal table filter; absence is an empty list. The same metadata travels
  through the catalog and node path.
- A pure signature registry recognizes Django, Alembic, Liquibase and WordPress
  by their conventional marker tables, ignoring case. PostgreSQL supplies the
  table names from the schema query: ordinary and partitioned tables only,
  excluding system schemas. It reads no application rows.
- The catalog shows all detections from selected schemas, deduplicated by id.
  Each label toggles its source-issued text in the existing filter. Detection
  is independent of the filtered rows and follows the ordinary catalog cache
  and refresh rules, without a separate request or stored connector setting.

Known deviations:

- **Names are hints.** Renamed markers and custom WordPress prefixes are not
  recognized; a coincidentally named table may match. The filter shows matching
  table names, not every application model belonging to a framework.

Spec: [Framework detection in the catalog](../../decisions/2026-09-04-framework-detection-design.md)

## D21. The source answers where a node lives

A node id is the source's own string, so the party that built it is the only one
able to read it back. Splitting an id on the client would put a rule about
PostgreSQL ids into the screen and break on the third source type.

- `SupportsNodePath.path_to(node_id)` answers with every node from the root of
  the connector down to that node, the node itself last. `GET
  /connectors/{id}/catalog/path?node_id=…` exposes it.
- A source that lacks the capability answers 501; an id that names nothing
  answers 404. It is not part of `SupportsCatalog`: a source whose ids are
  opaque handles from someone else's API may have no way back up at all.
- `NodeNotFound` is a class of its own rather than an `AdapterError`, which
  means the source failed and is answered with 502.
- The path carries full `CatalogNode`s, so the same call serves a caller holding
  a reference that wants to know what it points at.
- Identity is the pair `(connectorId, nodeId)`, which panel ids and cache keys
  already used. A single string form of that pair stays an encoding the server
  can add later without touching an adapter.
- A path step is not a crumb: a schema is a step and a grouping, a directory is
  both. The screen translates one into the other by node role, in `locationOf`.

Known deviations:

- **A path is confirmed level by level.** PostgreSQL asks the server once per
  step. Two round trips for a relation is nothing next to being told a table
  exists when it does not, but a source with deep trees would want one query.

Spec: [A source says for itself where a node lives](../../decisions/2026-08-24-node-path-design.md)

## D2c. A query is never built from client strings

Rejected: formatting a template with client input, accepting a raw SQL
fragment guarded only by a blacklist, and defaulting to `limit=-1`.

- Filters are a closed set of predicates.
- Column names are validated against the relation before anything is assembled,
  identifiers go through `psycopg.sql.Identifier`, values through placeholders.
- `limit` has a default and a ceiling.
- Paging reports `has_more` by reading one row past the page rather than running
  `COUNT(*)`; the approximate total arrives on the catalog node. An exact count
  smuggled in as a pseudo-column, which clients have to know to discard, was
  rejected.

Spec: [Reading data](../../decisions/2026-08-15-fetch-design.md)

## D8. One directory per user, and no way out of it

The same rule as D2c for a source made of paths. A containment check made in
one branch of one method is easy to get wrong: one that lets through any
ancestor of the root lets the tree be walked up to `/`.

- `USER_STORAGE_ROOT / <user_id>` is created when the user is created.
- The root of a file connector is composed by the server from the connector's
  owner; the only option is a folder inside it. A client can name a path but
  never a root.
- Every path is checked against the root before anything is opened — one rule,
  in one place. A segment must be a plain name by the rules of both platforms,
  and symlinks are followed before the check. A name typed into a form, a
  filename inside a multipart upload and an archive entry name ([D53](datasets.md))
  all go through it.

Known deviations:

- **A home can outlive its user by a failure.** `crud.delete_user` removes the
  row, commits, then removes the files, so a user is never left able to log in
  with their files gone. If that last step fails the directory stays, and
  nothing in a deployment sweeps it up — `app.seed_storage` does, but it is a
  development tool.
- **Personal storage has no quota.** Nothing counts what a user has stored; only
  a single upload is bounded, by `MAX_UPLOAD_BYTES`.

Spec: [The file source](../../decisions/2026-08-21-file-explorer-design.md)

## D2d. A source states what it cannot do

Sorting a page in memory would make the order depend on where the reader
stopped; reading a whole file up to a size ceiling would make the answer depend
on the size of the file. So the refusal travels in the answer instead.

- Every `FetchColumn` carries `sortable` and its exact ordered list of
  `filter_operators`. A file answers `false` and `[]`, and the driver refuses a
  request that asks for either.
- The grid learns this from the first answer and stops offering what the source
  cannot do, without branching on the source type. A missing row estimate works
  the same way: a file has none, so the grid pages by `has_more` alone.
- A well-formed request that the data refuses is a 200 answer of its own kind,
  not an error. `NoReferencedRows` ([D36](relations.md)) and
  `NullabilityBlocked` ([D37](ddl.md)) are the same shape.

Known deviations:

- **A deep offset over a file costs a full scan.** Paging a file means skipping
  `offset` lines every time. Bounded by the limit ceiling, acceptable while
  pages are read in order.

Spec: [The file source](../../decisions/2026-08-21-file-explorer-design.md)

## D20. A switched-off connection is not a source

Switching off is not deleting: the connector stays in the list, readable and
editable, but the application will not connect to it.

- No catalog, no rows, no action, not even a manual check, and the health
  monitor leaves it out of its round.
- The refusal is written in `_adapter_for`, the one place a stored connector
  becomes a live adapter, so a route added later cannot forget to ask. Reading
  and editing go through `_get_or_404` and are untouched.
- The answer is 409. Not 404, because the connector exists and the list it came
  from says so; not 403, because it is the caller's own and rights are not what
  is missing.
- `enabled` is one field of a connector, edited where the others are, rather
  than a `/{id}/disable` route.

Spec: [The socket, health and a switched-off connector](../../decisions/2026-08-24-realtime-and-connector-health-design.md)
