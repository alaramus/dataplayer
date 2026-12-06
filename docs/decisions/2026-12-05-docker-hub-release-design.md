# DataPlayer from Docker Hub

Decisions D544–D546.

## Why

Starting DataPlayer took a checkout, an interactive setup in a terminal that
wrote `.env`, and a build. Publishing an image does not help while the image
cannot start without that `.env`: every key was required, and so was the
first superuser's email and password. A person arriving from the website had
nowhere to type them but a terminal session that only made sense inside the
repository.

The setup's questions are of three kinds, and each belongs somewhere else:

- **What runs** — HTTPS through Caddy, the embedder, managed services. Decided
  before any container starts, so it stays with Compose: profiles and a few
  variables in `.env`.
- **Keys and the database password.** Nobody needs to see them. They can be
  made by the installation itself, once, and kept.
- **Who administers it** — an account. That is what a browser is for.

## Decision

- One image on Docker Hub and one compose file that starts without a `.env`
  (D544). The same build is also pushed to `ghcr.io/alaramus/dataplayer`,
  added before 1.0.0 so the repository's Packages lists it and a second
  address exists; the file still pulls from Docker Hub. The website asks one question at a time — where it runs, the
  address, HTTPS, search by meaning, the shared cache, managed services —
  with the usual answer already chosen, and gives one compose.yml with the
  answers written in. The places are one's own computer or a company
  network, and a server on the internet. They were three at first, but one's
  own computer and a company network differ only by the address, and both
  are trusted: databases in containers are usual there and not on the
  internet, since a trusted network is where handing over the Docker socket
  is acceptable. The address, prefilled with localhost, also says the port.
  A
  first version showed every setting at once and wrote a `.env` to put beside
  the release's file; it was replaced because a page of fields nobody knew the
  purpose of is what this was meant to remove, and two files are one more
  thing to get wrong. The file names `latest`: Compose pulls only when asked,
  so `docker compose pull` is the whole update and no restart updates by
  surprise.
- A `keys` service makes the keys into a volume on the first start and never
  replaces one (D545). Settings read them as a secrets directory, under the
  environment. Rejected: generating keys inside the backend at startup, since
  PostgreSQL needs its password before the backend exists and four processes
  start at once; publishing keys in the file, which would give every
  installation the same ones.
- The first administrator is claimed in the browser with a code the backend
  writes to its log (D546). Rejected: "the first visitor becomes
  administrator" alone, which hands a server reachable from the internet to
  whoever finds it first; a time window after the start, which only narrows
  that; localhost only, which does not fit a server somebody reaches over the
  network. `FIRST_SUPERUSER` stays for development and scripted installs.

## What the release leaves out

Nothing the terminal setup asked, except the administrator, now claimed in
the browser (D546). A CA of one's own for the log shipper was missing at
first, being a file; it is text, and not a secret, so it is pasted and
carried like the shipper's configuration. The shipper itself
was left out at first, because its configuration is files; Compose's
`configs:` carries a file's content inside the compose file, so it came back
with the store asked in the setup. The store's password is written into the
file when typed on the page, with a warning in both; whoever would rather not
type it there leaves it empty and writes it into the file. A second `.env`
or a ZIP for one secret was weighed and put off. The Redis cache was left out at first, as gaining nothing with
one backend process; it came back because many sources are far away and
slow to answer — a list of tables can take long to fetch — and Redis keeps
what they answered across a restart of the backend and for every process,
while its password lives with the other keys.

## How it was tried

The image built locally as `alaramus/dataplayer:local` and started from
`release/compose.yml` under another project name with no `.env`: the keys
were made, the database took its password from the file, the backend wrote
the code, a wrong code was refused, the right one typed in lower case with
spaces made a signed-in administrator, and after `down` and `up` the keys were
kept, the code was gone and the administrator signed in.
