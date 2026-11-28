"""What a BigQuery source can be asked to do from its catalog (D9, D486).

Every change is a statement Google rehearses first: a dry run of the DDL that
will be sent is free, checks it against the dataset and names its type, and
what it refuses is said before anything happens (D46). A copy is a copy job,
which has no dry run (*checked*), so its preview checks the names and the
locations here. BigQuery changes structure without a transaction: a set of
tables is dropped one statement at a time, and the preview says so.
"""

import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime
from typing import Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.actions import (
    Action,
    ActionPreview,
    ActionRefused,
    ActionResult,
    ActionSet,
    ActionType,
    ActsOn,
    FieldHints,
    FileAction,
    FilePayload,
    JsonAction,
    NodeReplacement,
)
from app.adapters.bigquery.catalog import BigqueryCatalog
from app.adapters.bigquery.columns import text_literal
from app.adapters.bigquery.design import BigqueryTableDesign
from app.adapters.bigquery.ids import dataset_id, named, project_id, table_id
from app.adapters.bigquery.loads import BigqueryLoads
from app.adapters.bigquery.locations import LOCATIONS
from app.adapters.bigquery.names import column_name, dataset_name, table_name
from app.adapters.bigquery.relation import BigqueryRelation, TableFacts
from app.adapters.bigquery.reports import in_section
from app.adapters.bigquery.session import BigquerySession, Gone
from app.adapters.bigquery.types import quoted
from app.adapters.catalog import DirectoryNode, NodeKind, SchemaNode
from app.adapters.csv_load import LoadCsvParams as SharedLoadCsvParams
from app.adapters.csv_load import chosen_rows, read_upload
from app.adapters.csv_load import table_name as file_table_name
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.relation_changes import (
    CreateRelationRequest,
    NewColumn,
    RelationCreated,
)
from app.adapters.table_design import DesignRefused, TableDefinition
from app.core.access import Access
from app.core.translation import N_, say

_LABEL_KEY = re.compile(r"[a-z][a-z0-9_-]{0,62}")
_LABEL_VALUE = re.compile(r"[a-z0-9_-]{0,63}")

# The statement that drops each kind of table, which BigQuery insists on
# (*checked*: DROP TABLE of a snapshot is refused).
_DROP = {
    "TABLE": "DROP TABLE",
    "CLONE": "DROP TABLE",
    "VIEW": "DROP VIEW",
    "MATERIALIZED_VIEW": "DROP MATERIALIZED VIEW",
    "SNAPSHOT": "DROP SNAPSHOT TABLE",
    "EXTERNAL": "DROP EXTERNAL TABLE",
}
# And the one that sets its options.
_ALTER = {
    "TABLE": "ALTER TABLE",
    "CLONE": "ALTER TABLE",
    "VIEW": "ALTER VIEW",
    "MATERIALIZED_VIEW": "ALTER MATERIALIZED VIEW",
}
# What a copy job copies: a view has no rows of its own.
_COPIED = frozenset({"TABLE", "CLONE", "SNAPSHOT"})


def _refusal(failure: AdapterError | Gone) -> ActionRefused:
    if isinstance(failure, Gone):
        return ActionRefused("not_applicable", say("BigQuery no longer has it"))
    return ActionRefused("not_applicable", failure.message)


async def _rehearse(session: BigquerySession, sql: str, location: str | None) -> None:
    """The statement's dry run; what Google refuses is the action's refusal."""
    try:
        await session.rehearse(sql, location)
    except Gone as gone:
        raise _refusal(gone) from None
    except AdapterError as failure:
        if failure.error_kind != "config":
            raise
        raise _refusal(failure) from None


async def _change(session: BigquerySession, sql: str, location: str | None) -> None:
    try:
        await session.change(sql, location)
    except Gone as gone:
        raise _refusal(gone) from None
    except AdapterError as failure:
        if failure.error_kind != "config":
            raise
        raise _refusal(failure) from None


