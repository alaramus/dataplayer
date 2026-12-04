"""Tables, global indexes and TTL made and dropped from the catalog (D9, D515).

Each action's preview shows the request it would send, as JSON, before it is
sent: DynamoDB has no dry run, and the request is the whole of what happens.
A global index and a new table are built by AWS after the answer, so the
result says so. Dropping a table needs its name typed and is refused while
deletion protection is on.
"""

import json
import re
from collections.abc import Mapping
from typing import Any, ClassVar, Literal, Protocol, Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.adapters.actions import (
    Action,
    ActionPreview,
    ActionRefused,
    ActionResult,
    ActionSet,
    ActionType,
    ActsOn,
    JsonAction,
)
from app.adapters.aws_api import Refused
from app.adapters.catalog import NodeKind
from app.adapters.dynamodb.files import DescribeModel, LoadCsv
from app.adapters.dynamodb.reports import in_section
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.tables import DynamodbTables, TableFacts
from app.core.access import Access
from app.core.translation import N_, say

KeyType = Literal["S", "N", "B"]
Capacity = Literal["PAY_PER_REQUEST", "PROVISIONED"]
Projection = Literal["ALL", "KEYS_ONLY"]
TableClass = Literal["STANDARD", "STANDARD_INFREQUENT_ACCESS"]
_NAME = r"^[A-Za-z0-9_.-]{3,255}$"
_IN_USE = "ResourceInUseException"


def _name_field(title: str) -> Any:
    return Field(title=title, pattern=_NAME, json_schema_extra={"x-ui-purpose": "node-name"})


def _attribute(value: str) -> str:
    if not 1 <= len(value.encode()) <= 255:
        raise ValueError(say("An attribute name is 1 to 255 bytes"))
    return value


class _KeyParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    partition_key: str = Field(title=N_("Partition key"))
    partition_type: KeyType = Field(default="S", title=N_("Partition key type"))
    sort_key: str = Field(default="", title=N_("Sort key"), description=N_("Empty for none"))
    sort_type: KeyType = Field(default="S", title=N_("Sort key type"))

    @field_validator("partition_key")
    @classmethod
    def _partition(cls, value: str) -> str:
        return _attribute(value)

    @field_validator("sort_key")
    @classmethod
    def _sort(cls, value: str) -> str:
        return value if value == "" else _attribute(value)

    @model_validator(mode="after")
    def _distinct(self) -> Self:
        if self.sort_key == self.partition_key:
            raise ValueError(say("The sort key is another attribute than the partition key"))
        return self

    def key_schema(self) -> list[dict[str, str]]:
        keys = [{"AttributeName": self.partition_key, "KeyType": "HASH"}]
        if self.sort_key:
            keys.append({"AttributeName": self.sort_key, "KeyType": "RANGE"})
        return keys

    def definitions(self) -> list[dict[str, str]]:
        found = [{"AttributeName": self.partition_key, "AttributeType": self.partition_type}]
        if self.sort_key:
            found.append({"AttributeName": self.sort_key, "AttributeType": self.sort_type})
        return found


