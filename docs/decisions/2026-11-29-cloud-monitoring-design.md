# Cloud Monitoring as a source of metrics for dashboards

Decisions D500–D501. Google's own measures of a Google Cloud project — GKE
nodes and namespaces, Cloud SQL instances, BigQuery, Cloud Storage buckets —
reported to the dashboards' store beside what agents and other connections
report, through the same switch a PostgreSQL connection has (D128). Built
against a real project with a GKE cluster, BigQuery datasets and buckets.

## Facts, checked on 2026-11-29

- `projects.timeSeries.list` takes a filter on `metric.type`, an interval,
  and an aggregation: `alignmentPeriod`, `perSeriesAligner`,
  `crossSeriesReducer` and `groupByFields`. Points come newest first.
- Reading Google's built-in metrics is free; Monitoring Viewer reads them.
  A refusal is a 403.
- GKE's `node/memory/allocatable_utilization` is one series per memory type
  (evictable and not); summed they are the node's share.
- BigQuery's `query/count` may come back as several series without a
  grouping, one per location. Datasets whose name begins with `_` hold
  query results.
- A bucket's `storage/total_bytes` and `object_count` are written once a day;
  `api/request_count` and `network/sent_bytes_count` are counts turned into
  rates by `ALIGN_RATE`.
- A Cloud SQL `database_id` is `project:instance`.

## What it does

- **D500. A source whose metrics are Google's.** The `cloud-monitoring` type
  signs in with a Google Cloud account (`GoogleAccessToken`) and names a
  project, the key file's when empty. It implements `SupportsMetrics`: each
  poll runs one `timeSeries.list` per reading, all at once, each aligned over
  a period and reduced across the metric's own labels to one series per
  node, namespace, instance, dataset or bucket; the newest point is the
  sample. Ratios are drawn as percent, counts as rates per second Google
  computes. One reading refused leaves the others; every one refused is the
  poll's failure. Series Google still answers twice for one label are
  combined as the reducer would, since the store keeps one series per
  metric, field and label. Logging and Monitoring share one REST session
  (`google_rest.py`): the token, the project, and refusals by status worded
  per API.
- **D501. Four layouts and a report of the readings now.** The type offers
  *GKE nodes and namespaces*, *Cloud SQL instances*, *BigQuery from Cloud
  Monitoring* and *Cloud Storage buckets* as presets. Its catalog is one
  report, *Readings now*: what a poll reads at this moment as rows, sorted
  and filtered here.

## Rejected

- **A metric type typed by the user.** It would be a client's string sent as
  a filter (D2); the readings are a closed set, and a new one is a line in
  `readings.py`.
- **Reading history from Google into the store.** The store keeps what polls
  read from when reporting is switched on, as for every connection.
- **A provider outside the connections.** Access, sharing and the switch
  already belong to a connection (D128).

## Known deviations

- **Bucket bytes and objects lag a day**, as Google writes them.
- **At most 200 series a reading**; a project with more nodes or buckets
  shows the first ones Google lists.

## Slices

One: the type, the readings, the presets, the report, the shared REST
session, the guide, tests against a fake of the API and a live check.
