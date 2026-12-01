"""A Spanner table described in the adapter-neutral model (D528).

The model, the summary and the DDL, which is the database's DDL as Spanner
keeps it (`GET …/ddl`), cut to the table's own statements and its indexes'.
"""

import re

from app.adapters.content import ContentRequest, ContentResult, SqlContent
from app.adapters.protocol import NodeNotFound
from app.adapters.relation import (
    CandidateKey,
    CheckConstraint,
    Column,
    Constraint,
    ForeignKey,
    Index,
    PrimaryKey,
    RefAction,
    RelationModel,
)
from app.adapters.spanner.ids import named, table_id
from app.adapters.spanner.inspection import TableFacts, read_table
from app.adapters.spanner.representations import (
    DDL_REPRESENTATION,
    TABLE_REPRESENTATION,
)
from app.adapters.spanner.session import Gone, SpannerSession
from app.adapters.spanner.types import column_type
from app.adapters.spanner.vocabulary import column_type_options, index_methods
from app.adapters.summary import NodeSummary, RelationContents
from app.adapters.words import worded_titles
from app.core.translation import say

_RULES: dict[str, RefAction] = {"CASCADE": "cascade", "NO ACTION": "no_action", "RESTRICT": "restrict"}


def index_definition(facts: TableFacts, index_name: str) -> str:
    index = next(one for one in facts.indexes if one.name == index_name)
    quote = facts.dialect.quote
    parts = ", ".join(quote(name) + (" DESC" if order == "DESC" else "") for name, order in index.columns)
    words = "CREATE " + ("UNIQUE " if index.unique else "") + ("NULL_FILTERED " if index.null_filtered and not facts.dialect.postgres else "")
    text = f"{words}INDEX {quote(index.name)} ON {facts.path} ({parts})"
    if index.storing:
        text += (" INCLUDE (" if facts.dialect.postgres else " STORING (") + ", ".join(quote(name) for name in index.storing) + ")"
    return text


def _constraints(facts: TableFacts) -> list[Constraint]:
    found: list[Constraint] = []
    if facts.key:
        found.append(PrimaryKey(name="PRIMARY_KEY", columns=list(facts.key)))
    for key in facts.foreign_keys:
        found.append(
            ForeignKey(
                name=key.name,
                columns=key.columns,
                target_node_id=table_id(facts.instance, facts.database, key.target_schema, key.target_table),
                target_columns=key.target_columns,
                on_delete=_RULES.get(key.on_delete.upper(), "no_action"),
            )
        )
    for check in facts.checks:
        found.append(CheckConstraint(name=check.name, expression=check.expression))
    return found


def _indexes(facts: TableFacts) -> list[Index]:
    found: list[Index] = []
    if facts.key:
        found.append(
            Index(
                name="PRIMARY_KEY",
                method="primary_key",
                unique=True,
                primary=True,
                columns=list(facts.key),
                definition="PRIMARY KEY (" + ", ".join(facts.dialect.quote(name) for name in facts.key) + ")",
            )
        )
    for index in facts.indexes:
        found.append(
            Index(
                name=index.name,
                method="null_filtered" if index.null_filtered else "index",
                unique=index.unique,
                columns=[name for name, _ in index.columns],
                definition=index_definition(facts, index.name),
            )
        )
    return found


def model_of(node_id: str, facts: TableFacts) -> RelationModel:
    refused = say("A view's columns are its query's") if facts.is_view else None
    changeable = refused is None
    return RelationModel(
        node_id=node_id,
        schema_name=facts.schema,
        name=facts.name,
        kind="view" if facts.is_view else "table",
        persistence="permanent",
        columns=[
            Column(
                position=column.position,
                name=column.name,
                type=column_type(column.type),
                nullable=column.nullable,
                default=column.default,
                generated=column.generated,
            )
            for column in facts.columns
        ],
        constraints=[] if facts.is_view else _constraints(facts),
        indexes=[] if facts.is_view else _indexes(facts),
        column_changes_supported=changeable,
        column_changes_reason=refused,
        # No rename: Spanner renames a table but not a column (checked).
        column_operations=["add", "drop", "default", "nullability", "type"] if changeable else [],
        column_type_options=worded_titles(column_type_options(facts.dialect)) if changeable else [],
        index_changes_supported=changeable,
        index_changes_reason=refused,
        index_methods=worded_titles(index_methods(facts.dialect)) if changeable else [],
        constraint_changes_supported=changeable,
        constraint_changes_reason=refused,
        candidate_keys=_candidates(facts),
    )


