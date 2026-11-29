# Cloud Logging

The log entries of a Google Cloud project, read as rows: every log at once,
each log on its own, and the audit log of who did what. Logs of a GKE
cluster, Cloud SQL, AlloyDB and every other service of the project are here
without anything to set up. Nothing is written. How connections work in
general is on the [Connections](connections.md) page.

## What you can see

- Entries of every log of the project, newest first
- Each log of the project on its own
- The audit log: who did what, with which service and from where
- Entries filtered by time, severity, log, resource and text
- An entry's whole payload, as text or JSON

## Connecting

The **Connection** page of the window asks for:

- **Google Cloud account**: one of your [cloud accounts](cloud-accounts.md).
  It needs Logs Viewer, and Private Logs Viewer to read the data access audit
  log;
- **Project**: whose logs are read; empty is the project of the account's key
  file.

## The catalog

- **Entries** is every entry of every log.
- **Audit log** is the three audit logs of the project: admin activity, data
  access and system events. Its columns are the principal, the service, the
  method, the resource, the caller's address and the status code.
- **Logs of the project** lists each log by its name, such as `stderr` or
  `cloudaudit.googleapis.com/activity`.

## Reading entries

- The newest entries come first; sort by time to read the oldest first. No
  other column sorts.
- Filters: a time range on **timestamp**; **severity** equal to a level or
  from a level up (`WARNING` and worse); the **log**, the **resource type**,
  the **insert id** and the **trace** by equality; **message** and
  **resource** by the text they contain. The audit log filters by principal,
  service, method, resource, caller's address and status code.
- Pages go up to 10,000 entries deep. Narrow the time to reach older ones.
- Google allows 60 reads a minute by default; a deep page costs several.
