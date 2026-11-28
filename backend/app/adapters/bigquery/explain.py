"""Explain: what BigQuery says about a statement before it runs (D485).

A dry run, which is free: the statement's type, the bytes it would process
and bill, its location, its result's columns and the tables it reads. The
stages of a plan exist only for a finished job, and running one to plan it
would bill it, so they are not read here.
"""

from typing import Any

from app.adapters.bigquery.cost import billed, cost_text
from app.adapters.bigquery.query import LABEL, diagnostic_of, values_of
from app.adapters.bigquery.session import BigquerySession, Gone
from app.adapters.bigquery.statements import prepare
from app.adapters.bigquery.types import sql_of
from app.adapters.protocol import AdapterError
from app.adapters.query import ExplainNode, ExplainRequest, ExplainResult
from app.core.translation import say


def _table(reference: dict[str, Any]) -> str:
    return ".".join(str(reference.get(key) or "") for key in ("projectId", "datasetId", "tableId"))


class BigqueryExplain:
    def __init__(self, session: BigquerySession) -> None:
        self._session = session

    async def explain(self, request: ExplainRequest) -> ExplainResult:
        statements = prepare(request.text).statements
        if len(statements) != 1:
            raise ValueError(say("Explain takes one statement"))
        statement = statements[0]
        if statement.kind == "explain":
            raise ValueError(say("This is already an Explain"))
        if statement.refused is not None:
            raise ValueError(statement.refused)
        try:
            _, answer = await self._session.insert_job(
                statement.text,
                values_of(request.parameters, statement.parameters),
                location=None,
                job_label=LABEL,
                dry=True,
            )
        except AdapterError as failure:
            if failure.error_kind != "config":
                raise
            raise ValueError(diagnostic_of("invalidQuery", failure.message).message) from None
        except Gone as gone:
            raise ValueError(diagnostic_of("notFound", str(gone)).message) from None
        stats = (answer.get("statistics") or {}).get("query") or {}
        processed = int(stats.get("totalBytesProcessed") or 0)
        tables = [one for one in stats.get("referencedTables") or [] if isinstance(one, dict)]
        would_bill = billed(processed, len(tables) or 1)
        kind = str(stats.get("statementType") or statement.kind.upper())
        location = str((answer.get("jobReference") or {}).get("location") or "")
        schema = [one for one in (stats.get("schema") or {}).get("fields") or [] if isinstance(one, dict)]
        details = {
            say("Bytes processed"): str(processed),
            say("Would bill"): cost_text(self._session.options, would_bill),
            say("Location"): location,
        }
        if schema:
            details[say("Columns")] = ", ".join(f"{one.get('name')} {sql_of(one)}" for one in schema)
        children = [
            ExplainNode(id=f"0.{index}", kind="READ", label=say("Read {table}", table=_table(one)), relation=_table(one))
            for index, one in enumerate(tables)
        ]
        plan = ExplainNode(id="0", kind=kind, label=kind, details=details, children=children)
        raw = "\n".join(
            [f"{kind}", *(f"  {key}: {value}" for key, value in details.items()), *(f"  READ {_table(one)}" for one in tables)]
        )
        return ExplainResult(plan=plan, raw=raw)