def _candidates(facts: TableFacts) -> list[CandidateKey]:
    """What a foreign key may point at: the primary key and every unique index."""
    found = [CandidateKey(name="PRIMARY_KEY", columns=list(facts.key))] if facts.key else []
    found += [
        CandidateKey(name=index.name, columns=[name for name, _ in index.columns])
        for index in facts.indexes
        if index.unique
    ]
    return found


def interleave_caption(facts: TableFacts) -> str | None:
    if facts.row.parent is None:
        return None
    return say("Interleaved in {parent}", parent=facts.row.parent)


# A statement's subject: `CREATE TABLE x (`, `CREATE VIEW x`, `ALTER TABLE x`,
# `CREATE INDEX i ON x (`; the name possibly quoted and schema-qualified.
_NAME = r"((?:[`\"][^`\"]+[`\"]|[\w]+)(?:\.(?:[`\"][^`\"]+[`\"]|[\w]+))?)"
_SUBJECT = re.compile(
    r"^\s*(?:CREATE\s+(?:OR\s+REPLACE\s+)?(?:TABLE|VIEW)(?:\s+IF\s+NOT\s+EXISTS)?|ALTER\s+TABLE)\s+" + _NAME,
    re.IGNORECASE,
)
_INDEX = re.compile(r"^\s*CREATE\s+(?:UNIQUE\s+)?(?:NULL_FILTERED\s+)?INDEX\b.*?\bON\s+" + _NAME, re.IGNORECASE | re.DOTALL)


def _bare(name: str) -> str:
    return ".".join(part.strip('`"') for part in re.split(r"\.(?=(?:[^`\"]*[`\"][^`\"]*[`\"])*[^`\"]*$)", name))


def ddl_of(statements: list[str], facts: TableFacts) -> str:
    """The statements about this table: its own, then its indexes'."""
    wanted = facts.mutation_name
    if facts.dialect.postgres and facts.schema == "public":
        wanted_names = {wanted, f"public.{facts.name}"}
    else:
        wanted_names = {wanted}
    own: list[str] = []
    for statement in statements:
        subject = _SUBJECT.match(statement) or _INDEX.match(statement)
        if subject is not None and _bare(subject.group(1)) in wanted_names:
            own.append(statement.strip() + ";")
    return "\n\n".join(own)


class SpannerRelation:
    def __init__(self, session: SpannerSession) -> None:
        self._session = session

    @property
    def session(self) -> SpannerSession:
        return self._session

    async def facts(self, node_id: str) -> TableFacts:
        try:
            where = named(node_id)
        except ValueError:
            raise NodeNotFound(node_id) from None
        if where.database is None or where.schema is None or where.table is None:
            raise ValueError(
                say('"{node_id}" is not a table: expected instance.database.schema.table', node_id=node_id)
            )
        if await self._session.instance(where.instance) is None:
            raise NodeNotFound(node_id)
        try:
            facts = await read_table(self._session, where.instance, where.database, where.schema, where.table)
        except Gone:
            raise NodeNotFound(node_id) from None
        if facts is None:
            raise NodeNotFound(node_id)
        return facts

    async def relation_model(self, node_id: str) -> RelationModel:
        return model_of(node_id, await self.facts(node_id))

    async def relation_models_for_nodes(self, node_ids: list[str]) -> list[RelationModel]:
        models = []
        for node_id in node_ids:
            try:
                models.append(await self.relation_model(node_id))
            except (NodeNotFound, ValueError):
                continue
        return models

    async def node_summary(self, node_id: str) -> NodeSummary:
        facts = await self.facts(node_id)
        model = model_of(node_id, facts)
        return NodeSummary(
            node_id=node_id,
            name=facts.name,
            kind="view" if facts.is_view else "table",
            representations=worded_titles([TABLE_REPRESENTATION, DDL_REPRESENTATION]),
            contents=RelationContents(
                relation_kind=model.kind,
                schema_name=facts.schema,
                comment=interleave_caption(facts),
                columns=len(model.columns),
                indexes=len(facts.indexes),
                constraints=len(model.constraints),
            ),
        )

    async def read_content(self, request: ContentRequest) -> ContentResult:
        if request.representation != "sql":
            raise ValueError(
                say(
                    'This Spanner source does not offer the "{representation}" content representation',
                    representation=request.representation,
                )
            )
        facts = await self.facts(request.node_id)
        statements = await self._session.ddl(facts.instance, facts.database)
        return SqlContent(text=ddl_of(statements, facts))
