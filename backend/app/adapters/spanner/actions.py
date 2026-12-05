"""What a Spanner source can be asked to do from its catalog (D9, D532, D533).

Spanner keeps every structure change at once and no change of structure can be
rolled back, so nothing here is rehearsed: a preview says what will be sent,
and what Spanner would refuse because of what else is there is said first.
"""

from collections.abc import AsyncIterator, Mapping, Sequence
from typing import Any, ClassVar, Literal, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.actions import (
    Action,
    ActionDownload,
    ActionDownloadMetadata,
    ActionOffers,
    ActionPreview,
    ActionRefused,
    ActionResult,
    ActionSet,
    ActionType,
    ActionUnavailability,
    ActsOn,
    FileAction,
    FilePayload,
    JsonAction,
    NodeReplacement,
)
from app.adapters.catalog import (
    DirectoryNode,
    NodeKind,
    SchemaNode,
    TableNode,
    ViewNode,
)
from app.adapters.csv_load import LoadCsvParams as SharedLoadCsvParams
from app.adapters.csv_load import chosen_rows, read_upload
from app.adapters.csv_load import table_name as file_table_name
from app.adapters.model_code import DIALECT_SUFFIX, DIALECT_TITLE, CodeDialect, render
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.relation import RelationModel
from app.adapters.relation_changes import (
    CreateRelationRequest,
    NewColumn,
    RelationCreated,
)
from app.adapters.spanner.backup_actions import (
    BACKUP_ACTION_TYPES,
    ON_BACKUP,
    CreateBackup,
)
from app.adapters.spanner.backups import refusal_here
from app.adapters.spanner.catalog import SpannerCatalog
from app.adapters.spanner.columns import checked_name
from app.adapters.spanner.design import SpannerTableDesign
from app.adapters.spanner.ids import (
    Named,
    database_id,
    in_backups,
    in_schedules,
    instance_id,
    named,
    schema_id,
    table_id,
)
from app.adapters.spanner.inspection import TableFacts, relation_rows, schema_names
from app.adapters.spanner.new_tables import SpannerNewTables
from app.adapters.spanner.options import DATABASE
from app.adapters.spanner.relation import SpannerRelation
from app.adapters.spanner.reports import in_section
from app.adapters.spanner.schedule_actions import (
    ON_SCHEDULE,
    SCHEDULE_ACTION_TYPES,
    CreateBackupSchedule,
)
from app.adapters.spanner.session import Gone, SpannerSession, database_path
from app.adapters.spanner.sql import Dialect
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
            made_node_ids=[node.id],
        )


def _refusal(failure: AdapterError | Gone) -> ActionRefused:
    if isinstance(failure, Gone):
        return ActionRefused("not_applicable", say("Spanner no longer has it"))
    return ActionRefused("not_applicable", failure.message)


async def _ddl(session: SpannerSession, instance: str, database: str, statements: list[str]) -> None:
    """A structure change, Spanner's refusal said as the action's."""
    try:
        await session.update_ddl(instance, database, statements)
    except Gone as gone:
        raise _refusal(gone) from None
    except AdapterError as failure:
        if failure.error_kind != "config":
            raise
        raise _refusal(failure) from None


def _where(node_id: str | None) -> Named:
    if node_id is None or in_section(node_id):
        raise ActionRefused("not_applicable", say("Choose a database"))
    try:
        return named(node_id)
    except ValueError:
        raise ActionRefused("not_applicable", say("Choose a database")) from None


def _database_of(node_id: str | None) -> tuple[str, str]:
    where = _where(node_id)
    if where.database is None or where.schema is not None:
        raise ActionRefused("not_applicable", say("Choose a database"))
    return where.instance, where.database


async def _facts(relation: SpannerRelation, node_id: str | None) -> TableFacts:
    if node_id is None or in_section(node_id):
        raise ActionRefused("not_applicable", say("Choose a table"))
    try:
        return await relation.facts(node_id)
    except (NodeNotFound, ValueError):
        raise ActionRefused("not_applicable", say("Choose a table")) from None


def _database_name(value: str) -> str:
    if DATABASE.fullmatch(value) is None:
        raise ValueError(say('"{name}" is not a Spanner database id', name=value))
    return value


def _plain_name(value: str) -> str:
    return checked_name(value)


class CreateDatabaseParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        title=N_("Name"),
        description=N_("2 to 30 lowercase letters, digits, underscores and hyphens, starting with a letter"),
    )
    dialect: Literal["google", "postgres"] = Field(
        default="google",
        title=N_("Dialect"),
        description=N_("The SQL the database speaks; it cannot be changed later"),
        json_schema_extra={
            "x-ui-choices": [
                {"value": "google", "label": N_("GoogleSQL")},
                {"value": "postgres", "label": N_("PostgreSQL")},
            ]
        },
    )

    _check = field_validator("name")(_database_name)


class CreateDatabase(JsonAction[CreateDatabaseParams]):
    """A database in an instance, in the dialect chosen (D533)."""

    name: ClassVar[str] = "create_database"
    title: ClassVar[str] = N_("New database")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"directory"})
    acts_on: ClassVar[ActsOn] = "level"
    requires: ClassVar[Access] = "structure"
    params_model = CreateDatabaseParams

    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._session = session

    async def run(self, node_id: str | None, params: CreateDatabaseParams) -> ActionResult:
        where = _where(node_id)
        if where.database is not None:
            raise ActionRefused("not_applicable", say("A database is made in an instance"))
        if await self._session.instance(where.instance) is None:
            raise ActionRefused("not_applicable", say("Spanner no longer has it"))
        if await self._session.database(where.instance, params.name) is not None:
            raise ActionRefused("conflict", say('Something called "{name}" is already there', name=params.name))
        project = await self._session.project()
        body: dict[str, Any] = (
            {"createStatement": f'CREATE DATABASE "{params.name}"', "databaseDialect": "POSTGRESQL"}
            if params.dialect == "postgres"
            else {"createStatement": f"CREATE DATABASE `{params.name}`"}
        )
        try:
            operation = await self._session.call("POST", f"/projects/{project}/instances/{where.instance}/databases", body=body)
            await self._session.operation(operation)
        except (AdapterError, Gone) as failure:
            if isinstance(failure, AdapterError) and failure.error_kind != "config":
                raise
            raise _refusal(failure) from None
        return ActionResult(
            message=say("Database {name} created", name=params.name),
            reload_node_ids=[instance_id(where.instance)],
            made_node_ids=[database_id(where.instance, params.name)],
        )


class DropDatabaseParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DropDatabase(JsonAction[DropDatabaseParams]):
    """Drop a database and everything in it, once what it holds was said (D533).

    Spanner refuses while the database's drop protection is on (checked); the
    preview says so instead of trying.
    """

    name: ClassVar[str] = "drop_database"
    title: ClassVar[str] = N_("Drop database")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"directory"})
    acts_on: ClassVar[ActsOn] = "node"
    destructive: ClassVar[bool] = True
    requires: ClassVar[Access] = "structure"
    params_model = DropDatabaseParams

    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._session = session

    async def _preview(self, node_id: str | None) -> ActionPreview:
        instance, database = _database_of(node_id)
        body = await self._session.database(instance, database)
        if body is None:
            raise ActionRefused("not_applicable", say("Spanner no longer has it"))
        if body.get("enableDropProtection"):
            return ActionPreview(
                summary=say("Drop protection is on for {name}; turn it off in Google Cloud first", name=database),
                blocked=True,
            )
        rows = await relation_rows(self._session, instance, database)
        tables = sum(1 for row in rows if not row.is_view)
        views = len(rows) - tables
        items = [
            line
            for count, line in (
                (tables, say("{count} tables and their rows", count=tables)),
                (views, say("{count} views", count=views)),
            )
            if count
        ]
        if not items:
            return ActionPreview(summary=say("Database {name} is empty", name=database))
        return ActionPreview(
            summary=say("What dropping {name} would do:", name=database),
            items=[say("Drop {what}", what=line) for line in items],
        )

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        self._validated(raw)
        return await self._preview(node_id)

    async def run(self, node_id: str | None, params: DropDatabaseParams) -> ActionResult:
        preview = await self._preview(node_id)
        if preview.blocked:
            raise ActionRefused("not_applicable", preview.summary)
        instance, database = _database_of(node_id)
        project = await self._session.project()
        try:
            await self._session.call("DELETE", f"/{database_path(project, instance, database)}")
        except (AdapterError, Gone) as failure:
            if isinstance(failure, AdapterError) and failure.error_kind != "config":
                raise
            raise _refusal(failure) from None
        return ActionResult(
            message=say("Database {name} dropped", name=database),
            reload_node_ids=[instance_id(instance)],
        )


class CreateSchemaParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(title=N_("Name"))

    _check = field_validator("name")(_plain_name)


