"""A delimited file loaded as a new table, and tables written out as code (D523).

A file states no types and DynamoDB needs a key, so the first column chosen
is the partition key, a String, and every value is a String; an empty value
is no attribute. A key must be in every row and once: `PutItem` would let a
later row replace an earlier one without a word. The table is on-demand,
made, waited for and written as a copied table is (D522), and deleted again if
any write fails.

The model is the table's relation model — the key, the indexes' keys and the
attributes the sample found — rendered by the shared writer (D73).
"""

from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.actions import (
    Action,
    ActionDownload,
    ActionDownloadMetadata,
    ActionRefused,
    ActionResult,
    ActsOn,
    FileAction,
    FilePayload,
)
from app.adapters.catalog import NodeKind
from app.adapters.csv_load import LoadCsvParams as SharedLoadCsvParams
from app.adapters.csv_load import chosen_rows, read_upload, table_name
from app.adapters.dynamodb import writes
from app.adapters.dynamodb.relation import DynamodbRelation
from app.adapters.dynamodb.reports import in_section
from app.adapters.dynamodb.session import DynamodbSession
from app.adapters.dynamodb.table_copy import is_table_name
from app.adapters.dynamodb.tables import DynamodbTables
from app.adapters.model_code import DIALECT_SUFFIX, DIALECT_TITLE, CodeDialect, render
from app.adapters.protocol import NodeNotFound
from app.adapters.relation import RelationModel
from app.core.access import Access
from app.core.translation import N_, say


def _named(value: str) -> str:
    if not is_table_name(value):
        raise ValueError(say("A table's name is 3 to 255 letters, digits, _, - and ."))
    return value


def _attribute(value: str) -> str:
    if not 1 <= len(value.encode()) <= 255:
        raise ValueError(say("An attribute name is 1 to 255 bytes"))
    return value


class LoadCsvParams(SharedLoadCsvParams):
    @field_validator("name")
    @classmethod
    def named_or_empty(cls, value: str) -> str:
        return value if value == "" else _named(value)


def items_of(targets: list[str], rows: list[list[str | None]]) -> list[dict[str, Any]]:
    """Each row an item of Strings keyed by the first column; refused when a
    key is missing or met twice."""
    key = targets[0]
    seen: set[str] = set()
    items: list[dict[str, Any]] = []
    for number, row in enumerate(rows, start=2):
        value = row[0]
        if value in (None, ""):
            raise ActionRefused(
                "not_applicable",
                say("Line {line} has no {key}, the partition key", line=number, key=key),
            )
        if value in seen:
            raise ActionRefused(
                "not_applicable",
                say("{value} is the {key} of two lines; a partition key is held once", value=value, key=key),
            )
        seen.add(value)
        items.append(
            {target: {"S": cell} for target, cell in zip(targets, row, strict=True) if cell not in (None, "")}
        )
    return items


class LoadCsv(FileAction[LoadCsvParams]):
    """A delimited file, uploaded, becomes an on-demand table keyed by its
    first column (D523)."""

    name: ClassVar[str] = "load_csv"
    title: ClassVar[str] = N_("Load from CSV")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset()
    acts_on: ClassVar[ActsOn] = "level"
    requires: ClassVar[Access] = "structure"
    bulk: ClassVar[bool] = False
    params_model = LoadCsvParams

    def __init__(self, session: DynamodbSession, tables: DynamodbTables) -> None:
        self._session = session
        self._tables = tables

    async def run(self, node_id: str | None, params: LoadCsvParams, payload: FilePayload) -> ActionResult:
        if node_id not in (None, "") or params.create_schema or params.schema_name != "":
            raise ActionRefused("not_applicable", say("A file is loaded into the region itself"))
        name = table_name(params, payload, _named)
        if name in await self._tables.names():
            raise ActionRefused("conflict", say("{name} is already there", name=name))
        targets, rows = chosen_rows(await read_upload(payload), params, _attribute)
        items = items_of(targets, rows)
        request = {
            "TableName": name,
            "KeySchema": [{"AttributeName": targets[0], "KeyType": "HASH"}],
            "AttributeDefinitions": [{"AttributeName": targets[0], "AttributeType": "S"}],
            "BillingMode": "PAY_PER_REQUEST",
        }
        try:
            await writes.create(self._session, request)
        except ValueError as taken:
            raise ActionRefused("conflict", str(taken)) from None
        try:
            await writes.active(self._tables, name)
            for start in range(0, len(items), writes.BATCH):
                await writes.write(self._session, name, items[start : start + writes.BATCH])
        except BaseException as failure:
            await writes.drop(self._session, name)
            self._tables.forget()
            if isinstance(failure, ValueError):
                raise ActionRefused("not_applicable", str(failure)) from None
            raise
        self._tables.forget()
        return ActionResult(
            message=say("{name} created with {count} items, keyed by {key}", name=name, count=len(items), key=targets[0]),
            reload_node_ids=[None],
            created_node_id=name,
        )


class DescribeModelParams(BaseModel):
    model_config = ConfigDict(extra="forbid", json_schema_extra={"x-ui-workflow": "model-as-code"})

    dialect: CodeDialect = Field(
        default="dbml",
        title=N_("Written as"),
        description=N_("What the file is for: an ORM, or a diagram"),
        json_schema_extra={
            "x-ui-choices": [{"value": dialect, "label": title} for dialect, title in DIALECT_TITLE.items()]
        },
    )


class DescribeModel(Action[DescribeModelParams]):
    """The attributes found in the tables selected, written as code (D73, D523)."""

    name: ClassVar[str] = "describe_model"
    title: ClassVar[str] = N_("Model as code")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "read"
    bulk: ClassVar[bool] = True
    params_model = DescribeModelParams

    def __init__(self, session: DynamodbSession, tables: DynamodbTables) -> None:
        del session
        self._relation = DynamodbRelation(tables)

    async def download(self, node_ids: Sequence[str], raw: Mapping[str, Any]) -> ActionDownload:
        params = self._validated(raw)
        models = await self._models(node_ids)
        if not models:
            raise ActionRefused("not_applicable", say("There is nothing here to describe"))
        try:
            text = render(models, params.dialect)
        except ValueError as exc:
            raise ActionRefused("too_large", str(exc)) from None
        body = text.encode("utf-8")
        stem = node_ids[0] if len(node_ids) == 1 else "model"
        return ActionDownload(
            metadata=ActionDownloadMetadata(
                filename=f"{stem}{DIALECT_SUFFIX[params.dialect]}",
                media_type="text/plain; charset=utf-8",
                size_bytes=len(body),
            ),
            body=_one_chunk(body),
        )

    async def _models(self, node_ids: Sequence[str]) -> list[RelationModel]:
        models: list[RelationModel] = []
        for node_id in dict.fromkeys(node_ids):
            if in_section(node_id):
                raise ActionRefused("not_applicable", say("{name} has no model to write out", name=node_id))
            try:
                models.append(await self._relation.relation_model(node_id))
            except NodeNotFound:
                raise ActionRefused("not_applicable", say("There is no such table in this region")) from None
        return models


async def _one_chunk(body: bytes) -> AsyncIterator[bytes]:
    yield body
