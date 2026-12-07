# Access to connections

Who may reach a connection and at which level, how a route states the level it
needs, and what an administrator may do with accounts but not with data.
Sharing a link is [sharing.md](sharing.md); the backend's modules are
[backend.md](backend.md).

Decisions here: D33, D34, D549.

## D33. Access to a connection is a grant of an ordered level, and a route states the level it needs

A grant is a row — connector, user, level — and nothing else. The question
"may this user do this here" is a primary key lookup, not a policy to evaluate.

The levels are a total order, and that order is the whole semantics:

| Level | What it admits |
| --- | --- |
| `read` | catalog, relation model, rows, node path, page or whole export, a check of the connection as stored |
| `write` | plus changing rows: cell update, insert, bulk delete |
| `structure` | plus changing shape: add, drop, rename a column, a column default, renaming a relation |
| `own` | plus the connection itself: its options, its credentials — a draft filled in from them included — its grants, deleting it |

`own` is on the scale because routes compare against it and off `Grant`
because ownership is a column on the connector, not a row somebody can be
handed. `app/core/access.py` holds the scale: `connectors` resolves a level and
an action in `adapters` declares the one it requires, and neither package may
import the other.

Enforcement is one funnel. `_resolve`, `_get_or_404` and `_adapter_for` take
`requires` as a keyword argument with no default, so a route added later cannot
reach a source without saying what it needs — the call does not type-check
otherwise. No standing at all answers 404, the same as a connector that does
not exist, so ids are not an oracle for what other people hold; a standing
below what the route needs answers 403.

**Stored secrets fill in a draft for the owner only.** `check-draft` and
`describe-draft` take a connection id so that a secret left empty in the form
is taken from the stored one: the owner changes the port without retyping the
password. Every other option of the draft is the caller's, the host included,
so the same substitution for a grantee would send the owner's password to a
server of the grantee's choosing — a PostgreSQL server may ask for it in clear
text, and a Redis server is sent it with `AUTH`. Both routes ask `own` for the
id. A grantee's form is read-only anyway: it describes what it shows without
the id and checks the connection through `POST /connectors/{id}/check`, which
builds from the stored options and is what `read` admits.

Rejected: substituting for anyone whose draft matches the stored options. The
check is a comparison of option sets that has to track every default and every
field deciding where a connection goes, and the first one it misses hands the
password over. Covered by `tests/connectors/test_grants.py`, against a server
that asks for the password in clear text.

**401 and 403 say different things.** Authentication answers 401 with
`WWW-Authenticate: Bearer` — an unusable token, an unknown subject, an account
switched off — and authorization answers 403. The client signs a user out on an
authentication failure, so while `get_current_user` answered 403 the first grant
too low for an action would have ended the session. Covered by
`tests/users/test_deps.py`.

An action declares its own level on the class beside `destructive`, defaulting
to `write`. Listing the actions of a node filters by what the caller may run
rather than offering what running would refuse — the same rule as D2d.
`ConnectorPublic` carries `access` for the same reason: a screen that hid a
button by knowing the rules would be a second place the rules live.

`Connector.tab_color` is optional presentation metadata, separate from adapter
options. Create and update accept a six-digit `#RRGGBB` color or null; an omitted
update preserves the color and an explicit null clears it. It is included in
the public connection for every grantee, and only the owner may change it,
under the same rule as the name. Existing connections default to no color.

A refusal is also stated in the answer where the answer already had a place
for it, rather than only as a status the client must interpret. A caller below
`write` gets a page whose columns are not editable and whose insert and delete
are unsupported, with a reason (`as_read_only`); a caller below `structure`
gets a relation that says its columns cannot be changed and why
(`without_column_changes`). Both reuse fields the source already fills in for
what *it* cannot do, so no screen learned a rule.

Consequences kept deliberately:

- A file connector's root stays the **owner's** personal directory, so sharing
  one shares that directory at the granted level. D8 is unchanged.
- A page download is written to the **caller's** own storage.
- An original-content or preview ticket re-checks the caller's current grant
  when it is redeemed; it carries no bearer token or server path.
- Cache keys already carry the caller's id, so sharing a connection does not
  share cache entries.

Known deviation:

- **Groups do not exist.** A grant is resolved by `crud.access_of`, so a
  second source of grants is an addition there rather than a change to any
  route.
- **Nothing is logged.** Who opened what is not recorded; that is a separate
  concern with its own retention question.

Spec: [Sharing a connection](../decisions/2026-08-29-connector-sharing-design.md)

## D34. An administrator has rights over accounts, not over data

`is_superuser` does not bypass the owner check: creating, deactivating and
deleting users stays an administrator's, and reading somebody's rows needs a
grant like anyone else's. Connector credentials are encrypted precisely so that
holding the database does not mean holding the sources, and an unconditional
bypass handed back through the API what the encryption was protecting.

So `crud.get_with_access` knows nothing about the flag, and the connector list is
what the caller owns plus what has been granted to them, for everyone alike.

Nor does an administrator know anybody's password. An account is created
without one: `hashed_password` holds a random lock, `!` and noise, that no
password verifies against, and signing in is refused until it is replaced
(`users/invitations.py`). The administrator is handed a link, signed with a key
of its own so it is never a session token, naming the account and the lock it
was issued against. It works for `INVITATION_EXPIRE_HOURS`, and once: setting
the password removes the lock, and issuing another link replaces it, which for
an account that had a password is a reset. Nothing is stored beside the
account. The link is copied by hand for now; mailing it is the next step, and
the old mail that carried a password to a new account is no longer sent.

Spec: [Sharing a connection](../decisions/2026-08-29-connector-sharing-design.md)

## D549. One administrator above the superusers

D34's "administrator" is any superuser in the code (`is_superuser`). Above
them stands one administrator (`User.is_admin`): whoever claimed the
installation with the code from the log (D546), or the first superuser of
`.env` where nobody claims it. A partial unique index keeps it to one row.

- **What only the administrator does.** The server's settings (D548): the
  section is not shown to a superuser at all, and its routes answer
  `auth.not_administrator`. Handing the role on:
  `POST /users/{id}/administrator`, to an active account with a password,
  which becomes a superuser if it was not; the one before stays a superuser.
- **What nobody else does to the administrator.** Delete the account, change
  it or issue it a new password link: `users.administrator_protected`. The
  administrator cannot switch themselves off or drop superuser either
  (`users.administrator_stays`) — the installation would be left with none.
- **Everything else is every superuser's**, as before: accounts, including
  making and removing other superusers.
- **Recovery is from the machine.** Nobody in the interface can replace a
  lost administrator, which is the point; whoever can reach the server runs
  `docker compose exec backend python -m app.users.administrator EMAIL`, the
  same proof the setup code asks for.
- **An installation that already ran** made its oldest active superuser the
  administrator in the migration.

The role moves by statements, not by setting the attribute on loaded users: a
`User` read before the role last moved still says what it said then, and an
assignment equal to that writes nothing (`administrator.hand_over`).

Spec: [One administrator](../decisions/2026-12-07-one-administrator-design.md)
