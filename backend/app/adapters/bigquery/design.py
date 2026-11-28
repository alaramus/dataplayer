"""Planning and creating one designed BigQuery table (D117, D486).

The plan a person reviews and the statement that runs come from one composer,
and the plan is one `CREATE TABLE`. How the table is kept — not partitioned,
partitioned by a column's day, hour, month or year, or by the day rows were
loaded — is the designer's engine, and each engine takes up to four columns to
cluster by. BigQuery's keys are not enforced and it has no indexes, checks,
identities or computed columns, so a definition asking for one is a problem
next to that object rather than a statement Google refuses after the review.
"""

import hashlib
import json
from collections.abc import Sequence
from dataclasses import dataclass, field
from typing import Literal

from app.adapters.bigquery.catalog import BigqueryCatalog
from app.adapters.bigquery.columns import literal_of, text_literal
from app.adapters.bigquery.ids import named, table_id
from app.adapters.bigquery.names import column_name, table_name
from app.adapters.bigquery.session import BigquerySession, Gone
from app.adapters.bigquery.types import quoted
from app.adapters.catalog import CatalogNode, SchemaNode
from app.adapters.expressions import FunctionCall, LiteralValue
from app.adapters.protocol import AdapterError
from app.adapters.table_design import (
    DesignAbilities,
    DesignColumn,
    DesignColumnType,
    DesignRefused,
    DesignTypeCategory,
    DesignTypeOption,
    DesignTypeParameter,
    EngineOption,
    EngineParameter,
    ExpressionDefault,
    FunctionOption,
    HypertableOffer,
    IdentityGeneration,
    LiteralDefault,
    NoGeneration,
    PlannedStatement,
    PlanProblem,
    StoredGeneration,
    TableDefinition,
    TableDesignOptions,
    TablePlan,
    TablePlanRequest,
)
from app.adapters.words import worded_titles
from app.core.translation import N_, say

MAX_CLUSTER = 4


@dataclass(frozen=True)
class _Type:
    option: DesignTypeOption
    base: str


def _type(
    code: str,
    title: str,
    base: str,
    *,
    parameters: list[DesignTypeParameter] | None = None,
    category: DesignTypeCategory = "other",
) -> _Type:
    spelling = base
    if parameters == ["length"]:
        spelling = f"{base}(L)"
    elif parameters:
        spelling = f"{base}(P, S)"
    return _Type(
        option=DesignTypeOption(
            code=code,
            title=title,
            sql=spelling,
            parameters=parameters or [],
            array_supported=True,
            identity_supported=False,
            category=category,
        ),
        base=base,
    )


# Codes shared with the add-a-column vocabulary (D27) mean the same type here.
DESIGN_TYPES: dict[str, _Type] = {
    item.option.code: item
    for item in (
        _type("text", N_("Text"), "STRING", parameters=["length"], category="text"),
        _type("int64", N_("Big integer"), "INT64", category="number"),
        _type(
            "numeric",
            N_("Decimal"),
            "NUMERIC",
            parameters=["precision", "scale"],
            category="number",
        ),
        _type(
            "bignumeric",
            N_("Big decimal"),
            "BIGNUMERIC",
            parameters=["precision", "scale"],
            category="number",
        ),
        _type("float64", N_("Floating point"), "FLOAT64", category="number"),
        _type("boolean", N_("Boolean"), "BOOL", category="boolean"),
        _type("bytes", N_("Bytes"), "BYTES", parameters=["length"]),
        _type("date", N_("Date"), "DATE", category="temporal"),
        _type("datetime", N_("Date and time"), "DATETIME", category="temporal"),
        _type("time", N_("Time"), "TIME", category="temporal"),
        _type("timestamp", N_("Timestamp"), "TIMESTAMP", category="temporal"),
        _type("interval", N_("Interval"), "INTERVAL", category="temporal"),
        _type("json", N_("JSON"), "JSON", category="document"),
        _type("geography", N_("Geography"), "GEOGRAPHY"),
    )
}

