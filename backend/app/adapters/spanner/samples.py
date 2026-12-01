"""The lab a Spanner emulator started here is filled with (D80, D534).

The emulator keeps nothing and starts empty, so the lab makes an instance,
`lab`, and two databases in it: `lab_google` in GoogleSQL and `lab_pg` in
PostgreSQL, each with a table of most types, an interleaved child, a foreign
key, an index, a view and a named schema, and rows to read. Made by the same
admin and DML calls a connection makes. Only the emulator is filled: a real
instance is somebody's own and costs money.
"""

from app.adapters.protocol import AdapterError
from app.adapters.spanner.session import SpannerSession, Transaction
from app.core.translation import say

INSTANCE = "lab"
GOOGLE = "lab_google"
POSTGRES = "lab_pg"

GOOGLE_DDL = [
    """CREATE TABLE Singers (
  SingerId INT64 NOT NULL,
  FirstName STRING(1024),
  LastName STRING(MAX) NOT NULL DEFAULT ("none"),
  Active BOOL,
  Rating FLOAT64,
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
    "CREATE TABLE shop.Items (Id INT64 NOT NULL, Name STRING(MAX), Price NUMERIC) PRIMARY KEY (Id)",
]

GOOGLE_ROWS = [
    "INSERT INTO Singers (SingerId, FirstName, LastName, Active, Rating, Price, Info, Photo, Born, Updated, Tags) VALUES "
    "(1, 'Marc', 'Richards', true, 4.5, NUMERIC '12345.678901234', JSON '{\"genre\":[\"rock\",\"folk\"]}', "
    "b'\\x01\\x02', DATE '1970-09-03', TIMESTAMP '2026-01-02T03:04:05.123456Z', ['vocals','guitar']), "
    "(2, 'Catalina', 'Smith', true, 4.9, NUMERIC '99.5', JSON '{\"genre\":[\"jazz\"]}', NULL, DATE '1990-08-17', "
    "TIMESTAMP '2026-02-03T04:05:06Z', ['vocals']), "
    "(3, 'Alice', 'Trentor', false, NULL, NULL, NULL, NULL, NULL, NULL, NULL), "
    "(4, 'Lea', 'Martin', true, 3.8, NUMERIC '0.25', NULL, NULL, DATE '1985-01-30', NULL, ['drums','keys'])",
    "INSERT INTO Albums (SingerId, AlbumId, Title) VALUES "
    "(1, 1, 'Total Junk'), (1, 2, 'Go, Go, Go'), (2, 1, 'Green'), (2, 2, 'Forever Hold Your Peace'), (4, 1, 'Terrified')",
    "INSERT INTO Concerts (ConcertId, SingerId, Venue) VALUES "
    "('c-001', 1, 'Hall of Fame'), ('c-002', 2, 'Blue Note'), ('c-003', 1, 'Royal Albert Hall')",
    "INSERT INTO shop.Items (Id, Name, Price) VALUES (1, 'Guitar strings', NUMERIC '9.99'), (2, 'Drumsticks', NUMERIC '14.50')",
]

POSTGRES_DDL = [
    """CREATE TABLE singers (
  singer_id bigint NOT NULL PRIMARY KEY,
  first_name varchar(1024),
  last_name text NOT NULL DEFAULT 'none',
  active boolean,
  rating double precision,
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
    """CREATE TABLE concerts (
  concert_id varchar(36) NOT NULL PRIMARY KEY,
  singer_id bigint,
  venue text,
  CONSTRAINT fk_concert_singer FOREIGN KEY (singer_id) REFERENCES singers (singer_id)
)""",
    "CREATE VIEW singer_names SQL SECURITY INVOKER AS SELECT singer_id, first_name FROM singers",
    "CREATE SCHEMA shop",
    "CREATE TABLE shop.items (id bigint PRIMARY KEY, name text, price numeric)",
]

POSTGRES_ROWS = [
    "INSERT INTO singers (singer_id, first_name, last_name, active, rating, price, info, photo, born, updated, tags) VALUES "
    "(1, 'Marc', 'Richards', true, 4.5, 12345.678901234, '{\"genre\":[\"rock\",\"folk\"]}'::jsonb, '\\x0102'::bytea, "
    "'1970-09-03', '2026-01-02T03:04:05Z', ARRAY['vocals','guitar']), "
    "(2, 'Catalina', 'Smith', true, 4.9, 99.5, '{\"genre\":[\"jazz\"]}'::jsonb, NULL, '1990-08-17', "
    "'2026-02-03T04:05:06Z', ARRAY['vocals']), "
    "(3, 'Alice', 'Trentor', false, NULL, NULL, NULL, NULL, NULL, NULL, NULL)",
    "INSERT INTO albums (singer_id, album_id, title) VALUES (1, 1, 'Total Junk'), (1, 2, 'Go, Go, Go'), (2, 1, 'Green')",
    "INSERT INTO concerts (concert_id, singer_id, venue) VALUES ('c-001', 1, 'Hall of Fame'), ('c-002', 2, 'Blue Note')",
    "INSERT INTO shop.items (id, name, price) VALUES (1, 'Guitar strings', 9.99), (2, 'Drumsticks', 14.50)",
]


class SpannerSamples:
    def __init__(self, session: SpannerSession) -> None:
        self._session = session

    async def install_sample_data(self) -> str:
        if not self._session.emulated:
            raise AdapterError("config", say("A lab is made only in the Spanner emulator"))
        project = await self._session.project()
        if await self._session.instance(INSTANCE) is None:
            operation = await self._session.call(
                "POST",
                f"/projects/{project}/instances",
                body={
                    "instanceId": INSTANCE,
                    "instance": {
                        "config": f"projects/{project}/instanceConfigs/emulator-config",
                        "displayName": INSTANCE,
                        "nodeCount": 1,
                    },
                },
            )
            await self._session.operation(operation)
        made: list[str] = []
        present = {str(item.get("name") or "").rsplit("/", 1)[-1] for item in await self._session.databases(INSTANCE)}
        for database, dialect, ddl, rows in (
            (GOOGLE, None, GOOGLE_DDL, GOOGLE_ROWS),
            (POSTGRES, "POSTGRESQL", POSTGRES_DDL, POSTGRES_ROWS),
        ):
            if database in present:
                continue
            body: dict[str, object] = (
                {"createStatement": f'CREATE DATABASE "{database}"', "databaseDialect": dialect}
                if dialect
                else {"createStatement": f"CREATE DATABASE `{database}`"}
            )
            await self._session.operation(
                await self._session.call("POST", f"/projects/{project}/instances/{INSTANCE}/databases", body=body)
            )
            await self._session.update_ddl(INSTANCE, database, ddl)

            async def work(transaction: Transaction, rows: list[str] = rows) -> None:
                for statement in rows:
                    await transaction.execute(statement)

            await self._session.read_write(INSTANCE, database, work)
            made.append(database)
        if not made:
            return say("The lab was already there")
        return say("Instance {instance} with databases {names}", instance=INSTANCE, names=", ".join(made))
