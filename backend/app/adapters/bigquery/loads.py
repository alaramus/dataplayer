"""Rows into BigQuery by load jobs (D45, D166, D488).

Rows pasted or copied from another connection and a file loaded become one
load job each: newline-delimited JSON sent with a multipart upload, free and
not streamed, so it works in the sandbox too. A new table is made by the same
job from its schema, so the table and its rows arrive together or neither
does (*checked*: a failed load leaves no table). Rows into a table that is
there are appended. Rows as `INSERT` statements are never used: each would be
a paid query.

Every value is checked here first against its column's type, as text, so a
value Google would refuse is named by its row and column and nothing is sent.
"""

import asyncio
import base64
import binascii
import json
import re
import time
import uuid
from datetime import date, datetime
from datetime import time as clock
from decimal import Decimal, InvalidOperation
from typing import Any

import httpx

from app.adapters.actions import ActionRefused
from app.adapters.bigquery.catalog import BigqueryCatalog
from app.adapters.bigquery.ids import dataset_id, named, project_id, table_id
from app.adapters.bigquery.locations import LOCATIONS
from app.adapters.bigquery.names import column_name, dataset_name, table_name
from app.adapters.bigquery.relation import CHANGEABLE, BigqueryRelation
from app.adapters.bigquery.session import BigquerySession, Gone, job_error, refusal
from app.adapters.bigquery.types import base_type, is_array, quoted
from app.adapters.bigquery.vocabulary import BIGQUERY_COLUMN_TYPE_OPTIONS, COLUMN_TYPES
from app.adapters.catalog import SchemaNode
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.relation_changes import (
    CreateRelationRequest,
    CreateRelationResult,
    NewRelationOptions,
    RelationCreated,
)
from app.adapters.update import (
    InsertRowRequest,
    InsertRowResult,
    InsertRowsRequest,
    InsertRowsResult,
    RejectedValue,
    RowsInserted,
    ValuesRejected,
)
from app.adapters.words import worded_titles
from app.core.translation import say

UPLOAD = "https://bigquery.googleapis.com/upload/bigquery/v2"
# How long one load is waited for, polling its job.
LOAD_SECONDS = 300.0
_INTEGER = re.compile(r"-?\d+")
# A value shown back with a refusal is cut to this.
_SHOWN = 200
_LEGACY = {"INT64": "INTEGER", "FLOAT64": "FLOAT", "BOOL": "BOOLEAN"}


def readable(type_name: str, value: str) -> bool:
    """Whether BigQuery's JSON loader reads this text as the type."""
    text = value.strip()
    try:
        match type_name:
            case "INT64":
                return bool(_INTEGER.fullmatch(text)) and -(2**63) <= int(text) < 2**63
            case "NUMERIC" | "BIGNUMERIC" | "FLOAT64":
                number = Decimal(text)
                return type_name == "FLOAT64" or number.is_finite()
            case "BOOL":
                return text.lower() in ("true", "false", "1", "0")
            case "DATE":
                date.fromisoformat(text)
            case "DATETIME" | "TIMESTAMP":
                datetime.fromisoformat(text.replace(" UTC", "+00:00").replace("Z", "+00:00"))
            case "TIME":
                clock.fromisoformat(text)
            case "JSON":
                json.loads(text)
            case "BYTES":
                base64.b64decode(text, validate=True)
    except (ValueError, InvalidOperation, binascii.Error):
        return False
    return True


def _cell(field: dict[str, Any], value: str | None) -> tuple[bool, Any]:
    """The value as the JSON loader takes it, and whether it could be read."""
    if value is None:
        return True, None
    if is_array(field) or base_type(field) in ("STRUCT", "JSON"):
        # A nested value and a JSON one cross as the JSON the grid shows
        # (D483); as text, a JSON column would keep a string (checked).
        try:
            return True, json.loads(value)
        except ValueError:
            return False, None
    return readable(base_type(field), value), value