class CreateTableParams(_KeyParams):
    name: str = _name_field(N_("Name"))
    capacity: Capacity = Field(default="PAY_PER_REQUEST", title=N_("Capacity mode"))
    read_units: int = Field(default=5, ge=1, le=40_000, title=N_("Read capacity units"))
    write_units: int = Field(default=5, ge=1, le=40_000, title=N_("Write capacity units"))
    # A local index exists only from a table's creation (D524).
    local_index: str = Field(
        default="",
        title=N_("Local index"),
        description=N_("Empty for none; the table needs a sort key"),
    )
    local_sort_key: str = Field(default="", title=N_("Local index sort key"))
    local_sort_type: KeyType = Field(default="S", title=N_("Local index sort key type"))
    local_projection: Projection = Field(default="ALL", title=N_("Local index projection"))
    table_class: TableClass = Field(
        default="STANDARD",
        title=N_("Table class"),
        json_schema_extra={
            "x-ui-choices": [
                {"value": "STANDARD", "label": N_("Standard")},
                {"value": "STANDARD_INFREQUENT_ACCESS", "label": N_("Standard-Infrequent Access")},
            ]
        },
    )
    deletion_protection: bool = Field(default=False, title=N_("Deletion protection"))

    @field_validator("local_index")
    @classmethod
    def _index_name(cls, value: str) -> str:
        if value and not re.fullmatch(_NAME, value):
            raise ValueError(say("An index name is 3 to 255 letters, digits, _, - and ."))
        return value

    @model_validator(mode="after")
    def _local(self) -> Self:
        if not self.local_index:
            return self
        if not self.sort_key:
            raise ValueError(say("A local index needs the table to have a sort key"))
        _attribute(self.local_sort_key)
        if self.local_sort_key in (self.partition_key, self.sort_key):
            raise ValueError(say("The local index sorts by another attribute than the table's key"))
        return self

    def request(self) -> dict[str, Any]:
        definitions = self.definitions()
        made: dict[str, Any] = {
            "TableName": self.name,
            "KeySchema": self.key_schema(),
            "AttributeDefinitions": definitions,
            "BillingMode": self.capacity,
        }
        if self.capacity == "PROVISIONED":
            made["ProvisionedThroughput"] = {"ReadCapacityUnits": self.read_units, "WriteCapacityUnits": self.write_units}
        if self.local_index:
            definitions.append({"AttributeName": self.local_sort_key, "AttributeType": self.local_sort_type})
            made["LocalSecondaryIndexes"] = [
                {
                    "IndexName": self.local_index,
                    "KeySchema": [
                        {"AttributeName": self.partition_key, "KeyType": "HASH"},
                        {"AttributeName": self.local_sort_key, "KeyType": "RANGE"},
                    ],
                    "Projection": {"ProjectionType": self.local_projection},
                }
            ]
        if self.table_class != "STANDARD":
            made["TableClass"] = self.table_class
        if self.deletion_protection:
            made["DeletionProtectionEnabled"] = True
        return made


def _shown(request: Mapping[str, Any]) -> list[str]:
    return [json.dumps(request, indent=2, ensure_ascii=False)]


async def _table(tables: DynamodbTables, node_id: str | None) -> TableFacts:
    if node_id is None or in_section(node_id):
        raise ActionRefused("not_applicable", say("Choose a table"))
    facts = await tables.facts(node_id, sample=False)
    if facts is None:
        raise ActionRefused("not_applicable", say("There is no such table in this region"))
    return facts


class _DynamodbAction[P: BaseModel](JsonAction[P]):
    def __init__(self, session: DynamodbSession, tables: DynamodbTables) -> None:
        self._session = session
        self._tables = tables

    async def _send(self, operation: str, request: Mapping[str, Any], busy: str) -> None:
        try:
            await self._session.call(operation, request, passing=(_IN_USE,))
        except Refused:
            raise ActionRefused("conflict", busy) from None


class CreateTable(_DynamodbAction[CreateTableParams]):
    name: ClassVar[str] = "create_table"
    title: ClassVar[str] = N_("New table")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset()
    acts_on: ClassVar[ActsOn] = "level"
    requires: ClassVar[Access] = "structure"
    params_model = CreateTableParams

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        params = self._validated(raw)
        return ActionPreview(summary=say("CreateTable will be sent as:"), items=_shown(params.request()))

    async def run(self, node_id: str | None, params: CreateTableParams) -> ActionResult:
        if node_id is not None:
            raise ActionRefused("not_applicable", say("Tables are made at the top of the connection"))
        await self._send(
            "create_table", params.request(), say('A table named "{name}" is already there', name=params.name)
        )
        self._tables.forget(params.name)
        return ActionResult(
            message=say("Table {name} is being made", name=params.name),
            reload_node_ids=[None],
            made_node_ids=[params.name],
        )


class DropTableParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    confirm_name: str = Field(default="", title=N_("Type the table's name to drop it"))


