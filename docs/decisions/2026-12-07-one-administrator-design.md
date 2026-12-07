# One administrator

Date: 2026-12-07. Decision: D549. Builds on D34 (an administrator has rights
over accounts, not over data), D546 (the first administrator claims the
installation with a code from the log) and D548 (settings in the interface).

## The problem

Every superuser could do everything another could. Whoever started the
server and claimed it with the code from the log was one superuser among
several, and the second one made could switch off or delete the first: the
person who owns the machine locked out of what runs on it. D548 made it
sharper, because the server's own settings became something any superuser
changes.

The interface already said "administrator" for the person who claims the
installation ("Become the administrator"), and also for every superuser in
the Users table. Two meanings for one word.

## D549. One administrator above the superusers

Three roles: one **administrator**, any number of **superusers**, and
**users**. The administrator is a superuser as well, so every existing check
"needs a superuser" stays as it is, and a new check "needs the administrator"
is added only where it matters:

- the server's settings (D548), whose section a superuser does not see;
- any command about the administrator's account by anybody else: delete,
  change, issue a password link;
- handing the role on.

The administrator cannot switch themselves off or drop superuser, and cannot
delete themselves (a superuser never could): that would leave the
installation without one. The role leaves only by being handed on.

### Rejected

- **A role above called "owner"**, with superusers renamed administrators.
  It matched the interface's present words for superusers, but most people
  read "administrator" as the one who runs the system, and the setup screen
  already promises exactly that.
- **"The first account is the administrator"** worked out from `created_at`.
  It could not be handed on, and the administrator would change whenever the
  first account was deleted.
- **Showing the settings disabled to a superuser.** Fields they can never use,
  and the read-only table names the container's addresses and paths, which a
  superuser has no reason to know.

### Handing on and recovery

The administrator hands the role to an active account with a password from
the Users table; the target becomes a superuser if it was not, the one before
stays a superuser. An account that cannot sign in would leave the
installation with an administrator nobody can be.

A lost administrator cannot be replaced from the interface, by design. The
recovery is `docker compose exec backend python -m app.users.administrator
EMAIL` on the server: whoever can run it can also read the setup code from
the log, so it asks for the same proof D546 does.

### Storage

`User.is_admin`, false by default, with a partial unique index on the rows
where it is true. Not on `UserBase`, so neither an invitation nor an update
names it. The migration made the oldest active superuser of an existing
installation the administrator.
