"""A Spanner table read from `INFORMATION_SCHEMA` (D528).

Both dialects keep the same views with the same columns; names are written in
lower case, which GoogleSQL takes whatever the case and PostgreSQL needs
(checked). The emulator returns rows in no particular order, so every read
says its own (checked).
"""

from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Any

from app.adapters.spanner.session import Parameters, SpannerSession
from app.adapters.spanner.sql import Dialect
from app.adapters.spanner.types import SpannerType, parse_type

STRING = {"code": "STRING"}

# The schemas Spanner keeps for itself, in either case.
SYSTEM_SCHEMAS = ("INFORMATION_SCHEMA", "SPANNER_SYS", "information_schema", "spanner_sys", "pg_catalog")


def _system_list() -> str:
    return ", ".join(f"'{name}'" for name in SYSTEM_SCHEMAS)


def params_of(dialect: Dialect, *values: str) -> tuple[list[str], Parameters]:
    """Placeholders and STRING parameters for names compared in a WHERE."""
    places: list[str] = []
    params: dict[str, tuple[dict[str, Any], Any]] = {}
    for index, value in enumerate(values):
        place, name = dialect.placeholder(index)
        places.append(place)
        params[name] = (STRING, value)
    return places, params


def _scoped(where: str, alias: str) -> str:
    """`table_schema = … AND table_name = …` with each name of a joined view's alias."""
    return where.replace("table_schema", f"{alias}.table_schema").replace("table_name", f"{alias}.table_name")


def truth(value: Any) -> bool:
    """`true`, `YES`: how each dialect says a yes in INFORMATION_SCHEMA."""
    if isinstance(value, bool):
        return value
    return str(value).upper() in ("YES", "TRUE")


@dataclass(frozen=True)
class ColumnFacts:
    name: str
    position: int
    type: SpannerType
    nullable: bool
    default: str | None
    generated: str | None
    commit_timestamp: bool = False

    @property
    def stored(self) -> bool:
        return self.generated is None


@dataclass(frozen=True)
class IndexFacts:
    name: str
    unique: bool
    null_filtered: bool
    columns: list[tuple[str, str]]
    storing: list[str]
    interleaved_in: str | None


@dataclass(frozen=True)
class ForeignKeyFacts:
    name: str
    columns: list[str]
    target_schema: str
    target_table: str
    target_columns: list[str]
    on_delete: str


@dataclass(frozen=True)
class CheckFacts:
    name: str
    expression: str


@dataclass(frozen=True)
class RelationRow:
    """One line of `INFORMATION_SCHEMA.TABLES`."""

    schema: str
    name: str
    kind: str
    parent: str | None
    on_delete: str | None

    @property
    def is_view(self) -> bool:
        return self.kind == "VIEW"


@dataclass
class TableFacts:
    instance: str
    database: str
    dialect: Dialect
    row: RelationRow
    columns: list[ColumnFacts] = field(default_factory=list)
    key: list[str] = field(default_factory=list)
    indexes: list[IndexFacts] = field(default_factory=list)
    foreign_keys: list[ForeignKeyFacts] = field(default_factory=list)
    checks: list[CheckFacts] = field(default_factory=list)
    view_definition: str | None = None
    # Tables interleaved in this one, and whether deleting a row cascades to them.
    children: list[tuple[str, str]] = field(default_factory=list)

    @property
    def schema(self) -> str:
        return self.row.schema

    @property
    def name(self) -> str:
        return self.row.name

    @property
    def is_view(self) -> bool:
        return self.row.is_view

    @property
    def path(self) -> str:
        return self.dialect.path(self.schema, self.name)

    @property
    def mutation_name(self) -> str:
        return self.dialect.table_name(self.schema, self.name)

    def column(self, name: str) -> ColumnFacts | None:
        return next((one for one in self.columns if one.name == name), None)


_TABLES = """
SELECT table_schema, table_name, table_type, parent_table_name, on_delete_action
FROM information_schema.tables
WHERE table_schema NOT IN ({system})
ORDER BY table_schema, table_name
"""

_SCHEMAS = """
SELECT schema_name FROM information_schema.schemata
WHERE schema_name NOT IN ({system})
ORDER BY schema_name
"""


