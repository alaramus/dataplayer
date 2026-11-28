"""Changing the columns of a BigQuery table (D27, D486).

Each change is one `ALTER TABLE`, run as a job: BigQuery changes a schema
without a transaction, so two changes are two statements, and a statement it
refuses changed nothing. What BigQuery cannot do is refused here first, in
words, rather than sent: a column added as required, one made required
afterwards, a type that is not a widening (*checked*).
"""

import re
from decimal import Decimal, InvalidOperation

from app.adapters.bigquery.relation import CHANGEABLE, BigqueryRelation, TableFacts
from app.adapters.bigquery.types import base_type, is_array, quoted
from app.adapters.bigquery.vocabulary import COLUMN_TYPES, WIDENS_TO
from app.adapters.column_changes import (
    AddColumnRequest,
    ColumnChangeResult,
    ColumnDefaultRequest,
    ColumnNullabilityRequest,
    ColumnNullabilityResult,
    ColumnTypeChanged,
    ColumnTypeChangeResult,
    ColumnTypeRequest,
    DropColumnRequest,
    NullabilityChanged,
    RenameColumnRequest,
)
from app.adapters.protocol import AdapterError
from app.core.translation import say

_INTEGER = re.compile(r"-?\d+")
_MOMENT_WORDS = {"DATE", "DATETIME", "TIME", "TIMESTAMP"}


def text_literal(value: str) -> str:
    """A GoogleSQL string literal, every quote and backslash escaped."""
    escaped = value.replace("\\", "\\\\").replace('"', '\\"').replace("\n", "\\n").replace("\r", "\\r")
    return f'"{escaped}"'


def literal_of(type_sql: str, value: str) -> str:
    """A default written as a literal of the column's own type, never SQL (D2c)."""
    match type_sql:
        case "STRING":
            return text_literal(value)
        case "INT64":
            if not _INTEGER.fullmatch(value.strip()):
                raise ValueError(say('"{value}" is not a whole number', value=value))
            return str(int(value))
        case "NUMERIC" | "BIGNUMERIC" | "FLOAT64":
            try:
                number = Decimal(value.strip())
            except (InvalidOperation, ValueError):
                raise ValueError(say('"{value}" is not a number', value=value)) from None
            if not number.is_finite():
                raise ValueError(say('"{value}" is not a number', value=value))
            return f"{type_sql} {text_literal(str(number))}" if type_sql != "FLOAT64" else str(number)
        case "BOOL":
            lowered = value.strip().lower()
            if lowered not in ("true", "false"):
                raise ValueError(say("A boolean is true or false"))
            return lowered.upper()
        case "JSON":
            return f"JSON {text_literal(value)}"
        case _ if type_sql in _MOMENT_WORDS:
            # BigQuery reads the text as the type and refuses what it cannot.
            return f"{type_sql} {text_literal(value)}"
    raise ValueError(say("A default of this type is written in the console"))


def changeable(facts: TableFacts) -> TableFacts:
    if facts.type not in CHANGEABLE:
        raise ValueError(say("BigQuery changes the columns of a table only"))
    return facts