class CreateSchema(JsonAction[CreateSchemaParams]):
    """A named schema in a database, beside its own (D533)."""

    name: ClassVar[str] = "create_schema"
    title: ClassVar[str] = N_("New schema")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"directory"})
    acts_on: ClassVar[ActsOn] = "level"
    requires: ClassVar[Access] = "structure"
    params_model = CreateSchemaParams

    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._session = session

    async def run(self, node_id: str | None, params: CreateSchemaParams) -> ActionResult:
        instance, database = _database_of(node_id)
        dialect = Dialect.of(await self._session.dialect(instance, database))
        taken = await schema_names(self._session, instance, database)
        if params.name.lower() in {name.lower() for name in taken}:
            raise ActionRefused("conflict", say('Schema "{name}" already exists', name=params.name))
        await _ddl(self._session, instance, database, [f"CREATE SCHEMA {dialect.quote(params.name)}"])
        return ActionResult(
            message=say("Schema {name} created", name=params.name),
            reload_node_ids=[database_id(instance, database)],
            made_node_ids=[schema_id(instance, database, params.name)],
        )


class DropSchemaParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DropSchema(JsonAction[DropSchemaParams]):
    """Drop an empty named schema; Spanner drops none that still holds anything (checked)."""

    name: ClassVar[str] = "drop_schema"
    title: ClassVar[str] = N_("Drop schema")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"schema"})
    acts_on: ClassVar[ActsOn] = "group"
    destructive: ClassVar[bool] = True
    requires: ClassVar[Access] = "structure"
    params_model = DropSchemaParams

    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._session = session

    def _place(self, node_id: str | None) -> tuple[str, str, str]:
        where = _where(node_id)
        if where.database is None or where.schema is None or where.table is not None:
            raise ActionRefused("not_applicable", say("Choose a schema"))
        if where.schema in ("", "public"):
            raise ActionRefused("not_applicable", say("A database keeps its own schema"))
        return where.instance, where.database, where.schema

    async def _preview(self, node_id: str | None) -> ActionPreview:
        instance, database, schema = self._place(node_id)
        held = [row.name for row in await relation_rows(self._session, instance, database) if row.schema == schema]
        if held:
            return ActionPreview(
                summary=say("Spanner drops a schema only when it is empty; drop what it holds first:"),
                items=sorted(held, key=str.lower),
                blocked=True,
            )
        return ActionPreview(summary=say("Schema {name} is empty", name=schema))

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        self._validated(raw)
        return await self._preview(node_id)

    async def run(self, node_id: str | None, params: DropSchemaParams) -> ActionResult:
        preview = await self._preview(node_id)
        if preview.blocked:
            raise ActionRefused("not_applicable", preview.summary)
        instance, database, schema = self._place(node_id)
        dialect = Dialect.of(await self._session.dialect(instance, database))
        await _ddl(self._session, instance, database, [f"DROP SCHEMA {dialect.quote(schema)}"])
        return ActionResult(
            message=say("Schema {name} dropped", name=schema),
            reload_node_ids=[database_id(instance, database)],
        )


class RenameTableParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    new_name: str = Field(title=N_("New name"), json_schema_extra={"x-ui-purpose": "node-name"})

    _check = field_validator("new_name")(_plain_name)


class RenameTable(JsonAction[RenameTableParams]):
    """`ALTER TABLE … RENAME TO` (D533).

    GoogleSQL names the new name with its schema (checked: a bare name is not
    found). Spanner's PostgreSQL takes only a bare name and moves the table into
    `public` (checked, real and emulator), so a table of a named schema is not
    renamed there.
    """

    name: ClassVar[str] = "rename_relation"
    title: ClassVar[str] = N_("Rename")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    params_model = RenameTableParams

    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._session = session
        self._relation = relation

    async def _checked(self, node_id: str | None, params: RenameTableParams) -> tuple[TableFacts, str]:
        facts = await _facts(self._relation, node_id)
        if facts.is_view:
            raise ActionRefused("not_applicable", say("Spanner renames a table, not a view"))
        dialect = facts.dialect
        if dialect.postgres and facts.schema != dialect.default_schema:
            raise ActionRefused(
                "not_applicable",
                say("Spanner's PostgreSQL would move the table out of its schema; rename it in the console"),
            )
        if params.new_name == facts.name:
            raise ActionRefused("conflict", say("The relation already has that name"))
        rows = await relation_rows(self._session, facts.instance, facts.database)
        if any(row.schema == facts.schema and row.name.lower() == params.new_name.lower() for row in rows):
            raise ActionRefused(
                "conflict",
                say('{schema} already has a relation named "{name}"', schema=facts.schema or facts.database, name=params.new_name),
            )
        return facts, f"ALTER TABLE {facts.path} RENAME TO {dialect.path(facts.schema, params.new_name)}"

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        _, statement = await self._checked(node_id, self._validated(raw))
        return ActionPreview(summary=say("This statement will be sent to Spanner:"), items=[statement])

    async def run(self, node_id: str | None, params: RenameTableParams) -> ActionResult:
        facts, statement = await self._checked(node_id, params)
        await _ddl(self._session, facts.instance, facts.database, [statement])
        parent = _parent_id(facts)
        return ActionResult(
            message=say("Renamed to {name}", name=params.new_name),
            reload_node_ids=[parent],
            replacement=NodeReplacement(
                old_node_id=table_id(facts.instance, facts.database, facts.schema, facts.name),
                new_node_id=table_id(facts.instance, facts.database, facts.schema, params.new_name),
                title=params.new_name,
            ),
        )