# The defaults BigQuery computes when a row is written without the column.
_FUNCTIONS: dict[str, tuple[FunctionOption, str]] = {
    option.code: (option, fragment)
    for option, fragment in (
        (
            FunctionOption(
                code="now",
                title=N_("Now"),
                signature="CURRENT_TIMESTAMP()",
                contexts=["default"],
            ),
            "CURRENT_TIMESTAMP()",
        ),
        (
            FunctionOption(
                code="current_date",
                title=N_("Today"),
                signature="CURRENT_DATE()",
                contexts=["default"],
            ),
            "CURRENT_DATE()",
        ),
        (
            FunctionOption(
                code="current_datetime",
                title=N_("Date and time now"),
                signature="CURRENT_DATETIME()",
                contexts=["default"],
            ),
            "CURRENT_DATETIME()",
        ),
        (
            FunctionOption(
                code="uuid",
                title=N_("Random UUID"),
                signature="GENERATE_UUID()",
                contexts=["default"],
            ),
            "GENERATE_UUID()",
        ),
        (
            FunctionOption(
                code="session_user",
                title=N_("Who writes"),
                signature="SESSION_USER()",
                contexts=["default"],
            ),
            "SESSION_USER()",
        ),
    )
}

_MOMENTS = ["date", "datetime", "timestamp"]
# What a table may be clustered by (BigQuery's list, top-level columns only).
_CLUSTERED = [
    "text",
    "int64",
    "numeric",
    "bignumeric",
    "boolean",
    "date",
    "datetime",
    "timestamp",
    "geography",
]
_CLUSTER = EngineParameter(
    code="cluster", title=N_("Cluster by"), many=True, type_codes=_CLUSTERED
)
_PARTITION = EngineParameter(
    code="partition", title=N_("Partition column"), required=True, type_codes=_MOMENTS
)


@dataclass(frozen=True)
class _Layout:
    option: EngineOption
    # The unit a column is cut by; None when not partitioned by a column.
    unit: Literal["DAY", "HOUR", "MONTH", "YEAR"] | None = None
    by_loading: bool = False

    def worded(self) -> EngineOption:
        option = self.option
        return option.model_copy(
            update={
                "title": say(option.title),
                "description": say(option.description) if option.description else None,
                "parameters": [
                    parameter.model_copy(update={"title": say(parameter.title)})
                    for parameter in option.parameters
                ],
            }
        )


def _layout(
    code: str,
    title: str,
    description: str,
    *,
    unit: Literal["DAY", "HOUR", "MONTH", "YEAR"] | None = None,
    by_loading: bool = False,
) -> _Layout:
    parameters = [_PARTITION, _CLUSTER] if unit is not None else [_CLUSTER]
    return _Layout(
        EngineOption(
            code=code,
            title=title,
            description=description,
            sorted=False,
            parameters=parameters,
        ),
        unit=unit,
        by_loading=by_loading,
    )


# How a table is kept: the designer's engines (D486). The first is the usual.
LAYOUTS: dict[str, _Layout] = {
    item.option.code: item
    for item in (
        _layout(
            "plain",
            N_("Not partitioned"),
            N_("Every query reads the whole of the columns it names"),
        ),
        _layout(
            "by_day",
            N_("Partitioned by day"),
            N_("A query filtering on the column reads only the days it names"),
            unit="DAY",
        ),
        _layout(
            "by_hour",
            N_("Partitioned by hour"),
            N_("For a TIMESTAMP or DATETIME column"),
            unit="HOUR",
        ),
        _layout(
            "by_month",
            N_("Partitioned by month"),
            N_("A query filtering on the column reads only those months"),
            unit="MONTH",
        ),
        _layout(
            "by_year",
            N_("Partitioned by year"),
            N_("A query filtering on the column reads only those years"),
            unit="YEAR",
        ),
        _layout(
            "by_loading_day",
            N_("Partitioned by the day rows were loaded"),
            N_("By _PARTITIONTIME, which BigQuery keeps for every row"),
            by_loading=True,
        ),
    )
}
DEFAULT_LAYOUT = "plain"


class _Problem(Exception):
    def __init__(self, message: str, *, field_name: str | None = None) -> None:
        super().__init__(message)
        self.message = message
        self.field_name = field_name


@dataclass
class _Draft:
    project: str
    dataset: str
    definition: TableDefinition
    columns: dict[str, DesignColumn]
    taken: set[str]
    problems: list[PlanProblem] = field(default_factory=list)
    warnings: list[str] = field(default_factory=list)

    def note(self, problem: _Problem, object_id: str | None) -> None:
        self.problems.append(
            PlanProblem(
                object_id=object_id, field=problem.field_name, message=problem.message
            )
        )

    def refuse(
        self,
        message: str,
        *,
        object_id: str | None = None,
        field_name: str | None = None,
    ) -> None:
        self.problems.append(
            PlanProblem(object_id=object_id, field=field_name, message=message)
        )