async def _facts(relation: BigqueryRelation, node_id: str | None) -> TableFacts:
    if node_id is None:
        raise ActionRefused("not_applicable", say("Choose a table"))
    try:
        return await relation.facts(node_id)
    except NodeNotFound, ValueError:
        raise ActionRefused("not_applicable", say("Choose a table")) from None


def _project_of(node_id: str | None) -> str:
    where = named(node_id) if node_id is not None else None
    if where is None or where.dataset is not None:
        raise ActionRefused("not_applicable", say("Datasets are made in a project"))
    return where.project


def _dataset_of(node_id: str | None) -> tuple[str, str]:
    where = named(node_id) if node_id is not None else None
    if (
        where is None
        or where.dataset is None
        or where.table is not None
        or where.folder is not None
    ):
        raise ActionRefused("not_applicable", say("Choose a dataset"))
    return where.project, where.dataset


def _location(value: str) -> str:
    if value not in LOCATIONS:
        raise ValueError(say('BigQuery has no location "{location}"', location=value))
    return value


class CreateDatasetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(title=N_("Name"), json_schema_extra={"x-ui-purpose": "node-name"})
    location: str = Field(
        default="US",
        title=N_("Location"),
        description=N_(
            "Where its tables are kept and its queries run; it cannot be changed later"
        ),
        json_schema_extra={
            "x-ui-choices": [{"value": one, "label": one} for one in LOCATIONS]
        },
    )
    default_table_expiration_days: int | None = Field(
        default=None,
        ge=1,
        le=36_500,
        title=N_("Tables expire after, days"),
        description=N_("Empty: new tables are kept until dropped"),
    )
    description: str = Field(default="", max_length=16_384, title=N_("Description"))

    _name = field_validator("name")(dataset_name)
    _where = field_validator("location")(_location)


def _create_schema(project: str, params: CreateDatasetParams) -> str:
    options = [f"location={text_literal(params.location)}"]
    if params.default_table_expiration_days is not None:
        options.append(
            f"default_table_expiration_days={params.default_table_expiration_days}"
        )
    if params.description:
        options.append(f"description={text_literal(params.description)}")
    return f"CREATE SCHEMA {quoted(project)}.{quoted(params.name)}\nOPTIONS({', '.join(options)})"


class CreateDataset(JsonAction[CreateDatasetParams]):
    """A dataset in a project, beside the others."""

    name: ClassVar[str] = "create_dataset"
    title: ClassVar[str] = N_("New dataset")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"directory"})
    acts_on: ClassVar[ActsOn] = "level"
    requires: ClassVar[Access] = "structure"
    params_model = CreateDatasetParams

    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._session = session

    async def _checked(self, node_id: str | None, params: CreateDatasetParams) -> str:
        project = _project_of(node_id)
        if await self._session.dataset(project, params.name) is not None:
            raise ActionRefused(
                "conflict", say('Dataset "{name}" already exists', name=params.name)
            )
        statement = _create_schema(project, params)
        # A dataset is made by a job in its own location (checked).
        await _rehearse(self._session, statement, params.location)
        return statement

    async def preview(
        self, node_id: str | None, raw: Mapping[str, Any]
    ) -> ActionPreview:
        params = self._validated(raw)
        statement = await self._checked(node_id, params)
        return ActionPreview(
            summary=say("BigQuery accepts this statement:"), items=[statement]
        )

    async def run(
        self, node_id: str | None, params: CreateDatasetParams
    ) -> ActionResult:
        statement = await self._checked(node_id, params)
        project = _project_of(node_id)
        await _change(self._session, statement, params.location)
        return ActionResult(
            message=say("Dataset {name} created", name=params.name),
            reload_node_ids=[project_id(project)],
            created_node_id=dataset_id(project, params.name),
        )


class DropDatasetParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    cascade: bool = Field(
        default=False,
        title=N_("Also drop everything in it"),
        description=N_("Required when the dataset still holds anything"),
    )