class DropTable(_DynamodbAction[DropTableParams]):
    name: ClassVar[str] = "drop_relation"
    title: ClassVar[str] = N_("Drop")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table"})
    acts_on: ClassVar[ActsOn] = "node"
    destructive: ClassVar[bool] = True
    requires: ClassVar[Access] = "structure"
    params_model = DropTableParams

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        return await self._preview(await _table(self._tables, node_id), self._validated(raw))

    async def _preview(self, facts: TableFacts, params: DropTableParams) -> ActionPreview:
        held = [
            say("{count} items, {size} bytes", count=facts.item_count or 0, size=facts.size_bytes or 0),
            *(say("Index {name}", name=index.name) for index in facts.indexes),
        ]
        if facts.deletion_protection:
            return ActionPreview(
                summary=say("Deletion protection is on; turn it off in AWS first"), items=held, blocked=True
            )
        if params.confirm_name != facts.name:
            return ActionPreview(
                summary=say('Type "{name}" to drop the table and everything in it', name=facts.name),
                items=held,
                blocked=True,
            )
        return ActionPreview(summary=say("DeleteTable drops {name} and:", name=facts.name), items=held)

    async def run(self, node_id: str | None, params: DropTableParams) -> ActionResult:
        facts = await _table(self._tables, node_id)
        preview = await self._preview(facts, params)
        if preview.blocked:
            raise ActionRefused("not_applicable", preview.summary)
        await self._send("delete_table", {"TableName": facts.name}, say("The table is busy; try again once it is active"))
        self._tables.forget(facts.name)
        return ActionResult(message=say("{name} dropped", name=facts.name), reload_node_ids=[None])


class CreateIndexParams(_KeyParams):
    index_name: str = _name_field(N_("Index name"))
    projection: Projection = Field(default="ALL", title=N_("Attributes the index holds"))
    read_units: int = Field(default=5, ge=1, le=40_000, title=N_("Read capacity units"))
    write_units: int = Field(default=5, ge=1, le=40_000, title=N_("Write capacity units"))


def _index_request(facts: TableFacts, params: CreateIndexParams) -> dict[str, Any]:
    if facts.index(params.index_name) is not None:
        raise ActionRefused("conflict", say('{table} already has an index named "{name}"', table=facts.name, name=params.index_name))
    known = {part.name: part.tag for part in facts.keys}
    for index in facts.indexes:
        known |= {part.name: part.tag for part in index.keys}
    for one in params.definitions():
        held = known.get(one["AttributeName"])
        if held is not None and held != one["AttributeType"]:
            raise ActionRefused(
                "conflict",
                say('"{name}" is already a key of type {type}', name=one["AttributeName"], type=held),
            )
    create: dict[str, Any] = {
        "IndexName": params.index_name,
        "KeySchema": params.key_schema(),
        "Projection": {"ProjectionType": params.projection},
    }
    if facts.billing == "PROVISIONED":
        create["ProvisionedThroughput"] = {"ReadCapacityUnits": params.read_units, "WriteCapacityUnits": params.write_units}
    return {
        "TableName": facts.name,
        "AttributeDefinitions": params.definitions(),
        "GlobalSecondaryIndexUpdates": [{"Create": create}],
    }


class CreateGlobalIndex(_DynamodbAction[CreateIndexParams]):
    name: ClassVar[str] = "create_global_index"
    title: ClassVar[str] = N_("New global index")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    params_model = CreateIndexParams

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        facts = await _table(self._tables, node_id)
        request = _index_request(facts, self._validated(raw))
        return ActionPreview(summary=say("UpdateTable will be sent as:"), items=_shown(request))

    async def run(self, node_id: str | None, params: CreateIndexParams) -> ActionResult:
        facts = await _table(self._tables, node_id)
        await self._send(
            "update_table",
            _index_request(facts, params),
            say("The table is busy with another change; try again once it is active"),
        )
        self._tables.forget(facts.name)
        return ActionResult(
            message=say("Index {name} is being built; the Indexes report shows when it is active", name=params.index_name),
            reload_node_ids=[],
        )


class DropIndexParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    index_name: str = Field(title=N_("Index name"))


