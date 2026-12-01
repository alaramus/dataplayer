"""Composing a Spanner statement in the database's dialect (D527, D529).

A name is quoted by `Identifier` — backticks in GoogleSQL, double quotes in
PostgreSQL — and a value is a parameter: `@p0` with a `paramTypes` entry in
GoogleSQL, `$1` in PostgreSQL, sent apart from the statement. Everything else
is `app.adapters.compose`.
"""

from dataclasses import dataclass
from typing import Any, Literal

from app.adapters.compose import SQL as SQL
from app.adapters.compose import Composable as Composable
from app.adapters.compose import Composed as Composed

type DialectName = Literal["google", "postgres"]

POSTGRESQL = "POSTGRESQL"


@dataclass(frozen=True)
class Dialect:
    name: DialectName

    @classmethod
    def of(cls, database_dialect: str) -> Dialect:
        """From the admin API's `databaseDialect` (checked)."""
        return cls("postgres" if database_dialect == POSTGRESQL else "google")

    @property
    def postgres(self) -> bool:
        return self.name == "postgres"

    @property
    def default_schema(self) -> str:
        """The schema a database's own tables are in: `""` or `public` (checked)."""
        return "public" if self.postgres else ""

    @property
    def title(self) -> str:
        return "PostgreSQL" if self.postgres else "GoogleSQL"

    def quote(self, name: str) -> str:
        if self.postgres:
            return '"' + name.replace('"', '""') + '"'
        return "`" + name.replace("\\", "\\\\").replace("`", "\\`") + "`"

    def path(self, schema: str, table: str) -> str:
        """A table's name in a statement, its schema left out when it is the default."""
        if not schema or schema == self.default_schema:
            return self.quote(table)
        return f"{self.quote(schema)}.{self.quote(table)}"

    def table_name(self, schema: str, table: str) -> str:
        """A table's name as a mutation and `INFORMATION_SCHEMA` name it: `shop.Items`."""
        if not schema or schema == self.default_schema:
            return table
        return f"{schema}.{table}"

    def placeholder(self, index: int) -> tuple[str, str]:
        """The text a value's place is written as, and the name its value travels under."""
        if self.postgres:
            return f"${index + 1}", f"p{index + 1}"
        return f"@p{index}", f"p{index}"


class Identifier(Composable):
    """A name, each part quoted apart."""

    def __init__(self, dialect: Dialect, *parts: str) -> None:
        self._dialect = dialect
        self._parts = parts

    def text(self) -> str:
        return ".".join(self._dialect.quote(part) for part in self._parts)

    def readable(self) -> str:
        return self.text()


class Table(Composable):
    """A table, its schema left out when it is the database's own."""

    def __init__(self, dialect: Dialect, schema: str, table: str) -> None:
        self._text = dialect.path(schema, table)

    def text(self) -> str:
        return self._text

    def readable(self) -> str:
        return self._text


class Params:
    """The parameters of one statement, each named as it is added.

    The type is always written by this adapter from the column's own type,
    never by a client.
    """

    def __init__(self, dialect: Dialect) -> None:
        self.dialect = dialect
        self.values: dict[str, tuple[dict[str, Any], Any]] = {}

    def add(self, value: Any, type_: dict[str, Any]) -> Composable:
        place, name = self.dialect.placeholder(len(self.values))
        self.values[name] = (type_, value)
        return SQL(place)
