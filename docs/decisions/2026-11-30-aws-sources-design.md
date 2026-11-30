# AWS beside Google Cloud: CloudWatch, Bedrock and Amazon's databases as cards

Status: implemented on `main`, not yet tried against a real AWS account.

## Why

Most of what was built for Google Cloud has an AWS twin: Cloud Logging and
CloudWatch Logs with CloudTrail, Cloud Monitoring and CloudWatch Metrics,
Gemini on Vertex AI and Claude on Amazon Bedrock, Cloud SQL and AlloyDB and
Aurora. The AWS account (D451) already signs RDS, ElastiCache, MSK, S3 and
EKS. This spec adds the rest of what costs little, the way the Google side
was built, with everything a local stand can answer proven locally.

## Decisions

**D505. CloudWatch Logs is a read-only source of reports.** A type
`cloudwatch-logs`, category *Logs and events*, with an AWS account and a
region (empty: the account's). Its catalog is *CloudTrail events* and *Log
groups*, a section with each group of the region (`DescribeLogGroups`, 2,000
at most). AWS is asked through a module shared by every AWS source,
`aws_api.py`: the account's keys (`CloudCredentials`, which now carries the
account's region), a boto3 client per service and set of keys, every call in
a thread, a refusal reduced by its code to a sentence the source words.
boto3 stays in that module, the S3 adapter and the provider.

**D506. A group's events are FilterLogEvents' own filters, built here.** A
time range becomes `startTime` and `endTime`; streams by equality
`logStreamNames`; words in the message quoted terms of a filter pattern, a
value holding a quote or a backslash refused. Events come oldest first, as
the API gives them; newest first is refused. With no time filter the last
hour is read, its start on a whole minute so one look's pages share tokens.
Pages walk by tokens (the walker of D498, moved to `page_tokens.py` and shared
with Cloud Logging), 10,000 events deep, at most 30 calls a page. Logs
Insights is not used: it bills by the gigabyte scanned.

**D507. The trail is a table of who did what.** *CloudTrail events* reads
`LookupEvents`: the region's management events of the last ninety days,
newest first, fifty a call. Columns: time, event, service, user, resource
type and name, source address and error code (from the event's own JSON),
read-only, access key, the JSON itself and the event id. LookupEvents
matches one attribute at a time, so a second filter beside the time is
refused rather than one of them dropped.

**D508. CloudWatch Metrics reports Amazon's measures to dashboards.** A type
`cloudwatch-metrics` with the same form, reporting EC2 instances, RDS and
Aurora instances, Lambda functions, EKS clusters (Container Insights), S3
buckets and DynamoDB tables, each a series per its one dimension, six
layouts, and a report of the readings now. `ListMetrics`, free, finds the
series with exactly the reading's dimensions (beside fixed ones, a bucket's
storage type); one `GetMetricData` per span reads the newest point of each.
GetMetricData is billed per metric read, which the card says; 50 series per
reading at most. A sum over a period is read per second.

**D509. Claude on Amazon Bedrock as an AWS account.** Anthropic's key window
offers an API key or one of the person's AWS accounts with a region, as
Gemini's offers a Google Cloud account (D502); `ACCOUNT_KINDS` says which kind
each provider takes and the settings send it as `account_kind`. The provider
asks `BedrockAccess(region)`: the account's keys and the Claude ids Bedrock
offers it there (system inference profiles and foundation models). A catalog
model is called as the global profile, else the region's geography's, else
the model itself; none offered is said before the call. The chat model is
ChatAnthropic over Anthropic's Bedrock client, the same Messages API signed
with the keys. Bedrock's 403 reads as the account lacking `InvokeModel` or
access to the model.

**D510. Amazon's databases are cards of the types that speak to them.**
Aurora PostgreSQL and Aurora MySQL are cards of `postgres` and `mysql` with
RDS's authorities and both of their sign-ins; the RDS cards no longer say
"Aurora too". DocumentDB is a card of `mongodb` with RDS's authorities;
it refuses retryable writes, so they are off for a DocumentDB address, read
from the host rather than asked. MongoDB's DNS seed list leaves the form too:
the Atlas card, a pasted `mongodb+srv://` address or an Atlas cluster's name
sets it.
Keyspaces is a card of `cassandra` on port 9142 over TLS at `LOCAL_QUORUM`,
signed in with service-specific credentials; SigV4 is not spoken.

## What is proven where

CloudWatch Logs and Metrics answer through moto in the test process.
CloudTrail's LookupEvents and Bedrock's lists have no moto: their pages and
lists answer from fakes written from AWS's documented shapes. The cards are
checked against their forms and, for DocumentDB, the client's options. No
real AWS account has answered any of it yet.

## Not planned

- Logs Insights queries, metric filters, subscriptions, CloudTrail Lake.
- SigV4 sign-in for Keyspaces, IAM sign-in for DocumentDB.
- Titan, Llama or Mistral on Bedrock: only Claude, which the catalog has.
