# A JSON file's records as cards

Date: 2026-12-04. Decision D535.

## Why

A page of documents from MongoDB or DynamoDB opens as cards built by rules on
the server (D525). A JSON file in a file source holds the same kind of thing —
an export of a collection, an API's answer saved to disk, a log of events one
object a line — and opened only as its text (D48) or as a table, which turns
every nested object into a column of JSON text. The rules of D525 know nothing
about where a document came from, so a file could have them too.

## What was weighed

- **The documents capability (D295).** A file source could answer
  `read_documents` and get the documents panel as it is. But that contract is
  for documents changed whole by a handle, under the grid's filters and order:
  a file would implement it with refusals for every change and ignore the
  filters, and the panel would offer Edit, Clone and Delete that do nothing
  honest. Rejected.
- **Cards built in the browser from the JSON viewer's tree.** No new request,
  but the reading of a notation would then live twice, and an agent or a share
  link could not have the cards. Rejected, for the reason D525 rejected it.
- **A representation of the file, `cards`.** The explorer already answers
  `ContentRequest` for every viewer of a file in every file source, with
  paging fields JSON lines use. A new kind there is one module in the explorer
  and one case in its reader, and every file source has it at once. Chosen.

## What a file's records are

The file's shape decides, and nothing else is guessed:

- an array of objects: each object;
- JSON lines: each line, which must be an object;
- an object holding exactly one array of objects among its values, as an API
  answer wraps its items: that array, and the key is said;
- one object with no array of objects: one card.

Anything else — a scalar, an array of scalars, an array mixing objects with
other values, an object with several arrays of objects, JSON that does not
parse or is not UTF-8, a file past the 4 MB a JSON document is parsed whole
under — is a refusal with its reason. A refusal is an answer of the
representation, not an error: the file is fine, only this reading of it is not.
An empty array is no records rather than a refusal.

## A notation of its own

D525 reads a tree in its source's notation. A file's JSON is nobody's notation:
`{"$date": "…"}` in a file somebody wrote is an object with a key that starts
with a dollar, and reading it as MongoDB's date would be a guess. The notation
`plain_json` reads objects as objects and lists as lists; ISO text with an
offset is still a moment, since that is the text itself and not a convention of
a notation.

## Paging

`plan()` is per page, as it is for documents. A whole JSON document is parsed
on every page under the ceiling it has in the JSON viewer, and sliced by
`offset` and `limit`; JSON lines are read a page at a time as the JSON lines
viewer reads them, under the same byte ceilings, so a bad line further on is
found on the page that holds it.

## The screen

The editor of a JSON file offers *View as cards* beside *View as table*, and it
opens a tab of its own, the way the table does. The tab draws each record with
the entry, the card and the pager the documents panel draws, extracted rather
than copied. It has no commands of its own: the file is changed in its editor.
A card without a title of its own is called by its place, *Record 3* or
*Line 12*. The entry's number beside the title, which the documents panel
draws, is left out here: beside *Record 3* it said 3 a second time, and beside
*Line 12* it said a different number for the same card.