def type_sql(chosen: DesignColumnType) -> str:
    known = DESIGN_TYPES.get(chosen.code)
    if known is None:
        raise _Problem(
            say('Unknown column type "{code}"', code=chosen.code), field_name="type"
        )
    takes = known.option.parameters
    title = say(known.option.title)
    if chosen.length is not None and "length" not in takes:
        raise _Problem(say("{title} takes no length", title=title), field_name="type")
    if (
        chosen.precision is not None or chosen.scale is not None
    ) and "precision" not in takes:
        raise _Problem(
            say("{title} takes no precision", title=title), field_name="type"
        )
    if chosen.dimensions > 1:
        raise _Problem(say("BigQuery has no array of arrays"), field_name="type")
    sql = known.base
    if chosen.length is not None:
        sql = f"{sql}({chosen.length})"
    elif chosen.precision is not None or chosen.scale is not None:
        precision = chosen.precision
        scale = chosen.scale or 0
        if precision is None:
            raise _Problem(
                say("{title} needs a precision when it has a scale", title=title),
                field_name="type",
            )
        # BigQuery's bounds: NUMERIC keeps 29 digits before the point and 9
        # after it, BIGNUMERIC 38 and 38.
        whole, fraction = (29, 9) if known.base == "NUMERIC" else (38, 38)
        if (
            scale > fraction
            or precision - scale > whole
            or precision < scale
            or precision < 1
        ):
            raise _Problem(
                say(
                    "{title} keeps at most {whole} digits before the point and {fraction} after it",
                    title=title,
                    whole=whole,
                    fraction=fraction,
                ),
                field_name="type",
            )
        sql = f"{sql}({precision}, {scale})"
    return f"ARRAY<{sql}>" if chosen.dimensions else sql


class BigqueryTableDesign:
    """The three questions a designed table asks of one BigQuery connection."""

    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._session = session
        self._catalog = catalog

    async def _destination(self, node_id: str) -> tuple[SchemaNode | None, str | None]:
        node = (await self._catalog.path_to(node_id))[-1]
        if not isinstance(node, SchemaNode):
            return None, say("A table is created in a dataset")
        return node, None

    async def table_design_options(self, node_id: str) -> TableDesignOptions:
        node, reason = await self._destination(node_id)
        if node is None:
            return TableDesignOptions(supported=False, reason=reason)
        return TableDesignOptions(
            supported=True,
            schema_label=node.name,
            types=worded_titles(item.option for item in DESIGN_TYPES.values()),
            functions=worded_titles(option for option, _ in _FUNCTIONS.values()),
            hypertable=HypertableOffer(offered=False),
            engines=[layout.worded() for layout in LAYOUTS.values()],
            abilities=DesignAbilities(comments=True),
        )

    async def plan_table(self, request: TablePlanRequest) -> TablePlan:
        draft = await self._draft(request.node_id, request.definition)
        statements = _statements(draft)
        if draft.problems:
            return TablePlan(
                revision=request.revision,
                problems=draft.problems,
                warnings=draft.warnings,
            )
        return TablePlan(
            revision=request.revision,
            fingerprint=_fingerprint(request.node_id, statements),
            statements=statements,
            warnings=draft.warnings,
        )

    async def create_table(
        self, node_id: str, definition: TableDefinition, fingerprint: str
    ) -> CatalogNode:
        """Create the reviewed table, composed again rather than taken from the client."""
        plan = await self.plan_table(
            TablePlanRequest(node_id=node_id, definition=definition)
        )
        if plan.problems:
            raise DesignRefused(plan.problems[0])
        if plan.fingerprint != fingerprint:
            raise DesignRefused(
                PlanProblem(
                    kind="conflict",
                    message=say(
                        "The plan changed since it was reviewed; look at it again"
                    ),
                )
            )
        where = named(node_id)
        dataset = where.dataset or ""
        body = await self._session.dataset(where.project, dataset)
        location = str((body or {}).get("location") or "") or None
        for statement in plan.statements:
            try:
                await self._session.change(statement.sql, location)
            except (AdapterError, Gone) as failure:
                message = (
                    failure.message
                    if isinstance(failure, AdapterError)
                    else say("BigQuery no longer has it")
                )
                raise DesignRefused(PlanProblem(message=message)) from None
        return (
            await self._catalog.path_to(
                table_id(where.project, dataset, definition.name)
            )
        )[-1]

    async def _draft(self, node_id: str, definition: TableDefinition) -> _Draft:
        node, reason = await self._destination(node_id)
        if node is None:
            raise ValueError(reason)
        where = named(node_id)
        dataset = where.dataset or ""
        listing = await self._session.tables(where.project, dataset)
        taken = {
            str((item.get("tableReference") or {}).get("tableId") or "").lower()
            for item in listing.items
        }
        return _Draft(
            project=where.project,
            dataset=dataset,
            definition=definition,
            columns={column.id: column for column in definition.columns},
            taken=taken,
        )