def checked_rows(
    fields: dict[str, dict[str, Any]], columns: list[str], rows: list[list[str | None]]
) -> tuple[list[dict[str, Any]], list[RejectedValue]]:
    loaded: list[dict[str, Any]] = []
    rejected: list[RejectedValue] = []
    for index, row in enumerate(rows):
        record: dict[str, Any] = {}
        for name, value in zip(columns, row, strict=True):
            ok, cell = _cell(fields[name], value)
            if not ok:
                rejected.append(RejectedValue(row=index, column=name, value=None if value is None else value[:_SHOWN]))
            if value is not None:
                # Left out is NULL; a JSON null in a JSON column is a value (checked).
                record[name] = cell
        loaded.append(record)
    return loaded, rejected


class BigqueryLoads:
    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog, relation: BigqueryRelation) -> None:
        self._session = session
        self._catalog = catalog
        self._relation = relation

    @property
    def _upload(self) -> str:
        base = self._session.base
        return UPLOAD if base.startswith("https://bigquery.googleapis.com") else base.replace("/bigquery/v2", "/upload/bigquery/v2")

    async def load(
        self,
        target: tuple[str, str, str],
        records: list[dict[str, Any]],
        *,
        schema: list[dict[str, Any]] | None,
        location: str | None,
    ) -> int:
        """One load job of NDJSON, waited for; the rows it wrote."""
        project = await self._session.billing_project()
        where = location or self._session.location
        job_id = f"dataplayer_{uuid.uuid4().hex}"
        load: dict[str, Any] = {
            "destinationTable": {"projectId": target[0], "datasetId": target[1], "tableId": target[2]},
            "sourceFormat": "NEWLINE_DELIMITED_JSON",
            "writeDisposition": "WRITE_APPEND" if schema is None else "WRITE_EMPTY",
            "createDisposition": "CREATE_NEVER" if schema is None else "CREATE_IF_NEEDED",
        }
        if schema is not None:
            load["schema"] = {"fields": schema}
        config = {
            "jobReference": {"projectId": project, "jobId": job_id, "location": where},
            "configuration": {"labels": {"dataplayer": "load"}, "load": load},
        }
        data = "\n".join(json.dumps(record, ensure_ascii=False) for record in records).encode("utf-8")
        boundary = f"dataplayer{uuid.uuid4().hex}"
        body = (
            f"--{boundary}\r\nContent-Type: application/json; charset=UTF-8\r\n\r\n{json.dumps(config)}\r\n"
            f"--{boundary}\r\nContent-Type: application/octet-stream\r\n\r\n"
        ).encode() + data + f"\r\n--{boundary}--\r\n".encode()
        client = await self._session.client()
        try:
            answer = await client.post(
                f"{self._upload}/projects/{project}/jobs",
                params={"uploadType": "multipart"},
                content=body,
                headers={"Content-Type": f"multipart/related; boundary={boundary}"},
            )
        except httpx.TimeoutException:
            raise AdapterError("timeout", say("BigQuery did not answer in time")) from None
        except httpx.HTTPError:
            raise AdapterError("network", say("BigQuery could not be reached; check the network")) from None
        if answer.status_code >= 300:
            raise refusal(answer.status_code, answer.json() if answer.content else None)
        deadline = time.monotonic() + LOAD_SECONDS
        while True:
            job = await self._session.call("GET", f"/projects/{project}/jobs/{job_id}", params={"location": where})
            if (job.get("status") or {}).get("state") == "DONE":
                failed = job_error(job)
                if failed is not None:
                    raise ValueError(failed[1][:500] or failed[0])
                return int(((job.get("statistics") or {}).get("load") or {}).get("outputRows") or len(records))
            if time.monotonic() > deadline:
                raise AdapterError("timeout", say("BigQuery did not finish the load in time; it may still finish"))
            await asyncio.sleep(1.0)

    # --- a new table from rows (D45) ------------------------------------------

    async def new_relation_options(self, parent_node_id: str) -> NewRelationOptions:
        node = (await self._catalog.path_to(parent_node_id))[-1]
        if not isinstance(node, SchemaNode):
            return NewRelationOptions(supported=False, reason=say("A table is created in a dataset"))
        return NewRelationOptions(
            supported=True,
            column_type_options=worded_titles(BIGQUERY_COLUMN_TYPE_OPTIONS),
            text_type="text",
        )

    async def create_relation(self, request: CreateRelationRequest) -> CreateRelationResult:
        where = named(request.parent_node_id)
        if where.dataset is None or where.table is not None or where.folder is not None:
            raise ValueError(say("A table is created in a dataset"))
        body = await self._session.dataset(where.project, where.dataset)
        if body is None:
            raise NodeNotFound(request.parent_node_id)
        table_name(request.name)
        if await self._session.table(where.project, where.dataset, request.name) is not None:
            raise ValueError(say("{name} is already there", name=request.name))
        seen: set[str] = set()
        schema: list[dict[str, Any]] = []
        for column in request.columns:
            column_name(column.name)
            if column.name.lower() in seen:
                raise ValueError(say('Two columns cannot both be called "{name}"', name=column.name))
            seen.add(column.name.lower())
            option = COLUMN_TYPES.get(column.type_code)
            if option is None:
                raise ValueError(say('Unknown column type "{code}"', code=column.type_code))
            schema.append({"name": column.name, "type": _LEGACY.get(option.sql, option.sql), "mode": "NULLABLE"})
        fields = {str(one["name"]): one for one in schema}
        records, rejected = checked_rows(fields, [column.name for column in request.columns], request.rows)
        if rejected:
            return ValuesRejected(cells=rejected)
        location = str(body.get("location") or "") or None
        if records:
            inserted = await self.load((where.project, where.dataset, request.name), records, schema=schema, location=location)
        else:
            columns = ", ".join(f"{quoted(one['name'])} {COLUMN_TYPES[c.type_code].sql}" for one, c in zip(schema, request.columns, strict=True))
            await self._session.change(
                f"CREATE TABLE {quoted(where.project)}.{quoted(where.dataset)}.{quoted(request.name)} ({columns})", location
            )
            inserted = 0
        node = (await self._catalog.path_to(table_id(where.project, where.dataset, request.name)))[-1]
        return RelationCreated(node=node, inserted=inserted)

    # --- rows into a table that is there (D166) -------------------------------

    async def insert_rows(self, request: InsertRowsRequest) -> InsertRowsResult:
        facts = await self._relation.facts(request.node_id)
        if facts.type not in CHANGEABLE:
            raise ValueError(say("Rows are loaded into a table only"))
        fields = {str(field.get("name")): field for field in facts.fields}
        unknown = [name for name in request.columns if name not in fields]
        if unknown:
            raise ValueError(say('Relation has no column "{column}"', column=unknown[0]))
        records, rejected = checked_rows(fields, request.columns, request.rows)
        if rejected:
            return ValuesRejected(cells=rejected)
        inserted = await self.load((facts.project, facts.dataset, facts.name), records, schema=None, location=facts.location)
        return RowsInserted(inserted=inserted)

    async def insert_row(self, request: InsertRowRequest) -> InsertRowResult:
        """One row, as a load of one; BigQuery's rows have no handle (D482)."""
        columns = [item.column for item in request.values]
        values = [item.value for item in request.values]
        if not columns:
            raise ValueError(say("Give at least one value"))
        result = await self.insert_rows(InsertRowsRequest(node_id=request.node_id, columns=columns, rows=[values]))
        if isinstance(result, ValuesRejected):
            first = result.cells[0]
            raise ValueError(say("{value} cannot be read by {column} (row {row})", value=repr(first.value), column=first.column, row=1))
        return InsertRowResult(values=values, row_handle=None)

    async def drop_created(self, node_id: str) -> None:
        facts = await self._relation.facts(node_id)
        await self._session.change(f"DROP TABLE IF EXISTS {facts.path}", facts.location)

    async def create_grouping(self, name: str) -> str:
        """A dataset in the billing project, at the connection's location."""
        try:
            dataset_name(name)
        except ValueError as wrong:
            raise ActionRefused("not_applicable", str(wrong)) from None
        project = await self._session.billing_project()
        if await self._session.dataset(project, name) is not None:
            raise ActionRefused("conflict", say('Dataset "{name}" already exists', name=name))
        location = self._session.location
        if location not in LOCATIONS:
            location = "US"
        try:
            await self._session.change(
                f'CREATE SCHEMA {quoted(project)}.{quoted(name)} OPTIONS(location="{location}")', location
            )
        except Gone:
            raise NodeNotFound(project_id(project)) from None
        return dataset_id(project, name)
