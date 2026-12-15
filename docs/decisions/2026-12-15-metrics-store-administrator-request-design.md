# Setting the metrics store up is the administrator's, and anybody may ask

Date: 2026-12-15. Settles D554, amending D126.

## The goal, as stated by the user

Dashboards need a TimescaleDB store before anything can be drawn. Whoever
opens Dashboards first sets that store up — starting a TimescaleDB on the
server, or connecting an existing one — and until recently any superuser
could. Starting a service on the machine and handing the installation's
metrics database to the application is an installation decision, not an
account-management one, so the user asked for two things:

1. Setting the store up — and, by extension, everything else about it — is
   the one administrator's alone (D549), not every superuser's.
2. A superuser or an ordinary user who opens Dashboards and finds no store
   may press one button to ask the administrator to set it up. The
   administrator sees the ask and decides.

The user pointed at the share-link access request (D61) as the shape: one
press, a durable ask, the person who can answer is told.

## Why only the administrator

D549 already drew this line for the installation's own settings: a
superuser manages accounts, the administrator above them manages the
installation. The metrics store belongs to the installation in exactly that
sense (D126): it is one setting for everybody, it is not a connection
anybody owns, and starting it runs a container on the host. A superuser who
could start or connect it could also point every person's samples at a
database of their choosing; a superuser who could remove it could delete
everybody's samples. What was split between "any superuser" here and "the
administrator only" in the server settings was an accident of which feature
was built first, not a distinction anybody argued for.

So the four store operations — start, connect, read usage, remove — now
answer `auth.not_administrator` to a superuser who is not the administrator,
and the status the screen reads says `may_set_up` only for the
administrator. The read of `may_set_up` keeps its name: it always meant
"somebody who sets the store up", and who that is changed.

Rejected: leaving removal and the usage window with the superusers. Half an
installation operation is not a smaller operation.

## The ask

An ask is a row of the metrics module — requester, state, when it was made
and answered — durable for the same reason an access request is (D61): the
administrator may not be signed in when it is made, and an ask that
evaporates with the asker's tab is no ask at all. There is one open ask per
person, held by a partial unique index, and asking again while one is open
hands back the same row and tells nobody twice: a second press is not a way
to prod anybody.

Who may ask is everybody but the administrator, and only while there is
something to ask for: no store configured, or a start that failed and can be
retried. While a start is under way the administrator has already answered
by acting, and a store that exists but does not answer needs hands, not a
first setup — so neither state offers the button. The status route states
this (`may_request`, `requested`) rather than the screen deriving it: the
screen asks for meaning, not for a look.

The states are `pending`, `fulfilled`, `declined` and `cancelled`. The
asker may withdraw their own while it waits; a withdrawn, declined or
fulfilled ask does not block asking again, because the store can be taken
away and circumstances change.

## How the administrator answers

There is no approve button, and that is deliberate. In D61 approving *is*
the act — it writes the grant. Here the act is setting the store up, which
has its own screen, its own two ways and its own form; an "approve" beside
it would approve nothing and would split one decision into two presses in
two places. So the answers are the two that exist:

- **Set the store up.** Writing the store setting closes every open ask as
  fulfilled in the same transaction, on both ways up — connecting in a
  request and starting through the creation job both write the setting
  through one function, so there is one place the closing can live. The
  askers need no separate announcement: the store being there is visible to
  them the next time the dashboards are read, and the status they are
  sitting on is re-read while there is no store.
- **Decline.** From the setup screen, beside the pending asks listed there.
  Declining is told to the asker, without a reason, for D61's reason: the
  reason is a conversation between people, not a field in a form.

The administrator is told where they are working, through a topic of this
module (D18) addressed to their account, and the ask is one entry in the
activity sheet's *Needs you* (D113), which leads back to the setup screen —
the place the answer lives — rather than holding a second copy of it. The
sheet reads the asks as everybody reads access requests: the list is empty
for anybody but the administrator, because nobody is waiting on a person
who cannot set the store up.

Rejected: an ephemeral notification with no row. It would be lost whenever
the administrator was offline, which is most of the time an ask like this is
made, and the asker would have no way of knowing that it was (D61 again).

## What the screen says

Before there is a store, the administrator still gets the two ways up. Anybody else gets the sentence that an administrator sets it up, and the button beside it: while no ask of theirs is open, «Обратиться к администратору» (“Ask the administrator”); while one is open, that the administrator has the request, and the taking-back of it. A start that failed says the same to somebody who cannot retry it. The administrator, in both states, also sees who is waiting, with the decline beside each name.
