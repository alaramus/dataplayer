# Dragging a delimited file's rows and columns

A CSV in personal storage can already be edited cell by cell, and its
structure changed from the structure screen: a column can be added, renamed
or dropped. What neither offered was the gesture a person reaches for first
when the order itself is what is wrong — taking a column heading and putting
it elsewhere, or taking a row and dropping it ten lines further down. The
grid already knew how to reorder columns, but only as a view: the column
manager's order is local state, and a file whose columns had been "moved"
that way came back unchanged. This decision makes the drag mean the file.

## The gesture, and what it asks of the grid

Two drags, both starting where a press already means something else. A
heading already selects its column on click, and a row's number already
selects its row, so each drag begins tracking on the same press and only
becomes a drag past a few pixels of travel; a press that does not travel
keeps its click, and a press that was a drag does not also land as one.
Buttons inside a heading — sort, pin, hide — and the resize handle keep
their own presses and never start one. While a drag travels, an indicator
draws the edge it would land on; wherever the pointer is released outside
a drawn heading or row, the drag is simply let go.

The grid does not decide what a drop may do. It hands the controller two
plain facts — a column and the position among the source's columns it was
dropped at, or a block of page rows and the position in the relation, page
offset counted in, where the block was dropped — and whether either is
offered at all. Working out that a drop changes nothing is the grid's,
because it knows both orders: a column dropped where it stands, and a row
block dropped back onto itself, are not sent to be rewritten, the block
case simulated rather than guessed from its edges because a block that is
not contiguous can land differently from either end.

## Why the file, and why only a delimited one

A delimited file is held whole and rewritten to change at all, so moving
things in it costs exactly what editing a cell costs: one staged rewrite,
published against the version that was read. The row handles already name
a position and that version, so a block can be lifted and landed by
position with the same conflict a stale edit gets. A column move permutes
the header and every row's cells at one index in that same rewrite.

Parquet can be rewritten too, streaming, and was left out on purpose. Its
rewrite recomposes row groups batch by batch; moving rows inside it means
deciding what that does to the groups a batch boundary cuts through, and
moving a column means the same question about page statistics. That is a
design of its own, and nothing in this gesture needs it: the file a person
reorders by hand is the one whose bytes are the rows they see.

Other sources are out for the opposite reason: most of them have no order
to move in. A relational table's column order is a fact about its storage
that its server does not let a client restate, and its rows have no place
in the file sense at all. Offering the drag there would mean quietly
keeping it view-only, which is the column manager's existing meaning.

## The alternatives, and why they lost

**View-only drag, like the column manager.** The cheapest version: let a
heading be dragged and call the result the layout. It was refused because
it teaches the wrong lesson in the one place it matters — somebody drags a
CSV's columns into the order they want to keep, and the file they download
or hand on still has the old one, with nothing on screen saying the drag
was only cosmetic.

**Buttons instead of a drag.** Move-left and move-right in a heading menu,
row up and row down beside the row commands, would have needed no pointer
arithmetic at all. They were refused because the request is positional:
"this column, there" and "this row, ten down" are one gesture, and nine
presses of a button to say it is the interface describing itself instead
of the data. The drop also writes at once, without a confirmation; asking
first would undo the same directness, and every other row edit in the grid
already writes on the gesture that asked for it.

**Moving relative to the row it was dropped on, under a filter.** With a
filter on, the screen still shows neighbours, and a drop could mean "after
that row in the file". It was refused because the skipped rows are
invisible: a row let go between two strangers lands somewhere its owner
cannot picture, and the file re-read would not match the gesture. With no
filter and no sort, the page is a slice of the file and every position on
it is the position it names. Sorting cannot arise on a file source today;
the rule is stated for both because the grid is shared.

**One column at a time, by position, rather than a whole new order.**
Sending the full column order would let one drop restate every column,
including ones the drag never touched and a local layout may have arranged
differently. Moving the one column by its place among the source's columns
says only what the gesture meant, and the source validates one index
against the columns it has now.

## What it settled

D555 in [sources/datasets.md](../architecture/sources/datasets.md): the
drag rewrites the delimited file at once, through the existing whole-file
publish; the page states whether rows and columns can move; a row drag is
withheld under a filter or sort; ticked rows travel together; and a drop
that changes nothing is never sent. The known cost is reach: the target
must be drawn, there is no scrolling mid-drag and no keyboard move.
