# Naming a pasted connection string's source type

## The question

A connection string can already be pasted into a connection form and taken
apart there — but only once the person has picked the source type by hand in
the catalog. Pasting the same string into the catalog itself should skip the
pick: the catalog names the type the string belongs to and opens the form
under it, with the parsed fields already in it.

Three ways to name the type were on the table:

- **The screen reads the scheme.** `postgresql://` means PostgreSQL,
  `redis://` means Redis, and so on. Quick, and wrong in the way D17 already
  settled: the screen becomes a second, weaker parser of every driver's
  grammar, and the two drift — a scheme list on the client knows nothing of
  `postgres://`, the keyword form, or a driver gaining a scheme tomorrow.
- **The screen tries every type.** It calls `POST /connectors/parse-url` once
  per type until one answers. No new route, but a string carrying a password
  is sent to every driver in turn, and a dozen refused requests stand behind
  one paste.
- **The server asks every driver.** One new route,
  `POST /connectors/detect-connection-string`, asks each type that implements
  `ParsesConnectionString` in turn. Chosen.

## The rule

Exactly one driver must answer.

- One: the route answers with that type and the options it parsed, and the
  catalog opens the connection form under the type's own card with those
  options as the draft — the same `pick` a tile emits, so a pasted string and
  a clicked tile arrive at the form by one road. A type shown as several
  cards (MySQL and MariaDB, say) opens by the card named after the type:
  guessing MariaDB from `mariadb://` would be the screen restating the
  driver's grammar again, and every card is the one type and the one form.
- None: refused with `connectors.connection_string_unknown`. The drivers'
  own sentences are not passed on — each refusal says "not mine" about
  another source, which teaches the person nothing about their string.
- More than one: refused with `connectors.connection_string_ambiguous`, and
  the catalog stays open with the text kept. Ambiguity is real grammar, not
  a technicality: `https://…` is ClickHouse's HTTP interface and an S3
  endpoint, and a bare `host:port` is a Kafka broker list and a ZooKeeper
  server of one. Picking the first by registry order would open a form the
  string may not belong to and say nothing; asking the person to pick a
  tile costs one click and cannot be wrong.

Asking is triggered by Enter or by the arrow button beside the box —
never by the paste itself, which only puts the text there to be read and
corrected, and never while a person types character by character: every
prefix of an address looks like some other address, which is the same
reason the form's URL box is never rewritten under the cursor (D17). The
button is always drawn, greyed while the box is empty: arriving only with
text made the box jump under the pointer. A refusal is not written into
the page either — it opens above the box in a popup holding the sentence
alone, so nothing grows or jumps when a string is refused.

One parser had to tighten for "exactly one" to mean something. ZooKeeper's
read every authority without `@` or `,` as a host, so the PostgreSQL keyword
form `host=db dbname=app` was also a ZooKeeper address — a host named that
whole sentence. A host containing whitespace or `=` is refused now; the
inverse of `compose_url` (`host:port/chroot`) never wrote one either. For
the same reason a bare word with no port, no scheme and no chroot is
refused: `AA` opened a ZooKeeper form for any fragment of text.

## What it costs

Every paste is parsed by every driver that parses. The parses are string
work over one pasted line and open nothing, so the round trip is the same
price D15 already pays per edit of a draft. The string may carry a password
and now passes through every driver's parser in the process rather than one
— it still discloses nothing new (the client sent it, and the answer is the
fields it held), and it is quoted in no refusal, decided by count alone.
