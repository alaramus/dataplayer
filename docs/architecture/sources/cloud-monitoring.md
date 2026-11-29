# Cloud Monitoring

Google's own measures of a Google Cloud project, reported to the dashboards'
store (D128) beside agents and other connections. Read with a Google Cloud
account; nothing is written. There is no emulator: the tests answer from a
fake of the API in the test file, written from what Google answered.

Decisions here: D500, D501.

```
backend/app/adapters/google_rest.py      a Google REST API with the account's token, shared with Cloud Logging
backend/app/adapters/cloud_monitoring/
├── readings.py  what a poll reads: one timeSeries.list per reading, newest points as samples
└── adapter.py   the form, the check, the presets, the report, registered as `cloud-monitoring`
```

## D500. A source whose metrics are Google's

The type implements `SupportsMetrics`. Each reading in `READINGS` is a Google
metric with its aligner, its reducer across the metric's own labels and the
resource label that tells series apart; a poll runs them all at once and
takes each series' newest point. Ratios become percent, counts rates per
second (`ALIGN_RATE`). One reading refused leaves the others; all refused is
the poll's failure. Series Google answers twice for one label are combined as
the reducer would. Hidden BigQuery datasets (`_…`) are left out, and a Cloud
SQL instance is named without its project. `GoogleRest` holds the token, the
project and refusals by status; each API brings its own words.

Known deviations:

- **Bucket bytes and objects lag a day**, as Google writes them once a day.
- **200 series a reading** at most.

Spec: [Cloud Monitoring as a source of metrics](../../decisions/2026-11-29-cloud-monitoring-design.md)

## D501. Four layouts and a report of the readings now

Presets `gcp-gke`, `gcp-cloudsql`, `gcp-bigquery` and `gcp-storage`; a test
holds every recipe to a metric and field a reading produces. The catalog is
one report, *Readings now* (`now`), the samples of a poll as rows of metric,
field, what it is of, value and unit, sorted and filtered here.

Spec: [Cloud Monitoring as a source of metrics](../../decisions/2026-11-29-cloud-monitoring-design.md)
