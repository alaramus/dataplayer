"""A relation's DDL, as the server itself writes it.

`SHOW CREATE TABLE` rather than a statement put together from the catalog: the
server's own text carries the engine, the character set, the defaults and the
AUTO_INCREMENT that a reconstruction leaves out, and it is what a person
pastes into another MySQL.
"""

import textwrap

from app.adapters.content import ContentRequest, ContentResult, SqlContent
from app.adapters.mysql.relation import MysqlRelation
from app.adapters.mysql.reports import Definition, definition_for, report_for
from app.adapters.mysql.session import MysqlSession
from app.adapters.mysql.sql import SQL, Identifier
from app.adapters.protocol import NodeNotFound
from app.core.translation import say

MAX_DDL_BYTES = 256 * 1024

# Whether the object is there, asked before SHOW CREATE so a missing one is a
# missing node rather than an error number per kind.
_EXISTS = {
    "FUNCTION": "SELECT 1 FROM information_schema.ROUTINES"
    " WHERE ROUTINE_SCHEMA = %s AND ROUTINE_NAME = %s AND ROUTINE_TYPE = 'FUNCTION'",
    "PROCEDURE": "SELECT 1 FROM information_schema.ROUTINES"
    " WHERE ROUTINE_SCHEMA = %s AND ROUTINE_NAME = %s AND ROUTINE_TYPE = 'PROCEDURE'",
    "TRIGGER": "SELECT 1 FROM information_schema.TRIGGERS"
    " WHERE TRIGGER_SCHEMA = %s AND TRIGGER_NAME = %s",
    "EVENT": "SELECT 1 FROM information_schema.EVENTS WHERE EVENT_SCHEMA = %s AND EVENT_NAME = %s",
}
_SHOW = {
    "FUNCTION": "SHOW CREATE FUNCTION {}",
    "PROCEDURE": "SHOW CREATE PROCEDURE {}",
    "TRIGGER": "SHOW CREATE TRIGGER {}",
    "EVENT": "SHOW CREATE EVENT {}",
}
# The column SHOW CREATE writes the statement in, per kind.
_WRITTEN_IN = {
    "FUNCTION": "Create Function",
    "PROCEDURE": "Create Procedure",
    "TRIGGER": "SQL Original Statement",
    "EVENT": "Create Event",
}


class MysqlContent:
    def __init__(self, session: MysqlSession, relation: MysqlRelation) -> None:
        self._session = session
        self._relation = relation

    async def read_content(self, request: ContentRequest) -> ContentResult:
        if request.representation != "sql":
            raise ValueError(
                say(
                    'This MySQL source does not offer the "{representation}" content representation',
                    representation=request.representation,
                )
            )
        report = report_for(request.node_id)
        if report is not None:
            # What the report runs, as it is written here, without the
            # indentation of the Python file it lives in.
            written = report.statement_for(await self._session.profile())
            return SqlContent(text=textwrap.dedent(written).strip())
        definition = definition_for(request.node_id)
        if definition is not None:
            return await self._definition(request.node_id, definition)
        # Confirms the relation is there, and says so as a missing node.
        facts = await self._relation.facts(request.node_id, structure=False)
        statement = SQL("SHOW CREATE TABLE {}").format(Identifier(facts.schema, facts.name))
        rows = await self._session.query(statement.text())
        row = rows[0]
        return _limited(str(row.get("Create View") or row.get("Create Table") or ""))

    async def _definition(self, node_id: str, definition: Definition) -> ContentResult:
        """A routine's, a trigger's or an event's statement, as SHOW CREATE
        writes it (D543)."""
        named = (definition.database, definition.name)
        if not await self._session.query(_EXISTS[definition.kind], named):
            raise NodeNotFound(node_id)
        statement = SQL(_SHOW[definition.kind]).format(Identifier(*named))
        rows = await self._session.query(statement.text())
        written = rows[0].get(_WRITTEN_IN[definition.kind]) if rows else None
        if written is None:
            # MySQL leaves a routine's body out for whoever neither defined it
            # nor may read every routine.
            return SqlContent(
                text="",
                notice=say("The server does not show this definition to the account this connection uses."),
            )
        return _limited(str(written))


def _limited(ddl: str) -> ContentResult:
    encoded = ddl.encode()
    truncated = len(encoded) > MAX_DDL_BYTES
    text = encoded[:MAX_DDL_BYTES].decode(errors="ignore") if truncated else ddl
    return SqlContent(
        text=text + ";" if not truncated else text,
        truncated=truncated,
        notice=(
            say("This DDL is larger than 256 KB; only its beginning is shown.")
            if truncated
            else None
        ),
    )