def relation_row(row: Sequence[Any]) -> RelationRow:
    return RelationRow(
        schema=str(row[0] or ""),
        name=str(row[1]),
        kind=str(row[2] or "BASE TABLE"),
        parent=str(row[3]) if row[3] else None,
        on_delete=str(row[4]) if row[4] else None,
    )


async def relation_rows(session: SpannerSession, instance: str, database: str) -> list[RelationRow]:
    """Every table and view of the database, the system's left out."""
    answer = await session.query(instance, database, _TABLES.format(system=_system_list()))
    return [relation_row(row) for row in answer.rows]


async def schema_names(session: SpannerSession, instance: str, database: str) -> list[str]:
    answer = await session.query(instance, database, _SCHEMAS.format(system=_system_list()))
    return [str(row[0] or "") for row in answer.rows]


async def read_table(
    session: SpannerSession, instance: str, database: str, schema: str, name: str
) -> TableFacts | None:
    """The table's columns, key, indexes, foreign keys and checks; None when it is not there."""
    dialect = Dialect.of(await session.dialect(instance, database))
    places, params = params_of(dialect, schema, name)
    where = f"table_schema = {places[0]} AND table_name = {places[1]}"
    found = await session.query(
        instance,
        database,
        "SELECT table_schema, table_name, table_type, parent_table_name, on_delete_action "  # noqa: S608 - fixed text
        f"FROM information_schema.tables WHERE {where}",
        params,
    )
    if not found.rows:
        return None
    facts = TableFacts(instance, database, dialect, relation_row(found.rows[0]))
    columns = await session.query(
        instance,
        database,
        "SELECT column_name, ordinal_position, spanner_type, is_nullable, column_default, "  # noqa: S608
        f"is_generated, generation_expression FROM information_schema.columns WHERE {where} "
        "ORDER BY ordinal_position",
        params,
    )
    commit_columns: set[str] = set()
    if not dialect.postgres:
        options = await session.query(
            instance,
            database,
            "SELECT column_name FROM information_schema.column_options "  # noqa: S608
            f"WHERE {where} AND option_name = 'allow_commit_timestamp' AND option_value = 'TRUE'",
            params,
        )
        commit_columns = {str(row[0]) for row in options.rows}
    for row in columns.rows:
        type_text = str(row[2] or "")
        facts.columns.append(
            ColumnFacts(
                name=str(row[0]),
                position=int(row[1]),
                type=parse_type(type_text, postgres=dialect.postgres),
                nullable=truth(row[3]),
                default=str(row[4]) if row[4] is not None else None,
                generated=str(row[6]) if str(row[5] or "NEVER").upper() == "ALWAYS" and row[6] else None,
                commit_timestamp=str(row[0]) in commit_columns or type_text == "spanner.commit_timestamp",
            )
        )
    if facts.is_view:
        views = await session.query(
            instance,
            database,
            f"SELECT view_definition FROM information_schema.views WHERE {where}",  # noqa: S608
            params,
        )
        facts.view_definition = str(views.rows[0][0]) if views.rows else None
        return facts
    await _read_indexes(session, facts, where, params)
    await _read_foreign_keys(session, facts, where, params)
    await _read_checks(session, facts, where, params)
    children = await session.query(
        instance,
        database,
        "SELECT table_name, on_delete_action FROM information_schema.tables "  # noqa: S608
        f"WHERE table_schema = {places[0]} AND parent_table_name = {places[1]} ORDER BY table_name",
        params,
    )
    facts.children = [(str(row[0]), str(row[1] or "NO ACTION")) for row in children.rows]
    return facts