class DropDataset(JsonAction[DropDatasetParams]):
    """Drop a dataset, once what it holds was counted."""

    name: ClassVar[str] = "drop_dataset"
    title: ClassVar[str] = N_("Drop dataset")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"schema"})
    acts_on: ClassVar[ActsOn] = "group"
    destructive: ClassVar[bool] = True
    requires: ClassVar[Access] = "structure"
    params_model = DropDatasetParams

    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._session = session

    async def _plan(
        self, node_id: str | None, params: DropDatasetParams
    ) -> tuple[ActionPreview, str, str | None]:
        project, dataset = _dataset_of(node_id)
        body = await self._session.dataset(project, dataset)
        if body is None:
            raise ActionRefused("not_applicable", say("BigQuery no longer has it"))
        location = str(body.get("location") or "") or None
        held: list[str] = []
        for listing, sentence in (
            (
                await self._session.tables(project, dataset),
                N_("{count} tables and views and their rows"),
            ),
            (await self._session.routines(project, dataset), N_("{count} routines")),
            (await self._session.models(project, dataset), N_("{count} models")),
        ):
            if listing.items:
                held.append(say(sentence, count=len(listing.items)))
        statement = f"DROP SCHEMA {quoted(project)}.{quoted(dataset)}" + (
            " CASCADE" if held else ""
        )
        if not held:
            preview = ActionPreview(
                summary=say("Dataset {name} is empty", name=dataset)
            )
        elif not params.cascade:
            preview = ActionPreview(
                summary=say("The dataset is not empty"), items=held, blocked=True
            )
        else:
            await _rehearse(self._session, statement, location)
            preview = ActionPreview(
                summary=say("What dropping {name} would do:", name=dataset),
                items=[say("Drop {what}", what=line) for line in held],
            )
        return preview, statement, location

    async def preview(
        self, node_id: str | None, raw: Mapping[str, Any]
    ) -> ActionPreview:
        return (await self._plan(node_id, self._validated(raw)))[0]

    async def run(self, node_id: str | None, params: DropDatasetParams) -> ActionResult:
        preview, statement, location = await self._plan(node_id, params)
        if preview.blocked:
            raise ActionRefused("not_applicable", preview.summary)
        project, dataset = _dataset_of(node_id)
        await _change(self._session, statement, location)
        return ActionResult(
            message=say("Dataset {name} dropped", name=dataset),
            reload_node_ids=[project_id(project)],
        )


class RenameTableParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_name: str = Field(
        title=N_("New name"), json_schema_extra={"x-ui-purpose": "node-name"}
    )

    _check = field_validator("new_name")(table_name)


class RenameTable(JsonAction[RenameTableParams]):
    """`ALTER TABLE … RENAME TO`, which BigQuery has for a table only (checked)."""

    name: ClassVar[str] = "rename_relation"
    title: ClassVar[str] = N_("Rename")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    params_model = RenameTableParams

    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._session = session
        self._relation = BigqueryRelation(session)

    async def _checked(
        self, node_id: str | None, params: RenameTableParams
    ) -> tuple[TableFacts, str]:
        facts = await _facts(self._relation, node_id)
        if facts.type not in ("TABLE", "CLONE"):
            raise ActionRefused("not_applicable", say("BigQuery renames a table only"))
        if params.new_name == facts.name:
            raise ActionRefused("conflict", say("The relation already has that name"))
        if (
            await self._session.table(facts.project, facts.dataset, params.new_name)
            is not None
        ):
            raise ActionRefused(
                "conflict",
                say(
                    '{schema} already has a relation named "{name}"',
                    schema=facts.dataset,
                    name=params.new_name,
                ),
            )
        statement = f"ALTER TABLE {facts.path} RENAME TO {quoted(params.new_name)}"
        await _rehearse(self._session, statement, facts.location)
        return facts, statement

    async def preview(
        self, node_id: str | None, raw: Mapping[str, Any]
    ) -> ActionPreview:
        _, statement = await self._checked(node_id, self._validated(raw))
        return ActionPreview(
            summary=say("BigQuery accepts this statement:"), items=[statement]
        )

    async def run(self, node_id: str | None, params: RenameTableParams) -> ActionResult:
        facts, statement = await self._checked(node_id, params)
        await _change(self._session, statement, facts.location)
        return ActionResult(
            message=say("Renamed to {name}", name=params.new_name),
            reload_node_ids=[dataset_id(facts.project, facts.dataset)],
            replacement=NodeReplacement(
                old_node_id=table_id(facts.project, facts.dataset, facts.name),
                new_node_id=table_id(facts.project, facts.dataset, params.new_name),
                title=params.new_name,
            ),
        )


class DropRelationParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DropRelation(JsonAction[DropRelationParams]):
    """Drop tables and views, each by the statement its kind takes."""

    name: ClassVar[str] = "drop_relation"
    title: ClassVar[str] = N_("Drop")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table", "view"})
    acts_on: ClassVar[ActsOn] = "node"
    destructive: ClassVar[bool] = True
    requires: ClassVar[Access] = "structure"
    bulk: ClassVar[bool] = True
    params_model = DropRelationParams

    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._session = session
        self._relation = BigqueryRelation(session)

    async def run(
        self, node_id: str | None, params: DropRelationParams
    ) -> ActionResult:
        return await self._drop([node_id])

    async def perform_on_set(
        self, node_ids: Sequence[str], raw: Mapping[str, Any]
    ) -> ActionResult:
        self._validated(raw)
        return await self._drop(list(node_ids))

    async def preview(
        self, node_id: str | None, raw: Mapping[str, Any]
    ) -> ActionPreview:
        self._validated(raw)
        return self._preview(await self._planned([node_id]))

    async def preview_on_set(
        self, node_ids: Sequence[str], raw: Mapping[str, Any]
    ) -> ActionPreview:
        self._validated(raw)
        return self._preview(await self._planned(list(node_ids)))

    async def _planned(
        self, node_ids: Sequence[str | None]
    ) -> list[tuple[TableFacts, str]]:
        if len(set(node_ids)) != len(node_ids):
            raise ActionRefused(
                "not_applicable", say("A relation may be dropped only once")
            )
        planned = []
        for node_id in node_ids:
            facts = await _facts(self._relation, node_id)
            words = _DROP.get(facts.type)
            if words is None:
                raise ActionRefused(
                    "not_applicable", say("This relation cannot be dropped")
                )
            statement = f"{words} {facts.path}"
            await _rehearse(self._session, statement, facts.location)
            planned.append((facts, statement))
        return planned

    @staticmethod
    def _preview(planned: Sequence[tuple[TableFacts, str]]) -> ActionPreview:
        items = []
        for facts, _ in planned:
            rows = facts.number("numRows")
            items.append(
                say("{name} and its {count} rows", name=facts.name, count=rows)
                if rows is not None
                else facts.name
            )
        if len(planned) == 1:
            return ActionPreview(
                summary=say("What dropping {name} would do:", name=planned[0][0].name),
                items=items,
            )
        return ActionPreview(
            summary=say(
                "BigQuery drops each of the {count} on its own, without a transaction:",
                count=len(planned),
            ),
            items=items,
        )

    async def _drop(self, node_ids: Sequence[str | None]) -> ActionResult:
        planned = await self._planned(node_ids)
        for facts, statement in planned:
            await _change(self._session, statement, facts.location)
        return ActionResult(
            message=(
                say("{name} dropped", name=planned[0][0].name)
                if len(planned) == 1
                else say("{count} relations dropped", count=len(planned))
            ),
            reload_node_ids=[
                *sorted(
                    {dataset_id(facts.project, facts.dataset) for facts, _ in planned}
                )
            ],
        )


class CopyTableParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # One of this project's dataset ids, which the form lists.
    target_dataset: str = Field(
        default="",
        title=N_("Into dataset"),
        json_schema_extra={"x-ui-purpose": "grouping"},
    )
    new_name: str = Field(
        title=N_("Name of the copy"), json_schema_extra={"x-ui-purpose": "node-name"}
    )

    _check = field_validator("new_name")(table_name)


