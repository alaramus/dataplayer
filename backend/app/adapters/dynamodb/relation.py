"""A DynamoDB table described in the adapter-neutral model (D511, D512).

The key is the primary key; each secondary index is an index named by its
kind. A table states no other attribute: the rest are the sample's, and a
column cannot be added or dropped, since an item holds what it was given.
"""

from app.adapters.dynamodb.reports import in_section
from app.adapters.dynamodb.tables import DynamodbTables, SecondaryIndex, TableFacts
from app.adapters.dynamodb.values import column_type
from app.adapters.protocol import NodeNotFound
from app.adapters.relation import Column, Index, PrimaryKey, RelationModel
from app.core.translation import say


def _index(index: SecondaryIndex) -> Index:
    keys = ", ".join(f"{part.name} {'HASH' if part is index.partition else 'RANGE'}" for part in index.keys)
    projected = f" ({', '.join(index.projected)})" if index.projected else ""
    return Index(
        name=index.name,
        method="global" if index.kind == "global" else "local",
        valid=index.status in (None, "ACTIVE"),
        columns=[part.name for part in index.keys],
        definition=f"{index.kind.upper()} INDEX {index.name} ({keys}) PROJECTION {index.projection}{projected}",
    )


def model_of(node_id: str, facts: TableFacts) -> RelationModel:
    keys = facts.key_names
    return RelationModel(
        node_id=node_id,
        name=facts.name,
        kind="table",
        persistence="permanent",
        row_estimate=facts.item_count,
        size_bytes=facts.size_bytes,
        columns=[
            Column(
                position=position,
                name=sampled.name,
                type=column_type(sampled.tag),
                nullable=sampled.name not in keys and (not sampled.everywhere or sampled.tag is None),
            )
            for position, sampled in enumerate(facts.fields, start=1)
        ],
        constraints=[PrimaryKey(name="key", columns=list(keys))],
        indexes=[_index(index) for index in facts.indexes],
        column_changes_reason=say("A DynamoDB item holds the attributes it was given; there are no columns to change"),
        index_changes_reason=say("Global indexes are made and dropped from the table's actions"),
        constraint_changes_reason=say("DynamoDB has no constraints but the key"),
    )


class DynamodbRelation:
    def __init__(self, tables: DynamodbTables) -> None:
        self._tables = tables

    async def facts(self, node_id: str, *, sample: bool = True) -> TableFacts:
        if in_section(node_id):
            raise ValueError(say('"{node_id}" is a report, not a table', node_id=node_id))
        facts = await self._tables.facts(node_id, sample=sample)
        if facts is None:
            raise NodeNotFound(node_id)
        return facts

    async def relation_model(self, node_id: str) -> RelationModel:
        return model_of(node_id, await self.facts(node_id))

    async def relation_models_for_nodes(self, node_ids: list[str]) -> list[RelationModel]:
        models: list[RelationModel] = []
        for node_id in node_ids:
            if in_section(node_id):
                continue
            facts = await self._tables.facts(node_id)
            if facts is not None:
                models.append(model_of(node_id, facts))
        return models
