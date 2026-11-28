"""One table described from one `tables.get` (D481).

The answer is the relation model, the summary and the DDL. Nothing here is
changed yet: structure is a later slice, and the grid never edits a row.
"""

from dataclasses import dataclass
from datetime import UTC, datetime
from typing import Any

from app.adapters.bigquery.catalog import DDL_REPRESENTATION, TABLE_REPRESENTATION
from app.adapters.bigquery.ids import named
from app.adapters.bigquery.session import BigquerySession
from app.adapters.bigquery.types import base_type, column_type, quoted, sql_of
from app.adapters.content import ContentRequest, ContentResult, SqlContent
from app.adapters.protocol import NodeNotFound
from app.adapters.relation import Column, RelationKind, RelationModel
from app.adapters.summary import NodeSummary, RelationContents
from app.adapters.words import worded_titles
from app.core.translation import say

_KINDS: dict[str, RelationKind] = {
    "TABLE": "table",
    "SNAPSHOT": "table",
    "CLONE": "table",
    "EXTERNAL": "foreign_table",
    "VIEW": "view",
    "MATERIALIZED_VIEW": "materialized_view",
}

# Read only until structure changes are written.
_READ_ONLY = "BigQuery's structure is changed from the console here, for now"


@dataclass(frozen=True)
class TableFacts:
    project: str
    dataset: str
    name: str
    body: dict[str, Any]

    @property
    def type(self) -> str:
        return str(self.body.get("type") or "TABLE")

    @property
    def fields(self) -> list[dict[str, Any]]:
        fields = (self.body.get("schema") or {}).get("fields") or []
        return [field for field in fields if isinstance(field, dict)]

    @property
    def listable(self) -> bool:
        """Whether `tabledata.list` serves it: a table and a snapshot, not a
        view or a materialized view (checked)."""
        return self.type in ("TABLE", "SNAPSHOT", "CLONE")

    @property
    def partition_column(self) -> str | None:
        timed = self.body.get("timePartitioning") or {}
        ranged = self.body.get("rangePartitioning") or {}
        return str(timed.get("field") or ranged.get("field") or "") or None

    @property
    def requires_partition_filter(self) -> bool:
        return self.body.get("requirePartitionFilter") is True or (
            (self.body.get("timePartitioning") or {}).get("requirePartitionFilter") is True
        )

    def partitioned_by(self) -> str | None:
        timed = self.body.get("timePartitioning")
        if isinstance(timed, dict):
            field = timed.get("field")
            unit = str(timed.get("type") or "DAY")
            return f"{field} ({unit})" if field else f"_PARTITIONTIME ({unit})"
        ranged = self.body.get("rangePartitioning")
        if isinstance(ranged, dict):
            bounds = ranged.get("range") or {}
            return (
                f"RANGE_BUCKET({ranged.get('field')}, "
                f"GENERATE_ARRAY({bounds.get('start')}, {bounds.get('end')}, {bounds.get('interval')}))"
            )
        return None

    def number(self, key: str) -> int | None:
        value = self.body.get(key)
        return None if value is None else int(value)

    def moment(self, key: str) -> datetime | None:
        value = self.body.get(key)
        return None if value is None else datetime.fromtimestamp(int(value) / 1000, UTC)

    @property
    def path(self) -> str:
        return f"{quoted(self.project)}.{quoted(self.dataset)}.{quoted(self.name)}"


def model_of(node_id: str, facts: TableFacts) -> RelationModel:
    return RelationModel(
        node_id=node_id,
        schema_name=facts.dataset,
        name=facts.name,
        kind=_KINDS.get(facts.type, "table"),
        comment=facts.body.get("description") or None,
        row_estimate=facts.number("numRows"),
        size_bytes=facts.number("numBytes"),
        columns=[
            Column(
                position=index + 1,
                name=str(field.get("name")),
                type=column_type(field),
                nullable=str(field.get("mode") or "NULLABLE").upper() == "NULLABLE",
                comment=field.get("description") or None,
                default=field.get("defaultValueExpression") or None,
            )
            for index, field in enumerate(facts.fields)
        ],
        column_changes_reason=say(_READ_ONLY),
        index_changes_reason=say("BigQuery has no indexes to change here"),
        constraint_changes_reason=say("BigQuery's keys are not enforced, and are not made here"),
    )


def _option_text(value: str) -> str:
    return '"' + value.replace("\\", "\\\\").replace('"', '\\"') + '"'


def _partition_clause(facts: TableFacts) -> str | None:
    timed = facts.body.get("timePartitioning")
    if isinstance(timed, dict):
        unit = str(timed.get("type") or "DAY")
        field = timed.get("field")
        if not field:
            return "_PARTITIONDATE" if unit == "DAY" else f"TIMESTAMP_TRUNC(_PARTITIONTIME, {unit})"
        kind = next((base_type(one) for one in facts.fields if one.get("name") == field), "DATE")
        if kind == "DATE":
            return quoted(str(field)) if unit == "DAY" else f"DATE_TRUNC({quoted(str(field))}, {unit})"
        return f"{kind}_TRUNC({quoted(str(field))}, {unit})"
    ranged = facts.body.get("rangePartitioning")
    if isinstance(ranged, dict):
        bounds = ranged.get("range") or {}
        return (
            f"RANGE_BUCKET({quoted(str(ranged.get('field')))}, "
            f"GENERATE_ARRAY({bounds.get('start')}, {bounds.get('end')}, {bounds.get('interval')}))"
        )
    return None