class CopyTable(JsonAction[CopyTableParams]):
    """A table copied within its project by a copy job, which is free."""

    name: ClassVar[str] = "copy_table"
    title: ClassVar[str] = N_("Copy table")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    params_model = CopyTableParams

    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._session = session
        self._relation = BigqueryRelation(session)

    async def field_hints(self, node_id: str | None) -> FieldHints:
        where = named(node_id) if node_id is not None else None
        if where is None or where.dataset is None or where.table is None:
            return FieldHints()
        return FieldHints(
            values={
                "target_dataset": dataset_id(where.project, where.dataset),
                "new_name": f"{where.table}_copy",
            }
        )

    async def _checked(
        self, node_id: str | None, params: CopyTableParams
    ) -> tuple[TableFacts, str, str]:
        facts = await _facts(self._relation, node_id)
        if facts.type not in _COPIED:
            raise ActionRefused(
                "not_applicable",
                say("A copy job copies a table's rows; a view has none"),
            )
        target = named(params.target_dataset) if params.target_dataset else None
        dataset = facts.dataset if target is None else target.dataset
        if target is not None and (
            target.project != facts.project or target.table is not None
        ):
            raise ActionRefused(
                "not_applicable",
                say("A table is copied into a dataset of its own project"),
            )
        if dataset is None:
            raise ActionRefused("not_applicable", say("Choose a dataset"))
        body = await self._session.dataset(facts.project, dataset)
        if body is None:
            raise ActionRefused(
                "not_applicable", say('Dataset "{name}" does not exist', name=dataset)
            )
        if (body.get("location") or facts.location) != facts.location:
            raise ActionRefused(
                "not_applicable",
                say(
                    "{dataset} is kept in {there} and the table in {here}; a copy stays in one location",
                    dataset=dataset,
                    there=str(body.get("location")),
                    here=str(facts.location),
                ),
            )
        if (
            await self._session.table(facts.project, dataset, params.new_name)
            is not None
        ):
            raise ActionRefused(
                "conflict",
                say(
                    '{schema} already has a relation named "{name}"',
                    schema=dataset,
                    name=params.new_name,
                ),
            )
        return facts, dataset, params.new_name

    async def preview(
        self, node_id: str | None, raw: Mapping[str, Any]
    ) -> ActionPreview:
        facts, dataset, name = await self._checked(node_id, self._validated(raw))
        rows = facts.number("numRows")
        return ActionPreview(
            summary=say("A copy job, which BigQuery does not bill, would make:"),
            items=[
                f"{dataset}.{name}"
                + ("" if rows is None else " · " + say("{count} rows", count=rows))
            ],
        )

    async def run(self, node_id: str | None, params: CopyTableParams) -> ActionResult:
        facts, dataset, name = await self._checked(node_id, params)
        try:
            await self._session.copy_table(
                (facts.project, facts.dataset, facts.name),
                (facts.project, dataset, name),
                location=facts.location or self._session.location,
            )
        except AdapterError as failure:
            if failure.error_kind != "config":
                raise
            raise _refusal(failure) from None
        return ActionResult(
            message=say("{name} created", name=name),
            reload_node_ids=[dataset_id(facts.project, dataset)],
            created_node_id=table_id(facts.project, dataset, name),
        )


class TableOptionsParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    description: str = Field(default="", max_length=16_384, title=N_("Description"))
    expires_at: datetime | None = Field(
        default=None,
        title=N_("Expires at"),
        description=N_("Empty: kept until dropped"),
    )
    labels: str = Field(
        default="",
        max_length=8_000,
        title=N_("Labels"),
        description=N_(
            "One key=value per line: lower-case letters, digits, dashes and underscores"
        ),
        json_schema_extra={"x-ui-multiline": True},
    )

    @field_validator("labels")
    @classmethod
    def label_lines(cls, value: str) -> str:
        labels_of(value)
        return value


