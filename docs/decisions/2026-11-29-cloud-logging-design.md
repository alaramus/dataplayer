# Cloud Logging as a read-only source

Decisions D497–D499. A Google Cloud project's log entries read as rows, with
the grid's filters turned into Logging's own filter language, and the audit
log as a table of who did what. There is no emulator, so it was built against
a real project, whose GKE cluster, Cloud SQL and AlloyDB had written logs.

## Facts, checked on 2026-11-29

- `logs.list` names every log of the project; `entries:list` reads entries of
  `projects/P` with a filter, `orderBy` of `timestamp asc|desc` and up to 1000
  entries a page, the next page by `pageToken`. A page may come back short
  with a token.
- Without a timestamp in the filter every kept entry is read; the oldest
  came first when sorted that way.
- `severity>=WARNING`, `resource.type="…"`, `logName="…"`, `field:"text"`
  and `SEARCH("text")` all work; a wrong value is a 400.
- An entry carries one of `textPayload`, `jsonPayload` or `protoPayload`.
  An audit entry's `protoPayload` names `serviceName`, `methodName`,
  `resourceName`, `authenticationInfo.principalEmail`,
  `requestMetadata.callerIp` and `status`.
- Reading needs Logs Viewer; the data-access audit log needs Private Logs
  Viewer as well. A refusal is a 403 for every log view.

## What it does

- **D497. A read-only source of reports.** The `cloud-logging` type signs in
  with a Google Cloud account (`GoogleAccessToken`) and names a project, the
  key file's when empty. Its catalog is *Entries* (every log), *Audit log*
  (the three audit logs), and a *Logs of the project* section listing every log of the
  project by its name. Each is a report (D55) read as rows; nothing is
  written. A new category, *Logs and events*.
- **D498. Filters are Logging's filter language, built here.** Each column
  offers a closed set of operators, and each operator is one expression of
  Logging's language with the value quoted and escaped: time ranges on
  `timestamp`, `severity>=` and `=` from Google's list, equality on the log,
  the resource type and the insert id, and *contains* on the message as a
  substring of the text, of `jsonPayload.message` or of the audit method.
  Nothing a client writes is passed as a filter. Only time sorts, either way.
  Pages are read by tokens: a token is kept for the page after each one
  read, and a deeper page walks from the nearest kept one, to ten thousand
  entries; deeper is refused with a sentence.
- **D499. The audit log is a table of who did what.** Its columns are read
  from `protoPayload`: the principal, the service, the method, the resource,
  the caller's address and the status code, beside the time, the severity
  and which of the three logs it came from. The principal, the service and
  the status filter by equality, the method and the resource by substring.

## Rejected

- **A filter typed in Logging's language.** It would be a client's string
  passed to the server, which D2 forbids; the grid's filters cover the
  common questions and the console covers the rest.
- **Offsets.** The API has none; a kept token per page is the cheapest walk.
- **Tailing live.** A later step; the grid's refresh reads the newest page.

## Known deviations

- **Entries are read a page at a time,** at most 60 requests a minute on
  Google's default quota; a walk to a deep page is several of them.
- **No export of every entry, no search, no metrics** in this step.

## Slices

One: the type, the reports, the filters, the audit table, the guide, tests
against a fake of the API and a live check.
