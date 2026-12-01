# Amazon DynamoDB

The tables of an AWS region, or of DynamoDB Local on your own machine. Items
are read as rows, their columns found from the items themselves, and changed
by their key. How connections work in general is on the
[Connections](connections.md) page.

## What you can see

- The tables of the region, each with how many items it holds and its size
- Items as rows, read by Query when a filter names the key, else by Scan
- What each page cost, in read capacity units
- A table's key, its global and local indexes, TTL and capacity mode
- A table's definition, as DescribeTable answers it
- Every item whole, in DynamoDB JSON, with each value's type
- Reports of tables, capacity, indexes and the account's limits
- PartiQL statements and their results, in the console
- The AWS CLI in a terminal, signed in for the connection
- Every item of a read, downloaded as a file
- Tables written as code: SQLAlchemy, Django or DBML
- Items, size and capacity used of each table, on a dashboard

## What you can change

- Items: edit attributes, paste blocks, add and delete items
- Tables: make one with its key and capacity mode, drop one
- A table's capacity mode, units and deletion protection
- Tables copied with their items into another DynamoDB connection
- A table made from a CSV file, keyed by its first column
- Global indexes: make and drop them
- TTL: turn it on for an attribute, or off
- Anything PartiQL can change, in the console

## Connecting

The **Connection** page of the window asks for one of two ways in:

- **AWS account**: one of your [cloud accounts](cloud-accounts.md) and a
  **Region**, empty for the account's. Reading needs
  AmazonDynamoDBReadOnlyAccess, changing AmazonDynamoDBFullAccess, and the
  dashboard's capacity CloudWatchReadOnlyAccess;
- **DynamoDB Local**: its **Endpoint**, such as `http://localhost:8000`, a
  **Region** and an **Access key**. No account is needed. Without `-sharedDb`
  DynamoDB Local keeps the tables of each key and region apart, so use the key
  the tables were made with.

The [Services](services.md) page starts a DynamoDB Local of your own with a lab
of two tables, `lab_orders` and `lab_events`. Its tables live in memory: they
are gone when it stops.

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
- Pages go up to 10,000 items deep. A download reads to the end and bills
  like the page.

## Changing items

- A cell is one attribute of one item. What you type is stored as the column's
  type: a number as a number, a set, list or map as JSON in the form the cell
  shows. A Mixed column takes what you type as a String.
- Emptying a cell removes the attribute. The key cannot be changed: an item is
  named by it.
- An item changed by somebody else since the page was read is not overwritten:
  you are told, and the page is read again.
- A new item needs its whole key and never replaces an item with the same key.
  A pasted block of new items goes in whole or not at all.
- A list or map holding a set or bytes inside cannot be edited in its cell:
  edit the item as a document, or change it with PartiQL.

## Items as documents

- **View as documents** shows the items the table shows, with its filters,
  order and pages, each in DynamoDB JSON: every value an object of its type,
  such as `{"S": "text"}`, `{"N": "1.50"}`, `{"SS": ["a"]}` or `{"M": {…}}`.
  The tree names each value's type; a list and a map open level by level.
- The button in the head turns the page into **cards** and back. A card puts
  the title, the description, a state and a picture first, folds objects,
  long text and vectors into sections, hides a field named like a password
  until you show it, and loads a picture only when you ask, since loading it
  tells the picture's site. The choice is kept for each table; a card
  keeps the item's Copy, Edit, Clone and Delete.
- **Edit as JSON** opens an item as text. Saving writes only the attributes
  that changed, and only if nobody changed the item meanwhile. A number is
  written as a string of digits, a set holds each element once.
- **Clone** opens a new item filled with this one, its key included: change
  the key, since a new item never replaces one. **Delete** asks first.

## Tables and indexes

- **New table** at the top asks for a name, the partition key, an optional
  sort key, their types and the capacity mode. The preview shows the request
  that will be sent.
- **New global index** and **Drop global index** are on a table's menu. AWS
  builds an index after the answer; the **Indexes** report shows when it is
  active.
- **Time to live** turns TTL on for a Number attribute of seconds since 1970,
  or off.
- **Drop** asks you to type the table's name, and is refused while deletion
  protection is on.

## Capacity and protection

- **New table** also takes a local index, sorted by an attribute of its own
  under the table's partition key, with its projection; a table class; and
  deletion protection. A local index can only be made with the table, and
  needs the table to have a sort key.
- **Capacity** on a table's menu switches between on-demand and provisioned,
  sets the read and write units, and turns deletion protection on or off. What
  you leave at *As it is* or 0 stays as it is. The preview shows the table as it
  is now and the `UpdateTable` request; a table turned provisioned gives its
  global indexes the same units.
- AWS lets a table change its capacity mode only now and then; its refusal is
  shown as it comes.

## PartiQL

- The console runs SELECT, INSERT, UPDATE and DELETE, one after another. A
  statement that changes something runs on its own: DynamoDB keeps it at once
  and has no transaction to undo it.
- Values are written into the statement; `?` parameters are not taken.
- A statement DynamoDB refuses is told in DynamoDB's own words.
- **Open as a query** above a table writes `SELECT * FROM` it, with a
  comment saying that without a WHERE on the partition key it is a Scan of
  the whole table.

## Terminal

The terminal of a DynamoDB connection is bash with the AWS CLI, run in a
container of Amazon's own image, so `aws dynamodb …` works as it would on your
machine. The server must be able to start containers.

- With DynamoDB Local it reaches the connection's endpoint, as
  `--endpoint-url` would, with the connection's access key.
- With an AWS account it is signed in to the account and region for an hour,
  with keys made for that hour. After that, close it and open a new one.
- The keys are not shown by `env`, and neither the shell's history nor the
  CLI's is kept.
- The endpoint is reached from the container: an address on `localhost` is the
  container itself.

## Copying tables

Tick tables, **Copy**, and **Paste** into another DynamoDB connection: an AWS
account's region or a DynamoDB Local. The window shows the `CreateTable`
request each copy is made by.

- A copy has the table's key, its global and local indexes with their
  projections, its capacity mode with its read and write units, and its table
  class. Time to live, the stream and deletion protection are not copied: the
  window lists what each table leaves behind.
- A copy is made under a free name, `orders_copy` when `orders` is taken; type
  another in the window.
- The items are read by Scan and written 25 at a time. Both are billed, and a
  table with provisioned capacity may slow the writes down.
- If anything fails or the copy is cancelled, the tables it made are deleted
  again.

## Loading a file, and model as code

- **Load from CSV** at the top of the catalog makes a new on-demand table of a
  CSV or TSV file of up to 5,000 rows. The first column you keep is the
  partition key, a String; every value is a String, and an empty cell is no
  attribute. Each line needs its own key: a file with a key missing or met
  twice is refused before a table is made.
- **Model as code** on ticked tables downloads them as SQLAlchemy, Django or
  DBML: the key, the keys of the indexes and the attributes found in the
  first hundred items.

## What DynamoDB does not have here yet

- Backups and exports to S3, and PartiQL transactions.
- Changing streams or the table class of a table: do that in AWS.
- Nothing here has been tried against a real AWS account yet.
