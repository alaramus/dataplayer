# Users and access

One DataPlayer serves as many people as you give accounts to. Each person has
their own connections, files, queries, pipelines, dashboards and chats, and
sees somebody else's only when it is shared with them.

## Three roles

- **User**: works with their own connections and with what is shared with
  them.
- **Superuser**: also manages accounts, under **Admin** in the user menu. A
  superuser manages people, not their data: they do not see other people's
  connections unless those are shared with them, like anybody else.
- **Administrator**: one per installation, and a superuser as well. Only the
  administrator changes the server's settings and the administrator's own
  account.

The administrator is whoever entered the setup code from the server's log on
the first visit.

## Accounts

**Admin** opens **Administration**. Its **Users** page lists every account
with its role, its state and its storage limit.

- **New user** makes an account without a password. **Link to set a
  password** gives a link to send the person; it works once and for a limited
  time, and nobody else learns the password they choose. The same link resets
  a forgotten password: the old one stops working at once.
- **Edit this account** changes the name, whether the person **Can sign in**,
  whether they are a **Superuser**, and their **Storage limit**: how much the
  person's own files may take, the server's limit when empty, none at 0.
- **Delete this account and all it owns** removes the person with their
  connections and their files.

## The administrator

**Make the administrator**, in a row of **Users**, hands the role to another
active account that has a password. The one who had it stays a superuser.
Nobody else can delete the administrator, change their account or reset their
password, and the administrator cannot switch themselves off.

**Server settings**, the second page of **Administration**, is seen by the
administrator alone: limits, time-outs and mail of the whole installation. A
few take effect after the backend restarts, and it says which. Settings
written in `.env` or the compose file are shown, but are changed there; keys
and passwords are never shown.

A lost administrator is replaced from the server itself, by whoever can run
commands there:

```bash
docker compose exec backend python -m app.users.administrator person@example.com
```

## Sharing

What a person makes is theirs until they share it:

- **A connection** is shared at one of three levels: **Read**, **Edit rows**
  or **Change structure**. The [connections](connections.md) page describes
  them.
- **A view of a table** is shared as a link with its filters and columns. A
  link gives no access by itself: somebody without access asks for it, and the
  owner answers from the connection's **Permissions** page.
- **A dashboard** is shared with **Can view** or **Can edit**; see
  [dashboards](dashboards.md).

Only the owner of a connection shares it further, changes its settings or
deletes it, and its passwords and keys are never shown to anybody it is shared
with.