class DropGlobalIndex(_DynamodbAction[DropIndexParams]):
    name: ClassVar[str] = "drop_global_index"
    title: ClassVar[str] = N_("Drop global index")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table"})
    acts_on: ClassVar[ActsOn] = "node"
    destructive: ClassVar[bool] = True
    requires: ClassVar[Access] = "structure"
    params_model = DropIndexParams

    def _request(self, facts: TableFacts, params: DropIndexParams) -> dict[str, Any]:
        index = facts.index(params.index_name)
        if index is None or index.kind != "global":
            raise ActionRefused("not_applicable", say('{table} has no global index named "{name}"', table=facts.name, name=params.index_name))
        return {"TableName": facts.name, "GlobalSecondaryIndexUpdates": [{"Delete": {"IndexName": index.name}}]}

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        facts = await _table(self._tables, node_id)
        return ActionPreview(summary=say("UpdateTable will be sent as:"), items=_shown(self._request(facts, self._validated(raw))))

    async def run(self, node_id: str | None, params: DropIndexParams) -> ActionResult:
        facts = await _table(self._tables, node_id)
        await self._send(
            "update_table",
            self._request(facts, params),
            say("The table is busy with another change; try again once it is active"),
        )
        self._tables.forget(facts.name)
        return ActionResult(message=say("Index {name} is being dropped", name=params.index_name), reload_node_ids=[])


class TimeToLiveParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    attribute: str = Field(
        default="",
        title=N_("TTL attribute"),
        description=N_("A Number of seconds since 1970 when an item expires; empty turns TTL off"),
    )

    @field_validator("attribute")
    @classmethod
    def _named(cls, value: str) -> str:
        return value if value == "" else _attribute(value)


class SetTimeToLive(_DynamodbAction[TimeToLiveParams]):
    name: ClassVar[str] = "set_time_to_live"
    title: ClassVar[str] = N_("Time to live")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    params_model = TimeToLiveParams

    def _request(self, facts: TableFacts, params: TimeToLiveParams) -> dict[str, Any]:
        if params.attribute:
            spec = {"Enabled": True, "AttributeName": params.attribute}
        elif facts.ttl_attribute and facts.ttl_status == "ENABLED":
            spec = {"Enabled": False, "AttributeName": facts.ttl_attribute}
        else:
            raise ActionRefused("not_applicable", say("TTL is off; name an attribute to turn it on"))
        return {"TableName": facts.name, "TimeToLiveSpecification": spec}

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        facts = await _table(self._tables, node_id)
        return ActionPreview(
            summary=say("UpdateTimeToLive will be sent as:"), items=_shown(self._request(facts, self._validated(raw)))
        )

    async def run(self, node_id: str | None, params: TimeToLiveParams) -> ActionResult:
        facts = await _table(self._tables, node_id)
        await self._send(
            "update_time_to_live",
            self._request(facts, params),
            say("The table is busy with another change; try again once it is active"),
        )
        self._tables.forget(facts.name)
        return ActionResult(
            message=say("TTL on {attribute}", attribute=params.attribute) if params.attribute else say("TTL off"),
            reload_node_ids=[],
        )


class CapacityParams(BaseModel):
    """What stays empty or `keep` is left as the table has it (D524)."""

    model_config = ConfigDict(extra="forbid")

    capacity: Literal["keep", "PAY_PER_REQUEST", "PROVISIONED"] = Field(
        default="keep",
        title=N_("Capacity mode"),
        json_schema_extra={
            "x-ui-choices": [
                {"value": "keep", "label": N_("As it is")},
                {"value": "PAY_PER_REQUEST", "label": N_("On-demand")},
                {"value": "PROVISIONED", "label": N_("Provisioned")},
            ]
        },
    )
    read_units: int = Field(
        default=0, ge=0, le=40_000, title=N_("Read capacity units"), description=N_("0 keeps what the table has")
    )
    write_units: int = Field(
        default=0, ge=0, le=40_000, title=N_("Write capacity units"), description=N_("0 keeps what the table has")
    )
    deletion_protection: Literal["keep", "on", "off"] = Field(
        default="keep",
        title=N_("Deletion protection"),
        json_schema_extra={
            "x-ui-choices": [
                {"value": "keep", "label": N_("As it is")},
                {"value": "on", "label": N_("On")},
                {"value": "off", "label": N_("Off")},
            ]
        },
    )


