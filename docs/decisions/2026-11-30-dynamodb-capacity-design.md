# DynamoDB capacity and a new table's options

Date: 2026-11-30. Decision D524.

## Why

D515 left two gaps as known deviations: no local index, since one can only be
made with its table, and no change of capacity or deletion protection, which
had to be done in AWS's console. Both are what a person tuning a table
reaches for first: provisioned units for a steady load, on-demand for a
spiky one, and protection before a table matters.

## What was weighed

- **A local index in New table.** A list of indexes would be a repeated
  sub-form the generic form does not draw. One index covers the usual case;
  more are a known deviation.
- **Capacity's form.** A form opens empty here: actions have no hook to
  prefill it with the table's values. Fields that say *As it is*, or 0 for units,
  and a preview that states the table as it stands, let the person see what
  is and what will be without a second screen.
- **What is sent.** `UpdateTable` refuses units equal to the current ones
  ("The requested throughput value equals the current value", checked on
  DynamoDB Local 3.1.0), so only what differs goes, and nothing at all is
  refused before it is sent.
- **Global indexes.** A table turned provisioned must name units for each
  global index; DynamoDB Local fails without them. They get the table's own
  units, which the preview shows and the person can change afterwards in AWS.

## Decision

**D524.** *New table* takes one local index, a table class and deletion
protection. *Capacity* changes the mode, the provisioned units and deletion
protection by `UpdateTable`, only what differs, each global index given the
table's units when the table turns provisioned; the preview states the table
as it is and the request.

Checked on DynamoDB Local 3.1.0, which enforces deletion protection on
`DeleteTable` and does not report a table class. No real account was used.