def labels_of(text: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for line in text.splitlines():
        if not line.strip():
            continue
        key, _, value = line.strip().partition("=")
        key, value = key.strip(), value.strip()
        if not _LABEL_KEY.fullmatch(key) or not _LABEL_VALUE.fullmatch(value):
            raise ValueError(
                say('"{line}" is not a label BigQuery takes', line=line.strip())
            )
        pairs.append((key, value))
    if len({key for key, _ in pairs}) != len(pairs):
        raise ValueError(say("A label's key is given only once"))
    return pairs


def _options(params: TableOptionsParams) -> str:
    """Every option the form holds; an empty one is cleared with NULL."""
    parts = [
        f"description={text_literal(params.description) if params.description else 'NULL'}"
    ]
    if params.expires_at is None:
        parts.append("expiration_timestamp=NULL")
    else:
        moment = (
            params.expires_at
            if params.expires_at.tzinfo
            else params.expires_at.replace(tzinfo=UTC)
        )
        parts.append(
            f"expiration_timestamp=TIMESTAMP {text_literal(moment.astimezone(UTC).isoformat())}"
        )
    pairs = labels_of(params.labels)
    if pairs:
        parts.append(
            "labels=["
            + ", ".join(f"({text_literal(k)}, {text_literal(v)})" for k, v in pairs)
            + "]"
        )
    else:
        parts.append("labels=NULL")
    return ", ".join(parts)


class SetTableOptions(JsonAction[TableOptionsParams]):
    """A table's or a view's description, expiry and labels, set together."""

    name: ClassVar[str] = "set_table_options"
    title: ClassVar[str] = N_("Description, expiry and labels")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table", "view"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    params_model = TableOptionsParams

    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._session = session
        self._relation = BigqueryRelation(session)

    async def field_hints(self, node_id: str | None) -> FieldHints:
        try:
            facts = await _facts(self._relation, node_id)
        except ActionRefused:
            return FieldHints()
        values = {
            "description": str(facts.body.get("description") or ""),
            "labels": "\n".join(
                f"{key}={value}"
                for key, value in (facts.body.get("labels") or {}).items()
            ),
        }
        moment = facts.moment("expirationTime")
        if moment is not None:
            values["expires_at"] = moment.isoformat()
        return FieldHints(values=values)

    async def _checked(
        self, node_id: str | None, params: TableOptionsParams
    ) -> tuple[TableFacts, str]:
        facts = await _facts(self._relation, node_id)
        words = _ALTER.get(facts.type)
        if words is None:
            raise ActionRefused(
                "not_applicable", say("The options of this kind of table are set in the console")
            )
        statement = f"{words} {facts.path}\nSET OPTIONS({_options(params)})"
        await _rehearse(self._session, statement, facts.location)
        return facts, statement

    async def preview(
        self, node_id: str | None, raw: Mapping[str, Any]
    ) -> ActionPreview:
        _, statement = await self._checked(node_id, self._validated(raw))
        return ActionPreview(
            summary=say("BigQuery accepts this statement:"), items=[statement]
        )

    async def run(
        self, node_id: str | None, params: TableOptionsParams
    ) -> ActionResult:
        facts, statement = await self._checked(node_id, params)
        await _change(self._session, statement, facts.location)
        return ActionResult(
            message=say("{name} changed", name=facts.name),
            reload_node_ids=[dataset_id(facts.project, facts.dataset)],
        )


class CreateTableParams(BaseModel):
    # The designer is registered against this workflow, as PostgreSQL's is.
    model_config = ConfigDict(
        extra="forbid", json_schema_extra={"x-ui-workflow": "table-designer"}
    )

    definition: TableDefinition
    fingerprint: str = Field(min_length=1, max_length=64)


class CreateTable(JsonAction[CreateTableParams]):
    """Design a table, review its statement, then create it (D117, D486)."""

    name: ClassVar[str] = "create_table"
    title: ClassVar[str] = N_("Create table")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"schema"})
    acts_on: ClassVar[ActsOn] = "destination"
    requires: ClassVar[Access] = "structure"
    params_model = CreateTableParams

    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._design = BigqueryTableDesign(session, catalog)

    async def run(self, node_id: str | None, params: CreateTableParams) -> ActionResult:
        if node_id is None:
            raise ActionRefused(
                "not_applicable", say("Choose a dataset to create it in")
            )
        try:
            node = await self._design.create_table(
                node_id, params.definition, params.fingerprint
            )
        except DesignRefused as refused:
            raise ActionRefused(
                "conflict" if refused.problem.kind == "conflict" else "not_applicable",
                refused.problem.message,
            ) from None
        return ActionResult(
            message=say("{name} created", name=params.definition.name),
            reload_node_ids=[node_id],
            created_node_id=node.id,
        )


