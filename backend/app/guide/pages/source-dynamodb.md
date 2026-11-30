# Amazon DynamoDB

The tables of an AWS region, or of DynamoDB Local on your own machine. Items
are read as rows, their columns found from the items themselves. How
connections work in general is on the [Connections](connections.md) page.

## What you can see

- The tables of the region, each with how many items it holds and its size
- Items as rows, read by Query when a filter names the key, else by Scan
- What each page cost, in read capacity units
- A table's key, its global and local indexes, TTL and capacity mode
- A table's definition, as DescribeTable answers it
- Reports of tables, capacity, indexes and the account's limits

## Connecting

The **Connection** page of the window asks for one of two ways in:

- **AWS account**: one of your [cloud accounts](cloud-accounts.md) and a
  **Region**, empty for the account's. Reading needs
  AmazonDynamoDBReadOnlyAccess;
- **DynamoDB Local**: its **Endpoint**, such as `http://localhost:8000`, a
  **Region** and an **Access key**. No account is needed. Without `-sharedDb`
  DynamoDB Local keeps the tables of each key and region apart, so use the key
  the tables were made with.

## Items as rows

- The columns are the key first, then the keys of the indexes, then every
  attribute found in the first hundred items. An attribute found only on a
  page is shown there and cannot be filtered by.
- Each column says the type its items hold: String, Number, Binary, Boolean, a
  set, List or Map. Items that disagree make it Mixed.
- A number is shown with all its digits, bytes as base64, a set, list or map as
  JSON. A missing attribute and NULL both show an empty cell.
- Filter the partition key with **=** and the page is read by Query, which
  reads only the matching items; the sort key then takes **=**, **<**, **>**,
  **starts with** or a range between two bounds, and the page can be sorted by
  it. The same goes for a global index that holds every attribute.
- Without such a filter the page is a Scan, which reads the table from the
  start and bills for every item it reads, matching or not. The note under the
  grid says how many items it read and how much capacity it used.
- Pages go up to 10,000 items deep.

## What DynamoDB does not have here yet

- Changing items, making tables and indexes, PartiQL, search, export and
  metrics come in later versions.
