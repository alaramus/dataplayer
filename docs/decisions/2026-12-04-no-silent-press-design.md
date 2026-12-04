# No press looks stuck

Date: 2026-12-04. Decision D537.

## Why

The application was written against local databases, where an answer is back
before the eye leaves the button. Against a remote source — BigQuery, Spanner,
a cluster on another continent — one to four seconds pass between a press and
anything on screen changing, and in that time nothing says the press was
taken. People press again, or decide it did not work. "Open as query" on a
table was the example: it waited for the generated text and only then opened
the console.

About a hundred and fourteen places already passed `loading` to a button; the
rest did not, and each new screen had to remember to.

## What was weighed

- **A progress bar across the top of the application.** One sign for every
  wait, cheap to add. It says nothing about which press is being answered, it
  moves for background reads nobody asked for, and a person looking at the
  button they pressed does not see it. Rejected before this work started.
- **`:loading` written into every screen.** What the hundred and fourteen
  places do. It holds where it is written and nowhere else, and a button that
  refuses a second press only while its spinner shows still takes the second
  press in the first 300 ms. Kept for work the button did not start; not the
  rule.
- **The kit watches the promise.** `AppButton` and `AppIconButton` declare
  `onClick` as a prop, so the handler's return value reaches them. Every
  handler already written as `async function save() { await … }` became a
  button that waits for itself, with no change to the screen. Chosen.

## The rules

1. **A button that stays on screen shows its work until it is done, and takes
   no second press meanwhile.** Its handler returns the promise; or, for work
   it did not start, the caller passes `loading`.
2. **Work started from somewhere that disappears shows its result at once, in
   a loading state.** A menu line, a command that closes its window. Where the
   result cannot open early, another sign stands where the person is looking:
   the button that opened the menu, or the place the result will land.
3. **About 300 ms before any sign appears** (`BUSY_DELAY_MS`), once, in the
   kit. A press is refused from the first millisecond; only the drawing waits.
4. **No progress bar across the application.**

## How the kit holds them

- `usePress` (`pressing.ts`): busy from the press until every promise the
  handler returned has settled, or while `loading` is true. A busy button
  calls `preventDefault` on a second press, so a submit button does not send
  its form twice.
- `useDelayedFlag`: what every sign is drawn from — the button's spinner, a
  select's, `AppSpinner`, the pipeline's waiting line.
- `useHeldChoice`: `AppSelect`, `AppToggle` and `AppCheckbox` declare their
  `onUpdate:modelValue`. A handler returning a promise makes the control show
  the new value at once and hold it until the model changes, or three seconds
  after the server answered without changing it; a rejection puts the old one
  back. A plain v-model returns no promise and is left alone.
- `useTrackedWork`: counts work a menu line started, so the menu's own button
  spins for it.
- `forward`: calls a listener a component declared as a prop instead of
  emitting, and returns its answer. The pattern for any component between a
  pressed button and the work.
- `holdPressWhileAsking`: the confirmation window counts itself open; no
  press spinner turns while a question is open. Global rather than tied to
  the press that asked, because a question usually follows the first round
  trip, where nothing ties it to the press any more.
- `openConsoleFilledBy` (`features/queries/filling.ts`) opens a console now
  and hands it the text still on its way; the console shows `AppSpinner` in
  place of the editor and the failure in its own error banner.
- The `following` tab (`panels.ts`, `FollowingPanel.vue`) stands in for the
  rows a reference leads to while the source is asked: the grid's own shell
  with its commands greyed, which the row of commands allows because it never
  hides one (D69). It is dropped from a stored layout.
- `openTabAt` (`shared/openTab.ts`) opens a browser tab at the press and
  points it at the address when it comes, which also keeps the browser from
  taking it for a pop-up.

## What changed

The kit:

- `AppButton`, `AppIconButton`: `onClick` declared and tracked; the spinner
  past the threshold; `aria-busy` from the press on.
- `AppSelect`, `AppToggle`, `AppCheckbox`: `onUpdate:modelValue` declared and
  held. Every select or toggle bound to a stored setting now changes at once:
  AI model and policy, auto-provider, MCP servers and their tools, a share's
  level, a dashboard's grant, an agent's reporting and interval, the connection
  check interval, the language.