def _now(facts: TableFacts) -> str:
    """The table's capacity and protection as they stand, for the preview."""
    mode = (
        say("provisioned, {read} reads and {write} writes a second", read=facts.read_units, write=facts.write_units)
        if facts.billing == "PROVISIONED"
        else say("on-demand")
    )
    protected = say("deletion protection on") if facts.deletion_protection else say("deletion protection off")
    return f"{mode}; {protected}"


class SetCapacity(_DynamodbAction[CapacityParams]):
    """Capacity mode, provisioned units and deletion protection, changed by
    `UpdateTable` and previewed as it (D524)."""

    name: ClassVar[str] = "set_capacity"
    title: ClassVar[str] = N_("Capacity")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    params_model = CapacityParams

    @staticmethod
    def request(facts: TableFacts, params: CapacityParams) -> dict[str, Any]:
        """Only what changes: DynamoDB refuses units equal to the current ones."""
        mode = facts.billing if params.capacity == "keep" else params.capacity
        made: dict[str, Any] = {"TableName": facts.name}
        if mode != facts.billing:
            made["BillingMode"] = mode
        if mode == "PROVISIONED":
            read = params.read_units or facts.read_units or 5
            write = params.write_units or facts.write_units or 5
            units = {"ReadCapacityUnits": read, "WriteCapacityUnits": write}
            if mode != facts.billing or (read, write) != (facts.read_units, facts.write_units):
                made["ProvisionedThroughput"] = units
            # A table turned provisioned needs units for each global index too.
            globals_ = [index for index in facts.indexes if index.kind == "global"]
            if mode != facts.billing and globals_:
                made["GlobalSecondaryIndexUpdates"] = [
                    {"Update": {"IndexName": index.name, "ProvisionedThroughput": units}} for index in globals_
                ]
        elif params.read_units or params.write_units:
            raise ActionRefused("not_applicable", say("Read and write units are for provisioned capacity"))
        if params.deletion_protection != "keep" and (params.deletion_protection == "on") != facts.deletion_protection:
            made["DeletionProtectionEnabled"] = params.deletion_protection == "on"
        if len(made) == 1:
            raise ActionRefused("not_applicable", say("Nothing would change: the table is {now}", now=_now(facts)))
        return made

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        facts = await _table(self._tables, node_id)
        return ActionPreview(
            summary=say("The table is {now}. UpdateTable will be sent as:", now=_now(facts)),
            items=_shown(self.request(facts, self._validated(raw))),
        )

    async def run(self, node_id: str | None, params: CapacityParams) -> ActionResult:
        facts = await _table(self._tables, node_id)
        await self._send(
            "update_table",
            self.request(facts, params),
            say("The table is busy with another change; try again once it is active"),
        )
        self._tables.forget(facts.name)
        return ActionResult(message=say("Capacity of {name} changed", name=facts.name), reload_node_ids=[])


class DynamodbActionType(ActionType, Protocol):
    def __call__(self, session: DynamodbSession, tables: DynamodbTables) -> Action[Any]: ...


DYNAMODB_ACTION_TYPES: tuple[DynamodbActionType, ...] = (
    CreateTable,
    CreateGlobalIndex,
    DropGlobalIndex,
    SetTimeToLive,
    SetCapacity,
    DescribeModel,
    LoadCsv,
    DropTable,
)


class DynamodbActions:
    def __init__(self, session: DynamodbSession, tables: DynamodbTables) -> None:
        self._actions = ActionSet([action_type(session, tables) for action_type in DYNAMODB_ACTION_TYPES])

    def action(self, name: str) -> Action[Any]:
        return self._actions.get(name)

    async def all_actions(self) -> list[Action[Any]]:
        return list(self._actions)

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        if node_id is None:
            return [self._actions.get(CreateTable.name), self._actions.get(LoadCsv.name)]
        if in_section(node_id):
            return []
        return self._actions.for_kind("table")
