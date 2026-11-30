"""A table's definition, as DescribeTable answers it, and its summary (D511).

DynamoDB has no DDL. What answers "what is this, really" is DescribeTable's
answer with DescribeTimeToLive's beside it, as the JSON they are.
"""

import json
from datetime import datetime
from typing import Any

from app.adapters import jsontext
from app.adapters.content import ContentRequest, ContentResult, JsonContent, json_tree
from app.adapters.dynamodb.catalog import REPRESENTATIONS
from app.adapters.dynamodb.relation import DynamodbRelation, model_of
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.summary import NodeSummary, RelationContents
from app.adapters.words import worded_titles
from app.core.translation import say


def _plain(value: Any) -> Any:
    if isinstance(value, datetime):
        return value.isoformat()
    return str(value)


class DynamodbContent:
    def __init__(self, session: DynamodbSession, relation: DynamodbRelation) -> None:
        self._session = session
        self._relation = relation

    async def read_content(self, request: ContentRequest) -> ContentResult:
        if request.representation != "tree":
            raise ValueError(
                say(
                    'This DynamoDB source does not offer the "{representation}" content representation',
                    representation=request.representation,
                )
            )
        facts = await self._relation.facts(request.node_id, sample=False)
        definition = {
            "Table": dict(facts.description),
            "TimeToLive": {"AttributeName": facts.ttl_attribute, "TimeToLiveStatus": facts.ttl_status},
        }
        text = json.dumps(definition, default=_plain, ensure_ascii=False)
        return JsonContent(value=json_tree(jsontext.load(text)))

    async def node_summary(self, node_id: str) -> NodeSummary:
        facts = await self._relation.facts(node_id)
        model = model_of(node_id, facts)
        return NodeSummary(
            node_id=node_id,
            name=facts.name,
            kind="table",
            representations=worded_titles(REPRESENTATIONS),
            size_bytes=facts.size_bytes,
            created_at=facts.created_at,
            contents=RelationContents(
                relation_kind="table",
                schema_name=await self._session.region(),
                persistence="permanent",
                columns=len(model.columns),
                indexes=len(model.indexes),
                constraints=len(model.constraints),
                row_estimate=facts.item_count,
            ),
        )