class BigqueryColumns:
    def __init__(self, relation: BigqueryRelation) -> None:
        self._relation = relation
        self._session = relation.session

    async def _table(self, node_id: str) -> TableFacts:
        return changeable(await self._relation.facts(node_id))

    @staticmethod
    def _field(facts: TableFacts, name: str) -> dict[str, object]:
        found = next((field for field in facts.fields if field.get("name") == name), None)
        if found is None:
            raise ValueError(say('Relation has no column "{column}"', column=name))
        return found

    async def _alter(self, facts: TableFacts, action: str) -> None:
        """One `ALTER TABLE`; Google's refusal of it is the person's to read."""
        try:
            await self._session.change(f"ALTER TABLE {facts.path} {action}", facts.location)
        except AdapterError as refused:
            if refused.error_kind == "config":
                raise ValueError(refused.message) from None
            raise

    async def add_column(self, request: AddColumnRequest) -> ColumnChangeResult:
        facts = await self._table(request.node_id)
        if any(str(field.get("name")).lower() == request.name.lower() for field in facts.fields):
            raise ValueError(say('Relation already has a column "{name}"', name=request.name))
        option = COLUMN_TYPES.get(request.type_code)
        if option is None:
            raise ValueError(say('Unknown column type "{code}"', code=request.type_code))
        if not request.nullable:
            raise ValueError(say("BigQuery adds a column that may be empty; rows already there have no value for it"))
        # A type of the vocabulary above, written by this package.
        await self._alter(facts, f"ADD COLUMN {quoted(request.name)} {option.sql}")
        return ColumnChangeResult(name=request.name)

    async def drop_column(self, request: DropColumnRequest) -> ColumnChangeResult:
        facts = await self._table(request.node_id)
        self._field(facts, request.name)
        if request.name in facts.layout_columns:
            raise ValueError(
                say('"{name}" partitions or clusters the table, so BigQuery keeps it', name=request.name)
            )
        await self._alter(facts, f"DROP COLUMN {quoted(request.name)}")
        return ColumnChangeResult(name=request.name)

    async def rename_column(self, request: RenameColumnRequest) -> ColumnChangeResult:
        facts = await self._table(request.node_id)
        self._field(facts, request.name)
        if any(str(field.get("name")).lower() == request.new_name.lower() for field in facts.fields):
            raise ValueError(say('Relation already has a column "{name}"', name=request.new_name))
        await self._alter(facts, f"RENAME COLUMN {quoted(request.name)} TO {quoted(request.new_name)}")
        return ColumnChangeResult(name=request.new_name)

    async def change_column_default(self, request: ColumnDefaultRequest) -> ColumnChangeResult:
        facts = await self._table(request.node_id)
        field = self._field(facts, request.name)
        column = quoted(request.name)
        if request.action == "drop":
            if not field.get("defaultValueExpression"):
                raise ValueError(say("The column has no default to remove"))
            await self._alter(facts, f"ALTER COLUMN {column} DROP DEFAULT")
            return ColumnChangeResult(name=request.name)
        if is_array(field) or base_type(field) == "STRUCT":
            raise ValueError(say("A default of this type is written in the console"))
        literal = literal_of(base_type(field), request.value or "")
        await self._alter(facts, f"ALTER COLUMN {column} SET DEFAULT {literal}")
        return ColumnChangeResult(name=request.name)

    async def change_column_nullability(self, request: ColumnNullabilityRequest) -> ColumnNullabilityResult:
        facts = await self._table(request.node_id)
        field = self._field(facts, request.name)
        required = str(field.get("mode") or "NULLABLE").upper() == "REQUIRED"
        if not request.nullable:
            raise ValueError(say("BigQuery does not make a column required once it is there"))
        if not required:
            raise ValueError(say("The column already accepts rows with no value"))
        await self._alter(facts, f"ALTER COLUMN {quoted(request.name)} DROP NOT NULL")
        return NullabilityChanged(name=request.name, nullable=True)

    async def change_column_type(self, request: ColumnTypeRequest) -> ColumnTypeChangeResult:
        facts = await self._table(request.node_id)
        field = self._field(facts, request.name)
        option = COLUMN_TYPES.get(request.type_code)
        if option is None:
            raise ValueError(say('Unknown column type "{code}"', code=request.type_code))
        current = base_type(field)
        if current == option.sql and not is_array(field):
            raise ValueError(say('The column already has type "{sql}"', sql=option.sql))
        if is_array(field) or option.sql not in WIDENS_TO.get(current, frozenset()):
            raise ValueError(
                say(
                    "BigQuery only widens a type: INT64 to NUMERIC, BIGNUMERIC or FLOAT64, "
                    "NUMERIC to BIGNUMERIC or FLOAT64"
                )
            )
        await self._alter(facts, f"ALTER COLUMN {quoted(request.name)} SET DATA TYPE {option.sql}")
        return ColumnTypeChanged(name=request.name, type_sql=option.sql)