_OUTSIDE = {
    "persistence": N_("A BigQuery table is always kept; there is no unlogged one"),
    "partition": N_("BigQuery's partitioning is chosen as how the table is kept"),
    "hypertable": N_("A hypertable is TimescaleDB's, not BigQuery's"),
    "primary_key": N_("BigQuery does not enforce keys, so none is made here"),
}


def _statements(draft: _Draft) -> list[PlannedStatement]:
    definition = draft.definition
    try:
        table_name(definition.name)
    except ValueError as wrong:
        draft.refuse(str(wrong), field_name="name")
    if definition.name.lower() in draft.taken:
        draft.problems.append(
            PlanProblem(
                field="name",
                kind="conflict",
                message=say(
                    'Something called "{name}" is already in that dataset',
                    name=definition.name,
                ),
            )
        )
    for refused, where in (
        (definition.persistence != "permanent", "persistence"),
        (definition.partition is not None, "partition"),
        (definition.hypertable is not None, "hypertable"),
        (definition.primary_key is not None, "primary_key"),
    ):
        if refused:
            draft.refuse(say(_OUTSIDE[where]), field_name=where)
    for unique in definition.unique_constraints:
        draft.refuse(
            say("BigQuery does not enforce keys, so none is made here"),
            object_id=unique.id,
        )
    for foreign in definition.foreign_keys:
        draft.refuse(
            say("BigQuery does not enforce keys, so none is made here"),
            object_id=foreign.id,
        )
    for check in definition.checks:
        draft.refuse(say("BigQuery has no check constraints"), object_id=check.id)
    for index in definition.indexes:
        draft.refuse(
            say(
                "BigQuery has no indexes; clustering is chosen with how the table is kept"
            ),
            object_id=index.id,
        )
    _check_column_names(draft)
    lines = []
    for column in definition.columns:
        try:
            lines.append(_column_line(draft, column))
        except _Problem as problem:
            draft.note(problem, column.id)
    layout = _layout_clauses(draft)
    if draft.problems:
        return []
    statement = (
        f"CREATE TABLE {quoted(draft.project)}.{quoted(draft.dataset)}.{quoted(definition.name)} (\n  "
        + ",\n  ".join(lines)
        + "\n)"
    )
    for clause in layout:
        statement += f"\n{clause}"
    if definition.comment:
        statement += f"\nOPTIONS(description={text_literal(definition.comment)})"
    return [
        PlannedStatement(title=say("Table {name}", name=definition.name), sql=statement)
    ]


def _check_column_names(draft: _Draft) -> None:
    seen: set[str] = set()
    for column in draft.definition.columns:
        try:
            column_name(column.name)
        except ValueError as wrong:
            draft.refuse(str(wrong), object_id=column.id, field_name="name")
        # BigQuery compares column names without case.
        if column.name.lower() in seen:
            draft.refuse(
                say('Two columns cannot both be called "{name}"', name=column.name),
                object_id=column.id,
                field_name="name",
            )
        seen.add(column.name.lower())


def _column_line(draft: _Draft, column: DesignColumn) -> str:
    if column.collation is not None:
        raise _Problem(
            say("A collation is written in the console"), field_name="collation"
        )
    sql = type_sql(column.type)
    line = f"{quoted(column.name)} {sql}"
    match column.generation:
        case LiteralDefault(value=value):
            if column.type.dimensions:
                raise _Problem(
                    say("A default of this type is written in the console"),
                    field_name="generation",
                )
            try:
                line += (
                    f" DEFAULT {literal_of(DESIGN_TYPES[column.type.code].base, value)}"
                )
            except ValueError as wrong:
                raise _Problem(str(wrong), field_name="generation") from None
        case ExpressionDefault(expression=expression):
            line += f" DEFAULT {_default(expression)}"
        case StoredGeneration() | IdentityGeneration():
            raise _Problem(
                say(
                    "BigQuery has no computed or identity columns; a default can be the time or a random UUID"
                ),
                field_name="generation",
            )
        case NoGeneration():
            pass
    if column.not_null:
        if column.type.dimensions:
            draft.warnings.append(
                say(
                    '"{name}" is an array, which BigQuery never holds as NULL: an empty one stands for none',
                    name=column.name,
                )
            )
        else:
            line += " NOT NULL"
    if column.comment:
        line += f" OPTIONS(description={text_literal(column.comment)})"
    return line


