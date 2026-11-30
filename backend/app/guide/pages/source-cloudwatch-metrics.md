# CloudWatch Metrics

Amazon's own measures of an AWS region, drawn on your
[dashboards](dashboards.md) beside what DataPlayer's agents and connections
report: EC2 instances, RDS and Aurora databases, Lambda functions, EKS
clusters, S3 buckets and DynamoDB tables. How connections work in general is
on the [Connections](connections.md) page.

## What you can see

- CPU and network of each EC2 instance
- CPU, connections, free memory and free storage of each RDS or Aurora instance
- Invocations, errors and duration of each Lambda function
- CPU and memory of each EKS cluster's nodes and its pods, via Container Insights
- Bytes and objects of each S3 bucket
- Read and write capacity each DynamoDB table consumes
- The readings of the moment, as a table

## Connecting

The **Connection** page of the window asks for:

- **AWS account**: one of your [cloud accounts](cloud-accounts.md). It needs
  CloudWatchReadOnlyAccess;
- **Region**: whose metrics are read; empty is the account's region.

## On a dashboard

Switch reporting on for the connection in the **Connections** view of the
**Sources** window of the Dashboards space, and choose how often. Selecting the
connection in **Add widgets** offers six ready-made layouts: **EC2 instances**,
**RDS databases**, **Lambda functions**, **EKS clusters**, **S3 buckets** and
**DynamoDB tables**.

- Finding the metrics costs nothing; reading them is billed by AWS per metric,
  so polling a large region often costs a little.
- S3 measures a bucket's bytes and objects once a day.
