# Cloud Monitoring

Google's own measures of a Google Cloud project, drawn on your
[dashboards](dashboards.md) beside what DataPlayer's agents and connections
report: CPU and memory of GKE nodes and namespaces, Cloud SQL instances,
BigQuery and Cloud Storage buckets. Reading Google's built-in metrics costs
nothing. How connections work in general is on the [Connections](connections.md)
page.

## What you can see

- CPU and memory of each GKE node, as a share of what it offers its pods
- CPU cores and memory used by each GKE namespace
- CPU, memory, disk and connections of each Cloud SQL instance
- BigQuery queries in flight, slots allocated, bytes of each dataset
- Bytes, objects, requests and bytes sent of each Cloud Storage bucket
- The readings of the moment, as a table

## Connecting

The **Connection** page of the window asks for:

- **Google Cloud account**: one of your [cloud accounts](cloud-accounts.md).
  It needs Monitoring Viewer on the project;
- **Project**: whose metrics are read; empty is the project of the account's
  key file.

## On a dashboard

Switch reporting on for the connection in the **Connections** view of the
**Sources** window of the Dashboards space, and choose how often. Each poll
reads the newest value Google has of every measure. Selecting the connection
in **Add widgets** offers four ready-made layouts: **GKE nodes and
namespaces**, **Cloud SQL instances**, **BigQuery from Cloud Monitoring** and
**Cloud Storage buckets**.

- Percentages are of what a node offers its pods, or of an instance's CPU,
  memory and disk.
- Google measures a bucket's bytes and objects once a day, so a new bucket
  shows them a day later.
- A product the project does not use reads nothing, and its layout stays
  empty.

## The catalog

**Readings now** is one table of what a poll reads at this moment: the
measure, what it is of, its value and its unit.