def _parent_id(facts: TableFacts) -> str:
    return schema_id(facts.instance, facts.database, facts.schema)


class DropRelationParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DropRelation(JsonAction[DropRelationParams]):
    """Drop tables and views with their indexes, in one batch of DDL (D533).

    Spanner drops no table that still has indexes, interleaved tables or a
    foreign key of another table pointing at it (checked), so its indexes go
    first, a child before its parent, and a table something outside the
    selection still needs is refused before anything is sent.
    """

    name: ClassVar[str] = "drop_relation"
    title: ClassVar[str] = N_("Drop")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"table", "view"})
    acts_on: ClassVar[ActsOn] = "node"
    destructive: ClassVar[bool] = True
    requires: ClassVar[Access] = "structure"
    bulk: ClassVar[bool] = True
    params_model = DropRelationParams

    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._session = session
        self._relation = relation

    async def run(self, node_id: str | None, params: DropRelationParams) -> ActionResult:
        return await self._drop([node_id])

    async def perform_on_set(self, node_ids: Sequence[str], raw: Mapping[str, Any]) -> ActionResult:
        self._validated(raw)
        return await self._drop(list(node_ids))

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        self._validated(raw)
        return _preview(await self._planned([node_id]))

    async def preview_on_set(self, node_ids: Sequence[str], raw: Mapping[str, Any]) -> ActionPreview:
        self._validated(raw)
        return _preview(await self._planned(list(node_ids)))

    async def _planned(self, node_ids: Sequence[str | None]) -> list[tuple[TableFacts, list[str]]]:
        if len(set(node_ids)) != len(node_ids):
            raise ActionRefused("not_applicable", say("A relation may be dropped only once"))
        chosen = [await _facts(self._relation, node_id) for node_id in node_ids]
        places = {(facts.instance, facts.database) for facts in chosen}
        if len(places) != 1:
            raise ActionRefused("not_applicable", say("Relations of one database are dropped together"))
        instance, database = places.pop()
        names = {(facts.schema, facts.name) for facts in chosen}
        # What else points at each: an interleaved child, another table's foreign key.
        needs: dict[tuple[str, str], set[tuple[str, str]]] = {name: set() for name in names}
        for row in await relation_rows(self._session, instance, database):
            if row.is_view:
                continue
            here = (row.schema, row.name)
            if row.parent is not None and (row.schema, row.parent) in needs:
                needs[(row.schema, row.parent)].add(here)
            other = next((facts for facts in chosen if (facts.schema, facts.name) == here), None)
            if other is None:
                other = await self._relation.facts(table_id(instance, database, row.schema, row.name))
            for key in other.foreign_keys:
                target = (key.target_schema, key.target_table)
                if target in needs and target != here:
                    needs[target].add(here)
        for target, holders in needs.items():
            outside = sorted(".".join(part for part in holder if part) for holder in holders - names)
            if outside:
                raise ActionRefused(
                    "not_applicable",
                    say("{name} is still needed by {others}; drop them first", name=target[1], others=", ".join(outside)),
                )
        ordered: list[TableFacts] = []
        left = {(facts.schema, facts.name): facts for facts in chosen}
        while left:
            # A relation nothing left in the selection needs goes first.
            ready = [name for name in left if not (needs[name] & set(left))] or list(left)
            for name in sorted(ready):
                ordered.append(left.pop(name))
        planned = []
        for facts in ordered:
            dialect = facts.dialect
            if facts.is_view:
                planned.append((facts, [f"DROP VIEW {facts.path}"]))
                continue
            statements = [f"DROP INDEX {dialect.path(facts.schema, index.name)}" for index in facts.indexes]
            planned.append((facts, [*statements, f"DROP TABLE {facts.path}"]))
        return planned

    async def _drop(self, node_ids: Sequence[str | None]) -> ActionResult:
        planned = await self._planned(node_ids)
        first = planned[0][0]
        await _ddl(self._session, first.instance, first.database, [one for _, statements in planned for one in statements])
        return ActionResult(
            message=(
                say("{name} dropped", name=first.name)
                if len(planned) == 1
                else say("{count} relations dropped", count=len(planned))
            ),
            reload_node_ids=[*sorted({_parent_id(facts) for facts, _ in planned})],
        )


