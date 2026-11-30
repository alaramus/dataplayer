# DynamoDB items as documents

Date: 2026-11-30. Decision D519.

## Why

MongoDB's collections open as documents beside the grid (D295, D459). A
DynamoDB item is as much a document: maps and lists nest, and items of one
table hold different attributes. The grid draws that poorly — a nested value
is a line of JSON, a rare attribute a column of empty cells — and cannot write
back a list or map holding a set or bytes, since its plain JSON lost them
(D514).

## What was weighed

- **Plain JSON, as the grid's cells.** Readable, but a String Set and a List
  are both an array, `"5"` and `5` are not told apart by most readers, and
  bytes are a string: an edit would change types nobody touched.
- **DynamoDB's own JSON** — every value an object of one type name, as
  `aws dynamodb get-item` and AWS's console write it. Verbose, but nothing is
  lost, so any item can be edited whole. Chosen.

The documents contract gains three optional fields, each with a default that
leaves MongoDB as it was: the page's `notation`, so the client draws
`{"S": "a"}` as a String and `{"M": {…}}` as a map to open; an item's
`title`, its key, since an item has no `_id`; and the page's `notice`, the
read's cost, which the grid says under its rows (D513).

## Decision

**D519.** A table opens as documents: the grid's read (Query or Scan, its
filters, order and pages), each item as DynamoDB JSON, its tree drawn with the
type of each value. An edit is the whole text; only the attributes that
differ are written, under the condition that the item is still the one read
(D514). The key is never changed. A new item, a clone with its key changed
included, never replaces one. The page says what the read cost.
