# Cloud Logging

A Google Cloud project's log entries as rows, read with a Google Cloud
account; nothing is written. There is no emulator: the tests answer from a
fake of the API in the test file, written from what Google answered.

Decisions here: D497, D498, D499.

```
backend/app/adapters/cloud_logging/
├── options.py   the form: account, project
├── session.py   Logging API v2 on the REST session shared with Cloud Monitoring (D500)
├── entries.py   columns, filters said in Logging's language, rows, pages by tokens
└── adapter.py   the reports and fetch, registered as `cloud-logging`
```

The type is named `cloud-logging`, since a guide page's name takes no
underscore; the package is `cloud_logging`.

## D497. A read-only source of reports

The catalog is reports (D55): *Entries* (every log), *Audit log* (the three
audit logs) and *Logs of the project*, a section with each log by its name
from `logs.list`. A report's id is `entries`, `audit`, or `log:` and the log's
full name quoted; a log of another project is not found. The account's token
is `GoogleAccessToken`; the project is the form's or the key file's. A new
category, *Logs and events* (`logs`).

Spec: [Cloud Logging as a read-only source](../../decisions/2026-11-29-cloud-logging-design.md)

## D498. Filters are said in Logging's language, built here

Each column offers a closed set of operators, and each becomes one expression
of Logging's filter language with the value a quoted, escaped string literal:
`timestamp` ranges, `severity` equal or at least one of Google's levels, the
log, the resource type, the trace and the insert id by equality, `message` as
Logging's `:` on the text payload, `jsonPayload.message` and the audit method,
`resource` as `:` on the resource's labels. A value out of its set — a level
Google does not have, a time that is not one — is refused before Google is
asked. Only `timestamp` sorts. Pages are `entries:list` pages: the token of
the page after each one read is kept per question (filter, order, size), a
deeper page walks from the nearest one kept, counting entries rather than
pages since Google answers short pages, and ten thousand entries is as deep
as a page goes.

Known deviations:

- **60 reads a minute** is Google's default quota for the project; a walk to a
  deep page spends several.

Spec: [Cloud Logging as a read-only source](../../decisions/2026-11-29-cloud-logging-design.md)

## D499. The audit log is a table of who did what

The audit report reads the activity, data access and system event logs, and
its columns come from `protoPayload`: the principal, the service, the
method, the resource, the caller's address and the status code, beside the
time, the severity and which audit log. A refusal for the data access log is
the account's missing Private Logs Viewer.

Spec: [Cloud Logging as a read-only source](../../decisions/2026-11-29-cloud-logging-design.md)