def _preview(planned: Sequence[tuple[TableFacts, list[str]]]) -> ActionPreview:
    statements = [one for _, group in planned for one in group]
    if len(planned) == 1:
        return ActionPreview(
            summary=say("What dropping {name} would do:", name=planned[0][0].name),
            items=statements,
        )
    return ActionPreview(
        summary=say("Spanner keeps each statement as it goes; these are sent together:"),
        items=statements,
    )


class LoadCsvParams(SharedLoadCsvParams):
    @field_validator("name")
    @classmethod
    def named_or_empty(cls, value: str) -> str:
        return value if value == "" else checked_name(value)


class LoadCsv(FileAction[LoadCsvParams]):
    """A delimited file becomes a table keyed by its first column (D45, D533).

    Every column is STRING: a file states no types, and one read off its rows
    would depend on how many were looked at.
    """

    name: ClassVar[str] = "load_csv"
    title: ClassVar[str] = N_("Load from CSV")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"schema"})
    acts_on: ClassVar[ActsOn] = "destination"
    requires: ClassVar[Access] = "structure"
    params_model = LoadCsvParams

    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._tables = SpannerNewTables(session, catalog)

    async def run(self, node_id: str | None, params: LoadCsvParams, payload: FilePayload) -> ActionResult:
        where = _where(node_id)
        if node_id is None or where.database is None or where.table is not None:
            raise ActionRefused("not_applicable", say("Choose a database or a schema to load into"))
        if params.create_schema or params.schema_name not in ("", node_id):
            raise ActionRefused("not_applicable", say("A file is loaded into the schema it was asked of"))
        name = file_table_name(params, payload, checked_name)
        targets, rows = chosen_rows(await read_upload(payload), params, checked_name)
        try:
            result = await self._tables.create_relation(
                CreateRelationRequest(
                    parent_node_id=node_id,
                    name=name,
                    columns=[NewColumn(name=target, type_code="string") for target in targets],
                    rows=rows,
                )
            )
        except ValueError as refused:
            raise ActionRefused("not_applicable", str(refused)) from None
        if not isinstance(result, RelationCreated):
            cell = result.cells[0]
            if cell.column == targets[0]:
                raise ActionRefused(
                    "not_applicable",
                    say(
                        "Line {row}: {key}, the key, is empty or held by an earlier line",
                        row=cell.row + 1,
                        key=targets[0],
                    ),
                )
            raise ActionRefused(
                "not_applicable",
                say("Row {row}, column {column}: that value cannot be read", row=cell.row + 1, column=cell.column),
            )
        return ActionResult(
            message=say("{name} created with {count} rows, keyed by {key}", name=name, count=result.inserted, key=targets[0]),
            reload_node_ids=[node_id],
            made_node_ids=[result.node.id],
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
    """The model of what was selected, written as code (D73); a database or a
    schema stands for its tables and views."""

    name: ClassVar[str] = "describe_model"
    title: ClassVar[str] = N_("Model as code")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"directory", "schema", "table", "view"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "read"
    bulk: ClassVar[bool] = True
    params_model = DescribeModelParams

    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._catalog = catalog
        self._relation = relation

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
        stem = node_ids[0].rsplit(".", 1)[-1] if len(node_ids) == 1 else "model"
        return ActionDownload(
            metadata=ActionDownloadMetadata(
                filename=f"{stem or 'model'}{DIALECT_SUFFIX[params.dialect]}",
                media_type="text/plain; charset=utf-8",
                size_bytes=len(body),
            ),
            body=_one_chunk(body),
        )

    async def _models(self, node_ids: Sequence[str]) -> list[RelationModel]:
        gathered: dict[str, RelationModel] = {}
        for node_id in node_ids:
            if in_section(node_id):
                raise ActionRefused("not_applicable", say("A report has no model to write out"))
            node = (await self._catalog.path_to(node_id))[-1]
            where = named(node_id)
            if isinstance(node, DirectoryNode) and where.database is not None:
                # A database stands for the tables of every schema in it.
                relations = [
                    child.id
                    for schema in await self._catalog.list_children(node_id)
                    for child in await self._catalog.list_children(schema.id)
                    if isinstance(child, TableNode | ViewNode)
                ]
            elif isinstance(node, SchemaNode):
                relations = [
                    child.id for child in await self._catalog.list_children(node_id) if isinstance(child, TableNode | ViewNode)
                ]
            elif isinstance(node, TableNode | ViewNode):
                relations = [node.id]
            else:
                raise ActionRefused("not_applicable", say("{name} has no model to write out", name=node.name))
            for relation_id in relations:
                if relation_id not in gathered:
                    gathered[relation_id] = await self._relation.relation_model(relation_id)
        return list(gathered.values())


async def _one_chunk(body: bytes) -> AsyncIterator[bytes]:
    yield body


class SpannerActionType(ActionType, Protocol):
    def __call__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> Action[Any]: ...


SPANNER_ACTION_TYPES: tuple[SpannerActionType, ...] = (
    CreateDatabase,
    CreateSchema,
    CreateTable,
    LoadCsv,
    RenameTable,
    DropRelation,
    DropSchema,
    DropDatabase,
    DescribeModel,
    *BACKUP_ACTION_TYPES,
    *SCHEDULE_ACTION_TYPES,
)
# By level: an instance makes databases, a database makes schemas and is
# dropped, a schema holds tables; the database's own schema is not dropped.
_ON_INSTANCE = frozenset({CreateDatabase.name})
_ON_DATABASE = frozenset(
    {CreateSchema.name, DropDatabase.name, DescribeModel.name, CreateBackup.name, CreateBackupSchedule.name}
)
# What an instance that keeps no backups cannot be asked for on a database (D541, D542).
_BACKING_UP = frozenset({CreateBackup.name, CreateBackupSchedule.name})


class SpannerActions:
    def __init__(self, session: SpannerSession, catalog: SpannerCatalog, relation: SpannerRelation) -> None:
        self._session = session
        self._catalog = catalog
        self._actions = ActionSet([action_type(session, catalog, relation) for action_type in SPANNER_ACTION_TYPES])

    def action(self, name: str) -> Action[Any]:
        return self._actions.get(name)

    async def all_actions(self) -> list[Action[Any]]:
        return list(self._actions)

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        return list((await self.action_offers(node_id)).actions)

    async def action_offers(self, node_id: str | None) -> ActionOffers:
        """What a node offers; a database of an instance with no backups says why it has none (D541)."""
        if node_id is None or in_section(node_id):
            return ActionOffers([])
        node = (await self._catalog.path_to(node_id))[-1]
        actions = self._actions.for_kind(node.kind)
        if in_backups(node_id) is not None:
            return ActionOffers([action for action in actions if action.name in ON_BACKUP])
        kept = in_schedules(node_id)
        if kept is not None:
            wanted = ON_SCHEDULE if kept.schedule is not None else frozenset({CreateBackupSchedule.name})
            return ActionOffers([action for action in actions if action.name in wanted])
        if isinstance(node, DirectoryNode) and named(node_id).database is None:
            return ActionOffers([action for action in actions if action.name in _ON_INSTANCE])
        if isinstance(node, DirectoryNode):
            offered = [action for action in actions if action.name in _ON_DATABASE]
            reason = refusal_here(self._session, await self._session.instance(named(node_id).instance))
            if reason is None:
                return ActionOffers(offered)
            return ActionOffers(
                [action for action in offered if action.name not in _BACKING_UP],
                [ActionUnavailability(name=name, reason=reason) for name in sorted(_BACKING_UP)],
            )
        return ActionOffers(self._available(node_id, node, actions))

    def _available(self, node_id: str, node: Any, actions: list[Action[Any]]) -> list[Action[Any]]:
        if isinstance(node, SchemaNode) and named(node_id).schema in ("", "public"):
            return [action for action in actions if action.name != DropSchema.name]
        return actions
