"""A Spanner test stand, built in the emulator as a person would (D527).

The emulator keeps everything in memory and has no seed file, so the stand
makes an instance and two databases of its own — one GoogleSQL, one
PostgreSQL — with tables of every type, an interleaved child, an index, a
foreign key, a view and a named schema, and fills them with rows. Each run
uses databases with names of their own and drops them when done.

No change stream: the emulator 1.5.59 aborts on a commit writing NULL into a
table a change stream watches (checked), and takes every database with it.
"""

import uuid
from collections.abc import Iterator
from dataclasses import dataclass

import httpx
import pytest

from tests.utils.services import SPANNER

INSTANCE = "dataplayer"

GOOGLE_DDL = [
    """CREATE TABLE Singers (
  SingerId INT64 NOT NULL,
  FirstName STRING(1024),
  LastName STRING(MAX) NOT NULL DEFAULT ("none"),
  Active BOOL,
  Rating FLOAT64,
  Score FLOAT32,
  Price NUMERIC,
  Info JSON,
  Photo BYTES(MAX),
  Born DATE,
  Updated TIMESTAMP OPTIONS (allow_commit_timestamp=true),
  Tags ARRAY<STRING(64)>,
  FullName STRING(MAX) AS (ARRAY_TO_STRING([FirstName, LastName], " ")) STORED,
) PRIMARY KEY (SingerId)""",
    """CREATE TABLE Albums (
  SingerId INT64 NOT NULL,
  AlbumId INT64 NOT NULL,
  Title STRING(MAX),
) PRIMARY KEY (SingerId, AlbumId), INTERLEAVE IN PARENT Singers ON DELETE CASCADE""",
    "CREATE INDEX AlbumsByTitle ON Albums(Title)",
    """CREATE TABLE Concerts (
  ConcertId STRING(36) NOT NULL DEFAULT (GENERATE_UUID()),
  SingerId INT64,
  Venue STRING(MAX),
  CONSTRAINT FK_ConcertSinger FOREIGN KEY (SingerId) REFERENCES Singers (SingerId),
) PRIMARY KEY (ConcertId)""",
    "CREATE VIEW SingerNames SQL SECURITY INVOKER AS "
    "SELECT Singers.SingerId AS SingerId, Singers.FirstName AS FirstName FROM Singers",
    "CREATE SCHEMA shop",
    "CREATE TABLE shop.Items (Id INT64 NOT NULL, Name STRING(MAX)) PRIMARY KEY (Id)",
]

GOOGLE_ROWS = [
    "INSERT INTO Singers (SingerId, FirstName, LastName, Active, Rating, Score, Price, Info, Photo, Born, "
    "Updated, Tags) VALUES "
    "(1, 'Marc', 'Richards', true, 4.5, 1.25, NUMERIC '12345.678901234', JSON '{\"a\":[1,2]}', b'\\x01\\x02', "
    "DATE '1970-09-03', TIMESTAMP '2026-01-02T03:04:05.123456789Z', ['x','y']), "
    "(2, NULL, 'Kim', NULL, CAST('nan' AS FLOAT64), NULL, NULL, NULL, NULL, NULL, NULL, NULL), "
    "(3, 'Big', 'Int', NULL, CAST('inf' AS FLOAT64), NULL, NULL, NULL, NULL, NULL, NULL, [CAST(NULL AS STRING)])",
    "INSERT INTO Albums (SingerId, AlbumId, Title) VALUES (1, 1, 'Total Junk'), (1, 2, 'Go Go')",
    "INSERT INTO Concerts (ConcertId, SingerId, Venue) VALUES ('c1', 1, 'Hall')",
    "INSERT INTO shop.Items (Id, Name) VALUES (1, 'one'), (2, 'two')",
]

POSTGRES_DDL = [
    """CREATE TABLE singers (
  singer_id bigint NOT NULL PRIMARY KEY,
  first_name varchar(1024),
  last_name text NOT NULL DEFAULT 'none',
  active boolean,
  rating double precision,
  score real,
  price numeric,
  info jsonb,
  photo bytea,
  born date,
  updated timestamptz,
  tags text[],
  full_name text GENERATED ALWAYS AS (first_name || ' ' || last_name) STORED
)""",
    """CREATE TABLE albums (
  singer_id bigint NOT NULL,
  album_id bigint NOT NULL,
  title text,
  PRIMARY KEY (singer_id, album_id)
) INTERLEAVE IN PARENT singers ON DELETE CASCADE""",
    "CREATE INDEX albums_by_title ON albums(title)",
    "CREATE VIEW singer_names SQL SECURITY INVOKER AS SELECT singer_id, first_name FROM singers",
    "CREATE SCHEMA shop",
    "CREATE TABLE shop.items (id bigint PRIMARY KEY, name text)",
]

