"""Following a row's references in either direction (D530).

A foreign key is one; so is an interleaved table's parent, whose key is the
first columns of the child's key by name (Spanner's rule), and which is
offered as `INTERLEAVE IN PARENT` from the child and as an arriving
reference from the parent to its children.
"""

from dataclasses import dataclass

from app.adapters.catalog import CatalogNode
from app.adapters.fetch import FetchReference, Filter, ScalarFilter
from app.adapters.protocol import NodeNotFound
from app.adapters.references import (
    ArrivingReference,
    FollowReferenceRequest,
    NoReferencedRows,
    ReferencedRows,
    ReferenceTarget,
)
from app.adapters.spanner.catalog import SpannerCatalog
from app.adapters.spanner.ids import table_id
from app.adapters.spanner.inspection import TableFacts, relation_rows
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.session import SpannerSession
from app.adapters.spanner.shape import columns_of
from app.core.translation import say

# The name of an interleaved table's reference to its parent.
PARENT = "INTERLEAVE IN PARENT"
MAX_ARRIVING = 50


@dataclass(frozen=True)
class _Link:
    name: str
    columns: list[str]
    target_node_id: str
    target_title: str
    target_columns: list[str]


def outgoing(facts: TableFacts) -> list[_Link]:
    links = [
        _Link(
            name=key.name,
            columns=key.columns,
            target_node_id=table_id(facts.instance, facts.database, key.target_schema, key.target_table),
            target_title=facts.dialect.table_name(key.target_schema, key.target_table),
            target_columns=key.target_columns,
        )
        for key in facts.foreign_keys
    ]
    return links


def fetch_references(facts: TableFacts, parent_key: list[str] | None) -> list[FetchReference]:
    found = [FetchReference(name=link.name, columns=link.columns, target_title=link.target_title) for link in outgoing(facts)]
    if facts.row.parent is not None and parent_key:
        found.append(FetchReference(name=PARENT, columns=parent_key, target_title=facts.row.parent))
    return found


class SpannerReferences:
    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._session = session
        self._catalog = catalog
        self._relation = relation

    async def parent_key(self, facts: TableFacts) -> list[str] | None:
        """The parent's key columns, which lead the child's key."""
        if facts.row.parent is None:
            return None
        parent = await self._relation.facts(table_id(facts.instance, facts.database, facts.schema, facts.row.parent))
        return list(parent.key)

    async def _arriving(self, node_id: str) -> list[_Link]:
        """Interleaved children first, then foreign keys of other tables landing here.

        A foreign key is read off each table, as its relation model reads it.
        """
        facts = await self._relation.facts(node_id)
        rows = [row for row in await relation_rows(self._session, facts.instance, facts.database) if not row.is_view]
        found: list[_Link] = []
        for row in rows:
            if row.schema == facts.schema and row.parent == facts.name:
                child = table_id(facts.instance, facts.database, row.schema, row.name)
                found.append(
                    _Link(
                        name=f"{PARENT}@{child}",
                        columns=list(facts.key),
                        target_node_id=child,
                        target_title=facts.dialect.table_name(row.schema, row.name),
                        target_columns=list(facts.key),
                    )
                )
        for row in rows:
            if len(found) >= MAX_ARRIVING:
                break
            other_id = table_id(facts.instance, facts.database, row.schema, row.name)
            other = facts if other_id == node_id else await self._relation.facts(other_id)
            for key in other.foreign_keys:
                if key.target_schema == facts.schema and key.target_table == facts.name:
                    found.append(
                        _Link(
                            name=f"{key.name}@{other_id}",
                            columns=key.target_columns,
                            target_node_id=other_id,
                            target_title=facts.dialect.table_name(row.schema, row.name),
                            target_columns=key.columns,
                        )
                    )
        return found[:MAX_ARRIVING]

    async def arriving_references(self, node_id: str) -> list[ArrivingReference]:
        return [
            ArrivingReference(name=link.name, columns=link.columns, source_title=link.target_title)
            for link in await self._arriving(node_id)
        ]

    async def follow_reference(self, request: FollowReferenceRequest) -> ReferenceTarget:
        if request.direction == "incoming":
            link = next((one for one in await self._arriving(request.node_id) if one.name == request.reference), None)
            if link is None:
                raise ValueError(say('Nothing named "{name}" points at this relation', name=request.reference))
            return await self._rows(request, link)
        facts = await self._relation.facts(request.node_id)
        if request.reference == PARENT and facts.row.parent is not None:
            key = await self.parent_key(facts) or []
            link = _Link(
                name=PARENT,
                columns=key,
                target_node_id=table_id(facts.instance, facts.database, facts.schema, facts.row.parent),
                target_title=facts.row.parent,
                target_columns=key,
            )
            return await self._rows(request, link)
        link = next((one for one in outgoing(facts) if one.name == request.reference), None)
        if link is None:
            raise ValueError(say('Relation has no reference "{name}"', name=request.reference))
        return await self._rows(request, link)

    async def _rows(self, request: FollowReferenceRequest, link: _Link) -> ReferenceTarget:
        supplied = {value.column: value.value for value in request.values}
        if len(supplied) != len(request.values):
            raise ValueError(say("A reference column may be supplied only once"))
        if set(supplied) != set(link.columns):
            raise ValueError(
                say('Reference "{reference}" is over {columns}', reference=request.reference, columns=", ".join(link.columns))
            )
        present = {name: value for name, value in supplied.items() if value is not None}
        if len(present) != len(supplied):
            return NoReferencedRows(reason=say("This row has no value for that reference"))
        target = await self._target(link.target_node_id)
        facts = await self._relation.facts(target.id)
        columns = {column.name: column for column in columns_of(facts)}
        filters: list[Filter] = []
        for here, there in zip(link.columns, link.target_columns, strict=True):
            column = columns.get(there)
            if column is None:
                raise NodeNotFound(target.id)
            if "eq" not in column.filter_operators:
                return NoReferencedRows(
                    reason=say(
                        'This source cannot look up "{column}" values of type {type}',
                        column=column.name,
                        type=column.type.sql,
                    )
                )
            filters.append(ScalarFilter(column=there, op="eq", value=present[here]))
        return ReferencedRows(node=target, filters=filters)

    async def _target(self, node_id: str) -> CatalogNode:
        node = (await self._catalog.path_to(node_id))[-1]
        if node.kind not in ("table", "view"):
            raise NodeNotFound(node_id)
        return node
