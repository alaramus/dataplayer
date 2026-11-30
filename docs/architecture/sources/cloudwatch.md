# CloudWatch

An AWS region's log groups, CloudTrail's event history and Amazon's own
metrics, read with an AWS account; nothing is written. Two types share one
way of asking AWS. There is no emulator for all of it: logs and metrics
answer through moto in the tests, CloudTrail from a fake of its one call.

Decisions here: D505, D506, D507, D508.

```
backend/app/adapters/
├── aws_api.py             an AWS API with the account's keys, shared (D505)
├── page_tokens.py         pages walked by tokens, shared with Cloud Logging (D506)
├── cloudwatch_logs/
│   ├── options.py         the form: account, region
│   ├── events.py          a group's events, filters as FilterLogEvents' own
│   ├── trail.py           CloudTrail's LookupEvents as rows
│   └── adapter.py         the reports and fetch, registered as `cloudwatch-logs`
└── cloudwatch_metrics/
    ├── readings.py        what a poll reads, ListMetrics then GetMetricData
    └── adapter.py         the form, layouts and the report of readings now
```

## D505. CloudWatch Logs is a read-only source of reports

The catalog is reports (D55): *CloudTrail events*, and *Log groups*, a
section with each group of the region from `DescribeLogGroups` (2,000 at
most). A group's report id is `group:` and its name quoted. The form is an AWS
account and a region; an empty region is the account's, which the issued keys
now carry (`IssuedSecret.region`). Category *Logs and events*.

`AwsApi` asks AWS for a source: the account's keys (`CloudCredentials`,
asked again two minutes before a role's run out), a boto3 client per service
made in a thread and kept until the keys change, every call in a thread. A
refusal is reduced by its code — a key AWS does not accept, expired, denied,
missing, throttled, a bad request — to a kind and a sentence the source gives
in its words (`Words`); AWS's message, which can quote an ARN, never crosses.
boto3 is imported there, by the S3 adapter and by the provider
(`.importlinter`, `s3-sdk-is-contained`).

Spec: [AWS beside Google Cloud](../../decisions/2026-11-30-aws-sources-design.md)

## D506. A group's events are filtered in FilterLogEvents' own terms

Each column offers a closed set of operators. A time range on `timestamp`
becomes `startTime` and `endTime` in milliseconds; `log_stream` by equality or
a list becomes `logStreamNames` (100 at most); words in `message` become quoted
terms of a filter pattern, all of which must be found, and a value holding a
quote or a backslash is refused. Events come oldest first, as the API gives
them; sorting newest first is refused with a sentence. Without a time filter
the last hour is read, from a whole minute, so the pages of one look share
their tokens. Pages are walked by tokens as Cloud Logging's (D498), the walker
now in `page_tokens.py`; 10,000 events deep, 30 calls a page at most, since a
pattern matching little answers many empty pages.

Known deviation:

- **Newest first is not offered.** FilterLogEvents reads forward only; Logs
  Insights sorts but bills by the gigabyte scanned.

Spec: [AWS beside Google Cloud](../../decisions/2026-11-30-aws-sources-design.md)

## D507. The trail is a table of who did what

*CloudTrail events* reads `LookupEvents`: the region's management events of
the last ninety days, newest first, fifty a call, pages by tokens. Its
columns are the time, the event, its service, the user, the first resource's
type and name, the caller's address and the error code from the event's own
JSON, read-only, the access key, the JSON and the event id. A time range and
one more column by equality — LookupEvents takes one attribute — and a
second is refused rather than dropped.

Spec: [AWS beside Google Cloud](../../decisions/2026-11-30-aws-sources-design.md)

## D508. CloudWatch Metrics reports Amazon's measures to dashboards

A type `cloudwatch-metrics`, the same form, reporting once its owner switches
reporting on (D128): EC2 CPU and network, RDS and Aurora CPU, connections,
free memory and storage, Lambda invocations, errors and duration, EKS node CPU,
memory and running pods from Container Insights, S3 bytes and objects, and
DynamoDB's consumed capacity. Each reading is a metric told apart by one
dimension. `ListMetrics`, which costs nothing, finds the series with exactly
that dimension, beside any the reading fixes (a bucket's storage type), 50 at
most; one `GetMetricData` per period and look-back reads the newest point of
every series found, its window ending a period past now so the period still
filling is read. A sum over a period is read per second. A reading AWS
refuses leaves the others; every one refused is the poll's failure. Six
layouts; the catalog is *Readings now*.

Known deviation:

- **A poll costs money.** GetMetricData is billed per metric read; the card
  says so. Google's built-in metrics cost nothing (D500).

Spec: [AWS beside Google Cloud](../../decisions/2026-11-30-aws-sources-design.md)