async def _read_indexes(session: SpannerSession, facts: TableFacts, where: str, params: Parameters) -> None:
    columns = await session.query(
        facts.instance,
        facts.database,
        "SELECT index_name, column_name, ordinal_position, column_ordering "  # noqa: S608
        f"FROM information_schema.index_columns WHERE {where} "
        "ORDER BY index_name, ordinal_position",
        params,
    )
    keyed: dict[str, list[tuple[str, str]]] = {}
    storing: dict[str, list[str]] = {}
    for row in columns.rows:
        index, column, position = str(row[0]), str(row[1]), row[2]
        if position is None:
            storing.setdefault(index, []).append(column)
        else:
            keyed.setdefault(index, []).append((column, str(row[3] or "ASC")))
    # A key's columns sorted by their position: the emulator orders the text.
    for index, items in keyed.items():
        positions = {
            str(row[1]): int(row[2]) for row in columns.rows if str(row[0]) == index and row[2] is not None
        }
        items.sort(key=lambda item: positions.get(item[0], 0))
    facts.key = [name for name, _ in keyed.get("PRIMARY_KEY", [])]
    indexes = await session.query(
        facts.instance,
        facts.database,
        "SELECT index_name, is_unique, is_null_filtered, parent_table_name, spanner_is_managed "  # noqa: S608
        f"FROM information_schema.indexes WHERE {where} AND index_type = 'INDEX' ORDER BY index_name",
        params,
    )
    for row in indexes.rows:
        # The index Spanner keeps behind a foreign key is its own: dropped with
        # the key, refused when dropped by name (checked).
        if truth(row[4]):
            continue
        name = str(row[0])
        facts.indexes.append(
            IndexFacts(
                name=name,
                unique=truth(row[1]),
                null_filtered=truth(row[2]),
                columns=keyed.get(name, []),
                storing=storing.get(name, []),
                interleaved_in=str(row[3]) if row[3] else None,
            )
        )


async def _read_foreign_keys(session: SpannerSession, facts: TableFacts, where: str, params: Parameters) -> None:
    """A foreign key's target is the table of the unique constraint it names (checked)."""
    found = await session.query(
        facts.instance,
        facts.database,
        "SELECT k.constraint_name, k.column_name, k.position_in_unique_constraint, "  # noqa: S608
        "r.unique_constraint_schema, r.unique_constraint_name, r.delete_rule "
        "FROM information_schema.key_column_usage AS k "
        "JOIN information_schema.referential_constraints AS r "
        "ON r.constraint_schema = k.constraint_schema AND r.constraint_name = k.constraint_name "
        f"WHERE {_scoped(where, 'k')} "
        "ORDER BY k.constraint_name, k.ordinal_position",
        params,
    )
    keys: dict[str, dict[str, Any]] = {}
    for row in found.rows:
        key = keys.setdefault(
            str(row[0]),
            {"columns": [], "positions": [], "schema": str(row[3] or ""), "unique": str(row[4]), "rule": str(row[5] or "")},
        )
        key["columns"].append(str(row[1]))
        key["positions"].append(int(row[2] or 0))
    for name, key in keys.items():
        dialect = facts.dialect
        places, unique_params = params_of(dialect, key["schema"], key["unique"])
        target = await session.query(
            facts.instance,
            facts.database,
            "SELECT table_name, column_name, ordinal_position FROM information_schema.key_column_usage "  # noqa: S608
            f"WHERE constraint_schema = {places[0]} AND constraint_name = {places[1]} ORDER BY ordinal_position",
            unique_params,
        )
        if not target.rows:
            continue
        by_position = {int(row[2]): str(row[1]) for row in target.rows}
        facts.foreign_keys.append(
            ForeignKeyFacts(
                name=name,
                columns=key["columns"],
                target_schema=key["schema"],
                target_table=str(target.rows[0][0]),
                target_columns=[by_position.get(position, "") for position in key["positions"]],
                on_delete=key["rule"],
            )
        )


async def _read_checks(session: SpannerSession, facts: TableFacts, where: str, params: Parameters) -> None:
    found = await session.query(
        facts.instance,
        facts.database,
        "SELECT c.constraint_name, c.check_clause FROM information_schema.check_constraints AS c "  # noqa: S608
        "JOIN information_schema.table_constraints AS t "
        "ON t.constraint_schema = c.constraint_schema AND t.constraint_name = c.constraint_name "
        f"WHERE {_scoped(where, 't')} AND t.constraint_type = 'CHECK' "
        "ORDER BY c.constraint_name",
        params,
    )
    for row in found.rows:
        name = str(row[0])
        # Spanner keeps a NOT NULL as a check of its own (checked).
        if name.upper().startswith("CK_IS_NOT_NULL_"):
            continue
        facts.checks.append(CheckFacts(name=name, expression=str(row[1] or "")))