def ddl_of(facts: TableFacts) -> str:
    """The table's DDL generated from `tables.get`, as `bq show` would."""
    if facts.type == "VIEW":
        query = str((facts.body.get("view") or {}).get("query") or "")
        return f"CREATE VIEW {facts.path}\nAS {query};"
    if facts.type == "MATERIALIZED_VIEW":
        query = str((facts.body.get("materializedView") or {}).get("query") or "")
        return f"CREATE MATERIALIZED VIEW {facts.path}\nAS {query};"
    lines = []
    for field in facts.fields:
        line = f"  {quoted(str(field.get('name')))} {sql_of(field)}"
        if str(field.get("mode") or "").upper() == "REQUIRED":
            line += " NOT NULL"
        if field.get("defaultValueExpression"):
            line += f" DEFAULT {field['defaultValueExpression']}"
        if field.get("description"):
            line += f" OPTIONS(description={_option_text(str(field['description']))})"
        lines.append(line)
    words = {"SNAPSHOT": "CREATE SNAPSHOT TABLE", "EXTERNAL": "CREATE EXTERNAL TABLE"}
    text = f"{words.get(facts.type, 'CREATE TABLE')} {facts.path}\n(\n" + ",\n".join(lines) + "\n)"
    partition = _partition_clause(facts)
    if partition:
        text += f"\nPARTITION BY {partition}"
    clustering = (facts.body.get("clustering") or {}).get("fields") or []
    if clustering:
        text += "\nCLUSTER BY " + ", ".join(quoted(str(name)) for name in clustering)
    options = []
    if facts.body.get("description"):
        options.append(f"description={_option_text(str(facts.body['description']))}")
    if facts.requires_partition_filter:
        options.append("require_partition_filter=TRUE")
    labels = facts.body.get("labels") or {}
    if labels:
        pairs = ", ".join(f"({_option_text(key)}, {_option_text(str(value))})" for key, value in labels.items())
        options.append(f"labels=[{pairs}]")
    if facts.body.get("expirationTime"):
        moment = facts.moment("expirationTime")
        if moment is not None:
            options.append(f'expiration_timestamp=TIMESTAMP "{moment.isoformat()}"')
    if options:
        text += "\nOPTIONS(\n  " + ",\n  ".join(options) + "\n)"
    return text + ";"


class BigqueryRelation:
    def __init__(self, session: BigquerySession) -> None:
        self._session = session

    async def facts(self, node_id: str) -> TableFacts:
        where = named(node_id)
        if where.dataset is None or where.table is None:
            raise ValueError(say('"{node_id}" is not a table: expected project.dataset.table', node_id=node_id))
        body = await self._session.table(where.project, where.dataset, where.table)
        if body is None:
            raise NodeNotFound(node_id)
        return TableFacts(where.project, where.dataset, where.table, body)

    async def relation_model(self, node_id: str) -> RelationModel:
        return model_of(node_id, await self.facts(node_id))

    async def relation_models_for_nodes(self, node_ids: list[str]) -> list[RelationModel]:
        """One `tables.get` each; an id that names no table is left out."""
        models = []
        for node_id in node_ids:
            try:
                models.append(await self.relation_model(node_id))
            except (NodeNotFound, ValueError):
                continue
        return models

    async def node_summary(self, node_id: str) -> NodeSummary:
        facts = await self.facts(node_id)
        model = model_of(node_id, facts)
        return NodeSummary(
            node_id=node_id,
            name=facts.name,
            kind="view" if facts.type in ("VIEW", "MATERIALIZED_VIEW") else "table",
            representations=worded_titles([TABLE_REPRESENTATION, DDL_REPRESENTATION]),
            size_bytes=model.size_bytes,
            created_at=facts.moment("creationTime"),
            modified_at=facts.moment("lastModifiedTime"),
            contents=RelationContents(
                relation_kind=model.kind,
                schema_name=facts.dataset,
                comment=model.comment,
                columns=len(model.columns),
                indexes=0,
                constraints=0,
                row_estimate=model.row_estimate,
                partitioned_by=facts.partitioned_by(),
            ),
        )

    async def read_content(self, request: ContentRequest) -> ContentResult:
        if request.representation != "sql":
            raise ValueError(
                say(
                    'This BigQuery source does not offer the "{representation}" content representation',
                    representation=request.representation,
                )
            )
        return SqlContent(
            text=ddl_of(await self.facts(request.node_id)),
            notice=say("Generated from what BigQuery says about the table, as bq show would write it."),
        )
