# CloudWatch Logs

The log groups of an AWS region read as rows, and CloudTrail's event history
of who did what. Logs of Lambda, EKS, RDS and every other service that writes
to CloudWatch are here without anything to set up. Nothing is written. How
connections work in general is on the [Connections](connections.md) page.

## What you can see

- Each log group of the region, its events oldest first
- Events filtered by time, log stream and words in the message
- CloudTrail's management events of the last 90 days, newest first
- Who did what: user, service, event, resource, address and error

## Connecting

The **Connection** page of the window asks for:

- **AWS account**: one of your [cloud accounts](cloud-accounts.md). It needs
  CloudWatchLogsReadOnlyAccess, and AWSCloudTrail_ReadOnlyAccess for the trail;
- **Region**: whose logs are read; empty is the account's region.

## Reading events

- A log group's events come oldest first, as CloudWatch gives them. With no
  time filter the last hour is read; filter **timestamp** to read another.
- **log_stream** filters by one or several streams; **message** by words it
  contains, each word or phrase without quotes.
- **CloudTrail events** filter by time and by one more column at a time: the
  event, its service, the user, the resource, read-only or not, the access key.
- Pages go up to 10,000 events deep. Logs Insights, which bills by the
  gigabyte, is not used.