class LoadCsvParams(SharedLoadCsvParams):
    @field_validator("name")
    @classmethod
    def named_or_empty(cls, value: str) -> str:
        return value if value == "" else table_name(value)


class LoadCsv(FileAction[LoadCsvParams]):
    """A delimited file becomes a table of the dataset by one load job (D45, D488).

    Every column is STRING: a file states no types, and one read off its rows
    would depend on how many were looked at.
    """

    name: ClassVar[str] = "load_csv"
    title: ClassVar[str] = N_("Load from CSV")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"schema"})
    acts_on: ClassVar[ActsOn] = "destination"
    requires: ClassVar[Access] = "structure"
    params_model = LoadCsvParams

    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._catalog = catalog
        self._loads = BigqueryLoads(session, catalog, BigqueryRelation(session))

    async def run(self, node_id: str | None, params: LoadCsvParams, payload: FilePayload) -> ActionResult:
        if node_id is None or in_section(node_id):
            raise ActionRefused("not_applicable", say("Choose a dataset to load into"))
        where = named(node_id)
        if params.create_schema:
            dataset = await self._loads.create_grouping(params.schema_name)
        else:
            dataset = params.schema_name or node_id
            chosen = named(dataset)
            if chosen.dataset is None or chosen.table is not None or chosen.project != where.project:
                raise ActionRefused("not_applicable", say("Choose a dataset to load into"))
        name = file_table_name(params, payload, table_name)
        targets, rows = chosen_rows(await read_upload(payload), params, column_name)
        try:
            result = await self._loads.create_relation(
                CreateRelationRequest(
                    parent_node_id=dataset,
                    name=name,
                    columns=[NewColumn(name=target, type_code="text") for target in targets],
                    rows=rows,
                )
            )
        except ValueError as refused:
            raise ActionRefused("not_applicable", str(refused)) from None
        if not isinstance(result, RelationCreated):
            cell = result.cells[0]
            raise ActionRefused(
                "not_applicable",
                say("Row {row}, column {column}: that value cannot be read", row=cell.row + 1, column=cell.column),
            )
        return ActionResult(
            message=say("{name} created with {count} rows", name=name, count=result.inserted),
            reload_node_ids=[project_id(where.project), dataset] if params.create_schema else [dataset],
            created_node_id=result.node.id,
        )


class BigqueryActionType(ActionType, Protocol):
    def __call__(
        self, session: BigquerySession, catalog: BigqueryCatalog
    ) -> Action[Any]: ...


BIGQUERY_ACTION_TYPES: tuple[BigqueryActionType, ...] = (
    CreateDataset,
    CreateTable,
    LoadCsv,
    RenameTable,
    CopyTable,
    SetTableOptions,
    DropRelation,
    DropDataset,
)


class BigqueryActions:
    def __init__(self, session: BigquerySession, catalog: BigqueryCatalog) -> None:
        self._catalog = catalog
        self._actions = ActionSet(
            [action_type(session, catalog) for action_type in BIGQUERY_ACTION_TYPES]
        )

    def action(self, name: str) -> Action[Any]:
        return self._actions.get(name)

    async def all_actions(self) -> list[Action[Any]]:
        return list(self._actions)

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        if node_id is None or in_section(node_id):
            return []
        where = named(node_id)
        # A routine, a model and their folders are read, never changed here.
        if where.folder is not None:
            return []
        node = (await self._catalog.path_to(node_id))[-1]
        if isinstance(node, DirectoryNode):
            return [self._actions.get(CreateDataset.name)]
        if isinstance(node, SchemaNode):
            return self._actions.for_kind("schema")
        return self._actions.for_kind(node.kind)
