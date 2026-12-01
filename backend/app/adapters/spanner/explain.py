"""Explain and what the editor may complete to, in the console's database (D531).

Explain is `executeSql` with `queryMode: PLAN`: Spanner plans the statement
and returns its plan's nodes without running it. A DML statement is planned
in a read-write transaction that is rolled back. The plan is a list of nodes
linked by index (node 0 without its index, checked); the relational ones are
the tree, a scalar child is an expression said in its parent's details.
"""

from typing import Any

from app.adapters.query import (
    ColumnSummary,
    ExplainNode,
    ExplainRequest,
    ExplainResult,
    QueryMetadata,
    QueryMetadataRequest,
    RelationSummary,
)
from app.adapters.spanner.inspection import params_of, relation_rows, schema_names
from app.adapters.spanner.query import bound, console_database
from app.adapters.spanner.session import SpannerSession, Transaction, result_of
from app.adapters.spanner.statements import prepare
from app.core.translation import say

MAX_RELATIONS = 2000


def _node(nodes: dict[int, dict[str, Any]], index: int, place: str, seen: set[int]) -> ExplainNode:
    seen.add(index)
    node = nodes.get(index) or {}
    details = {str(key): str(value) for key, value in (node.get("metadata") or {}).items()}
    children: list[ExplainNode] = []
    for number, link in enumerate(node.get("childLinks") or []):
        child_index = int(link.get("childIndex") or 0)
        child = nodes.get(child_index) or {}
        if child.get("kind") == "SCALAR":
            label = str(link.get("type") or link.get("variable") or f"expression {number}")
            details[label] = str((child.get("shortRepresentation") or {}).get("description") or child.get("displayName") or "")
            continue
        if child_index in seen:
            continue
        children.append(_node(nodes, child_index, f"{place}.{len(children)}", seen))
    name = str(node.get("displayName") or node.get("kind") or "")
    relation = details.get("table_name") or details.get("scan_target")
    return ExplainNode(
        id=place,
        kind=name,
        label=name if relation is None else f"{name} ({relation})",
        relation=relation,
        details=details,
        children=children,
    )


def plan_tree(plan: dict[str, Any]) -> ExplainNode:
    nodes = {int(node.get("index") or 0): node for node in plan.get("planNodes") or [] if isinstance(node, dict)}
    return _node(nodes, 0, "0", set())


def _raw(node: ExplainNode, depth: int = 0) -> list[str]:
    lines = ["  " * depth + node.label]
    for child in node.children:
        lines.extend(_raw(child, depth + 1))
    return lines


class SpannerExplain:
    def __init__(self, session: SpannerSession) -> None:
        self._session = session

    async def explain(self, request: ExplainRequest) -> ExplainResult:
        script = prepare(request.text)
        if len(script.statements) != 1:
            raise ValueError(say("Explain takes one statement"))
        statement = script.statements[0]
        if statement.kind not in ("read", "dml"):
            raise ValueError(say("Spanner plans a query or a DML statement, not this one"))
        target = await console_database(self._session)
        text, values = bound(statement, request.parameters, target.dialect)
        if statement.kind == "read":
            body: dict[str, Any] = {
                "sql": text,
                "queryMode": "PLAN",
                "transaction": {"singleUse": {"readOnly": {"strong": True}}},
            }
            if values:
                body["params"] = values
            answer = result_of(await self._session.on_session(target.instance, target.database, "executeSql", body))
        else:
            transaction = Transaction(self._session, target.instance, target.database)
            try:
                answer = await transaction.execute(text, untyped=values, query_mode="PLAN")
            finally:
                await transaction.rollback()
        tree = plan_tree(answer.plan or {})
        return ExplainResult(plan=tree, raw="\n".join(_raw(tree)))

    async def metadata(self, request: QueryMetadataRequest) -> QueryMetadata:
        """The console database's schemas, its relations, and the columns asked for."""
        target = await console_database(self._session)
        schemas = await schema_names(self._session, target.instance, target.database)
        rows = await relation_rows(self._session, target.instance, target.database)
        default = target.dialect.default_schema
        relations = [
            RelationSummary(schema_name=row.schema, name=row.name, kind="view" if row.is_view else "table")
            for row in rows[:MAX_RELATIONS]
        ]
        columns: dict[str, list[ColumnSummary]] = {}
        for asked in request.relations:
            schema, _, name = asked.rpartition(".")
            schema = schema or default
            match = next((row for row in rows if row.schema == schema and row.name.lower() == name.lower()), None)
            if match is None:
                continue
            places, params = params_of(target.dialect, match.schema, match.name)
            found = await self._session.query(
                target.instance,
                target.database,
                "SELECT column_name, spanner_type FROM information_schema.columns "  # noqa: S608 - fixed text
                f"WHERE table_schema = {places[0]} AND table_name = {places[1]} ORDER BY ordinal_position",
                params,
            )
            columns[asked] = [ColumnSummary(name=str(row[0]), type_sql=str(row[1] or "")) for row in found.rows]
        return QueryMetadata(
            schemas=[name for name in schemas if name != default],
            relations=relations,
            columns=columns,
            truncated=len(rows) > MAX_RELATIONS,
        )
