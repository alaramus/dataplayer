"""What a Spanner source can be asked to do from its catalog (D9, D532).

Spanner keeps every structure change at once and no change of structure can be
rolled back, so nothing here is rehearsed.
"""

from typing import Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict, Field

from app.adapters.actions import (
    Action,
    ActionRefused,
    ActionResult,
    ActionSet,
    ActionType,
    ActsOn,
    JsonAction,
)
from app.adapters.catalog import NodeKind
from app.adapters.spanner.catalog import SpannerCatalog
from app.adapters.spanner.design import SpannerTableDesign
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.session import SpannerSession
from app.adapters.table_design import DesignRefused, TableDefinition
from app.core.access import Access
from app.core.translation import N_, say


class CreateTableParams(BaseModel):
    # The designer is registered against this workflow, as PostgreSQL's is.
    model_config = ConfigDict(extra="forbid", json_schema_extra={"x-ui-workflow": "table-designer"})

    definition: TableDefinition
    fingerprint: str = Field(min_length=1, max_length=64)


class CreateTable(JsonAction[CreateTableParams]):
    """Design a table, review its statements, then create it (D117, D532)."""

    name: ClassVar[str] = "create_table"
    title: ClassVar[str] = N_("Create table")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"schema"})
    acts_on: ClassVar[ActsOn] = "destination"
    requires: ClassVar[Access] = "structure"
    params_model = CreateTableParams

    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._design = SpannerTableDesign(session, catalog, relation)

    async def run(self, node_id: str | None, params: CreateTableParams) -> ActionResult:
        if node_id is None:
            raise ActionRefused("not_applicable", say("Choose a database or a schema to create it in"))
        try:
            node = await self._design.create_table(node_id, params.definition, params.fingerprint)
        except DesignRefused as refused:
            raise ActionRefused(
                "conflict" if refused.problem.kind == "conflict" else "not_applicable", refused.problem.message
            ) from None
        return ActionResult(
            message=say("{name} created", name=params.definition.name),
            reload_node_ids=[node_id],
            created_node_id=node.id,
        )


class SpannerActionType(ActionType, Protocol):
    def __call__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> Action[Any]: ...


SPANNER_ACTION_TYPES: tuple[SpannerActionType, ...] = (CreateTable,)


class SpannerActions:
    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._catalog = catalog
        self._actions = ActionSet([action_type(session, catalog, relation) for action_type in SPANNER_ACTION_TYPES])

    def action(self, name: str) -> Action[Any]:
        return self._actions.get(name)

    async def all_actions(self) -> list[Action[Any]]:
        return list(self._actions)

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        if node_id is None:
            return []
        node = (await self._catalog.path_to(node_id))[-1]
        return self._actions.for_kind(node.kind)
