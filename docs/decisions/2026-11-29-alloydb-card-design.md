# AlloyDB: a card of PostgreSQL with its own IAM sign-in

Decision D492. AlloyDB is Google's PostgreSQL, hosted on Google Cloud or run
anywhere as AlloyDB Omni. To the PostgreSQL driver it is PostgreSQL, so it is a
card of `postgres` (D377), not a type of its own.

## What it does

- **One card for both.** The AlloyDB card offers to start AlloyDB Omni here
  (`google/alloydbomni:17.10.0`, which takes the official image's
  `POSTGRES_USER`, `POSTGRES_PASSWORD` and `POSTGRES_DB`) and, for the hosted
  service, fills the form with the `postgres` database and user and TLS
  *Required, not verified*, with a note on where to connect. Omni's initdb
  is given `shared_buffers=128MB`: its own sizing failed initdb under the
  1 GB every service is allowed (D86), and a larger limit for one template is
  what D86 refuses. The value is written into its configuration and stays.
- **IAM of its own scope.** The `alloydb_iam` variant, *Google Cloud IAM
  (AlloyDB)*, is Cloud SQL's sign-in (D455) with a token for
  `alloydb.login`. AlloyDB refuses a `sqlservice.login` token, so Cloud SQL's
  variant cannot serve it. It also takes `cloud-platform`, which would hand
  every Google API to whoever reads the password; the narrow scope is taken
  because a direct connection cannot verify the server. The user is the
  principal as AlloyDB names it, cut from a pasted full email as Cloud SQL's
  is; a refusal names the AlloyDB Database User role and the cluster's IAM user.
- **The version names the product.** AlloyDB, hosted or Omni, reports plain
  PostgreSQL in `server_version`. Any visible `alloydb.` setting in
  `pg_settings` makes the version read "AlloyDB 18.4". `current_setting` is
  not used: hosted AlloyDB refuses it for its own settings to an ordinary role,
  even with `missing_ok`.
- **A running Omni container is recognised.** `google/alloydbomni` joins the
  images a Docker connection opens as PostgreSQL (D417).

## Rejected

- **One Google IAM variant for Cloud SQL and AlloyDB with a `cloud-platform`
  token.** Simpler, and both accept it, but the token would be a key to the
  whole project sent over TLS that AlloyDB's direct connections cannot verify.
- **A field on Cloud SQL's variant naming the product.** A choice hidden in a
  variant whose title says Cloud SQL; a variant of its own is what the
  authentication list shows.
- **Telling Omni from the hosted service in the version.** The setting that
  marks Omni is visible only to a superuser, and the ones that mark the hosted
  service change between releases.

## Known deviations

- **The server is not verified.** Google supports neither Verify CA nor Verify
  full on a direct connection; only the AlloyDB Auth Proxy or its connectors
  verify. A proxy run elsewhere is an ordinary host and port here.
- **The columnar engine is off.** Most views AlloyDB's extensions put in
  `public` refuse until `google_columnar_engine` is switched on, which Omni's
  initdb cannot do within a service's 1 GB. Such a refusal reads that the
  server is not set up for this; it used to read as an unreachable server,
  because psycopg files SQLSTATE class 55 under OperationalError.
- **Proven live once, by hand.** On 2026-11-29 a service account signed in
  from the application's container to AlloyDB 18.4 over a public IP. The
  tests mock Google's token endpoint; the Omni smoke test runs locally only.