- `AppSpinner`: keeps its room and draws past the threshold; `delayed=false`
  where its holder already waited.
- `AppLayout`: the user menu's button spins while a line it started runs.
- The confirmation window holds every press's spinner while it is open.

Screens:

- **Rows panel, "Open as query"**: the console opens at the press and fills
  when the text comes; a failure is said in the console.
- **Query history, "Open as query" on a run**: the same.
- **Following a key out of a cell or a row view**: a tab opens at the press,
  drawn as the table it will become — the same row of commands, every one
  greyed, and the placeholder rows a table shows while it reads; the rows
  tab opens in its place when the source has said where the key leads, so the
  wait reads as one. A key that leads nowhere closes it with the source's
  words. The tab is never kept in a stored layout. Two earlier forms were
  turned down: a spinner over the pressed cell (the menu had closed over it,
  and a corner of the old table is not where the eye goes next), and a
  spinner in the new tab (it gave way to placeholder rows, two waits that
  looked different). A related view from a summary already knows its target
  and opens it directly.
- **Query console**: Run and Run script spin for Ctrl+Enter and
  Ctrl+Shift+Enter too, through the prepare, estimate and start round trips.
- **Grid, Retry after a failed read**: spins while the page is read again
  (it showed nothing: `isPending` stays false after an error). The same for a
  captured result's table.
- **Catalog menu**: its button spins for a download with nothing to ask, for
  a diagram of a tree (which reads its level first), and for a paste between
  connections that has no window of its own. A page of the source's own opens
  its tab at the press (it already did; now through `openTabAt`).
- **Paste between connections**: the name window's Save and the conflict
  choices return their promise.
- **Action form**: Keep both and Replace return their promise.
- **Mail reader**: Mark unread, Delete, Download and Keep wait on their own
  button; Move spins its button after the menu closes.
- **AI**: the chat row's Pin, Archive and Move wait on their own button;
  Send spins for Enter as well as for the button; an example question spins
  its line; the MCP servers button spins while a switch is kept; Save in the
  rename and folder windows spins for Enter; a sent file opens its tab at the
  press.
- **Pipeline**: a drop between two rows says "Asking what can go from … to …"
  in the line under the canvas until the server answers; More spins while the
  pipeline is deleted.
- **Column default**: only the command pressed spins, Drop or Set.
- **Tab groups**: the list's button spins while a group opens or is deleted;
  the name window's Save spins instead of only going grey.
- **Cloud account and SSH key fields**: the field spins while an entry
  removed from its list is being deleted.
- **Make a database here, Start a service**: the window stays until the
  server has made or accepted it, its button spinning, for Enter as well; a
  refusal keeps the form.
- **Server switcher**: Check, Connect, Save and Remove return their promise.

## What was left, and why

- **Buttons that already passed `loading` or `saving`** — structure dialogs,
  the table designer, row insert, cell editor, imports, downloads, the action
  form's submit, key and account windows, backups, shares, users, AI
  settings, the search index window, dashboards' stores and agents. They were
  right; the kit now also refuses their second press before the spinner.
- **Catalog actions that run from the menu without a form.** They go through
  the operations of the tab, which appear in the status bar beside the bell
  at once (D113): that is their sign. Jobs (D81) are always started from a
  window that stays until the server accepts them.
- **Walking into a folder, turning a page of documents or mail.** The path or
  the page changes at once and the list draws `AppSpinner` while it reads.
- **Opening a node, a connection's catalog, a terminal.** The tab opens at
  once and loads in itself.
- **Navigation between pages** (Preferences, Admin, sign-in links): the code
  is local and the one sign would be the application-wide bar ruled out above.
- **The status bar's operations and a Markdown link waiting for its target**
  show at once, without the threshold; both were there before and are small.
- **Looking a connection up before revealing or opening it.** Answered from
  the list already read; the server is asked only for one past its first page.
- **Marking the welcome or a tour as done**: written in the background after
  the window has closed; nothing waits for it.
- **Toggling local state** — wrap, manual transaction, auto-refresh's
  interval, a pair — has no server in it.