def _default(expression: object) -> str:
    """A default BigQuery computes: one of its functions, or a literal."""
    if (
        isinstance(expression, FunctionCall)
        and not expression.arguments
        and expression.function in _FUNCTIONS
    ):
        return _FUNCTIONS[expression.function][1]
    if isinstance(expression, LiteralValue) and expression.value_kind == "null":
        return "NULL"
    raise _Problem(
        say(
            "A BigQuery default is a value or one of the functions offered, such as CURRENT_TIMESTAMP()"
        ),
        field_name="generation",
    )


def _layout_clauses(draft: _Draft) -> list[str]:
    """`PARTITION BY` and `CLUSTER BY` of the chosen layout."""
    asked = draft.definition.engine
    code = asked.code if asked is not None else DEFAULT_LAYOUT
    layout = LAYOUTS.get(code)
    if layout is None:
        draft.refuse(
            say('BigQuery does not offer "{engine}" here', engine=code),
            field_name="engine",
        )
        return []
    given = {
        argument.code: argument.column_ids
        for argument in (asked.arguments if asked else [])
    }
    known = {parameter.code for parameter in layout.option.parameters}
    for unknown in set(given) - known:
        draft.refuse(
            say(
                '{engine} takes nothing called "{parameter}"',
                engine=say(layout.option.title),
                parameter=unknown,
            ),
            field_name="engine",
        )
    clauses: list[str] = []
    if layout.by_loading:
        clauses.append("PARTITION BY _PARTITIONDATE")
    elif layout.unit is not None:
        ids = given.get("partition", [])
        if len(ids) != 1:
            draft.refuse(say("Choose one column to partition by"), field_name="engine")
        else:
            column = draft.columns.get(ids[0])
            if column is None:
                draft.refuse(
                    say("That names a column which is not there"), field_name="engine"
                )
            elif column.type.code not in _MOMENTS or column.type.dimensions:
                draft.refuse(
                    say(
                        '"{name}" is not a DATE, DATETIME or TIMESTAMP column',
                        name=column.name,
                    ),
                    object_id=column.id,
                    field_name="type",
                )
            elif column.type.code == "date" and layout.unit == "HOUR":
                draft.refuse(
                    say("A DATE column has no hours to partition by"),
                    object_id=column.id,
                    field_name="type",
                )
            else:
                clauses.append(
                    f"PARTITION BY {_partition_expression(column, layout.unit)}"
                )
    cluster = given.get("cluster", [])
    if len(cluster) > MAX_CLUSTER:
        draft.refuse(
            say("BigQuery clusters by at most four columns"), field_name="engine"
        )
    elif cluster:
        names = []
        for column_id in cluster:
            column = draft.columns.get(column_id)
            if column is None:
                draft.refuse(
                    say("That names a column which is not there"), field_name="engine"
                )
                continue
            if column.type.code not in _CLUSTERED or column.type.dimensions:
                draft.refuse(
                    say(
                        'BigQuery cannot cluster by "{name}", given its type',
                        name=column.name,
                    ),
                    object_id=column.id,
                    field_name="type",
                )
                continue
            names.append(quoted(column.name))
        if len(set(names)) != len(names):
            draft.refuse(
                say("A column may appear in a key only once"), field_name="engine"
            )
        elif names:
            clauses.append("CLUSTER BY " + ", ".join(names))
    return clauses


def _partition_expression(column: DesignColumn, unit: str) -> str:
    name = quoted(column.name)
    if column.type.code == "date":
        return name if unit == "DAY" else f"DATE_TRUNC({name}, {unit})"
    if column.type.code == "timestamp":
        return f"TIMESTAMP_TRUNC({name}, {unit})"
    return f"DATETIME_TRUNC({name}, {unit})"


def _fingerprint(node_id: str, statements: Sequence[PlannedStatement]) -> str:
    body = json.dumps(
        {"node": node_id, "statements": [item.sql for item in statements]},
        separators=(",", ":"),
        ensure_ascii=False,
    )
    return hashlib.sha256(body.encode("utf-8")).hexdigest()