POSTGRES_ROWS = [
    "INSERT INTO singers (singer_id, first_name, last_name, active, rating, price, info, photo, born, updated, tags) "
    "VALUES (1, 'Marc', 'Richards', true, 4.5, 12.5, '{\"a\":1}'::jsonb, '\\x0102'::bytea, '1970-09-03', "
    "'2026-01-02T03:04:05Z', ARRAY['x','y']), "
    "(2, NULL, 'Kim', NULL, 'NaN'::float8, NULL, NULL, NULL, NULL, NULL, NULL)",
    "INSERT INTO albums (singer_id, album_id, title) VALUES (1, 1, 'Total Junk')",
    "INSERT INTO shop.items (id, name) VALUES (1, 'one')",
]


@dataclass(frozen=True)
class Stand:
    url: str
    project: str
    instance: str
    google: str
    postgres: str


def _ok(answer: httpx.Response) -> dict[str, object]:
    if answer.status_code >= 300:
        raise RuntimeError(f"The Spanner emulator refused the stand: {answer.status_code} {answer.text[:300]}")
    body = answer.json()
    assert isinstance(body, dict)
    return body


def _write(client: httpx.Client, database: str, statements: list[str]) -> None:
    session = str(_ok(client.post(f"/{database}/sessions", json={}))["name"])
    transaction: str | None = None
    for number, sql in enumerate(statements, start=1):
        body: dict[str, object] = {
            "sql": sql,
            "seqno": str(number),
            "transaction": {"id": transaction} if transaction else {"begin": {"readWrite": {}}},
        }
        answer = _ok(client.post(f"/{session}:executeSql", json=body))
        if transaction is None:
            metadata = answer.get("metadata")
            assert isinstance(metadata, dict)
            transaction = str(metadata["transaction"]["id"])  # type: ignore[index] - the emulator's own answer
    _ok(client.post(f"/{session}:commit", json={"transactionId": transaction}))
    client.delete(f"/{session}")


def build(url: str, project: str = "test") -> Stand:
    suffix = uuid.uuid4().hex[:8]
    google, postgres = f"g_{suffix}", f"pg_{suffix}"
    with httpx.Client(base_url=url.rstrip("/") + "/v1", timeout=60) as client:
        instance = client.get(f"/projects/{project}/instances/{INSTANCE}")
        if instance.status_code == 404:
            _ok(
                client.post(
                    f"/projects/{project}/instances",
                    json={
                        "instanceId": INSTANCE,
                        "instance": {
                            "config": f"projects/{project}/instanceConfigs/emulator-config",
                            "displayName": INSTANCE,
                            "nodeCount": 1,
                        },
                    },
                )
            )
        base = f"projects/{project}/instances/{INSTANCE}/databases"
        _ok(client.post(f"/{base}", json={"createStatement": f"CREATE DATABASE {google}", "extraStatements": GOOGLE_DDL}))
        _ok(
            client.post(
                f"/{base}",
                json={"createStatement": f'CREATE DATABASE "{postgres}"', "databaseDialect": "POSTGRESQL"},
            )
        )
        _ok(client.patch(f"/{base}/{postgres}/ddl", json={"statements": POSTGRES_DDL}))
        _write(client, f"{base}/{google}", GOOGLE_ROWS)
        _write(client, f"{base}/{postgres}", POSTGRES_ROWS)
    return Stand(url=url, project=project, instance=INSTANCE, google=google, postgres=postgres)


def drop(stand: Stand) -> None:
    with httpx.Client(base_url=stand.url.rstrip("/") + "/v1", timeout=60) as client:
        for database in (stand.google, stand.postgres):
            client.delete(f"/projects/{stand.project}/instances/{stand.instance}/databases/{database}")


@pytest.fixture(scope="session")
def spanner_stand() -> Iterator[Stand]:
    """The stand for every Spanner test of the run, dropped at its end."""
    stand = build(SPANNER.require())
    yield stand
    drop(stand)
