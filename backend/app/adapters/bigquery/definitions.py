"""A dataset's routines and models written as the statement that makes them (D486).

Neither is changed here. A routine's DDL is written back from `routines.get`,
which keeps the body, the arguments and the return type (*checked*). A model
keeps what it is and what it reads, not the query it was trained on, so its
DDL says so: the `AS SELECT …` cannot be given back.
"""

from typing import Any

from app.adapters.bigquery.types import quoted
from app.core.translation import say


def type_text(data_type: dict[str, Any] | None) -> str:
    """A `StandardSqlDataType` written as GoogleSQL writes it."""
    if not isinstance(data_type, dict):
        return "ANY TYPE"
    kind = str(data_type.get("typeKind") or "")
    if kind == "ARRAY":
        return f"ARRAY<{type_text(data_type.get('arrayElementType'))}>"
    if kind == "STRUCT":
        fields = (data_type.get("structType") or {}).get("fields") or []
        inner = ", ".join(f"{quoted(str(one.get('name')))} {type_text(one.get('type'))}" for one in fields)
        return f"STRUCT<{inner}>"
    if kind == "RANGE":
        return f"RANGE<{type_text(data_type.get('rangeElementType'))}>"
    return kind or "ANY TYPE"


def _arguments(body: dict[str, Any], procedure: bool) -> str:
    parts = []
    for argument in body.get("arguments") or []:
        if not isinstance(argument, dict):
            continue
        written = f"{quoted(str(argument.get('name')))} "
        if argument.get("argumentKind") == "ANY_TYPE":
            written += "ANY TYPE"
        else:
            written += type_text(argument.get("dataType"))
        if procedure and argument.get("mode") in ("OUT", "INOUT"):
            written = f"{argument['mode']} {written}"
        parts.append(written)
    return ", ".join(parts)


def _body_text(body: str) -> str:
    """A JavaScript or Python body as a raw string, its quotes kept."""
    marker = "'''" if "'''" not in body else '"""'
    return f"r{marker}{body}{marker}"


def routine_ddl(path: str, body: dict[str, Any]) -> str:
    kind = str(body.get("routineType") or "SCALAR_FUNCTION")
    language = str(body.get("language") or "SQL").upper()
    definition = str(body.get("definitionBody") or "")
    arguments = _arguments(body, kind == "PROCEDURE")
    if kind == "PROCEDURE":
        return f"CREATE PROCEDURE {path}({arguments})\n{definition};"
    words = {
        "TABLE_VALUED_FUNCTION": "CREATE TABLE FUNCTION",
        "AGGREGATE_FUNCTION": "CREATE AGGREGATE FUNCTION",
    }.get(kind, "CREATE FUNCTION")
    text = f"{words} {path}({arguments})"
    if kind == "TABLE_VALUED_FUNCTION":
        returned = body.get("returnTableType")
        if isinstance(returned, dict) and returned.get("columns"):
            columns = ", ".join(
                f"{quoted(str(one.get('name')))} {type_text(one.get('type'))}" for one in returned["columns"]
            )
            text += f"\nRETURNS TABLE<{columns}>"
    elif body.get("returnType"):
        text += f"\nRETURNS {type_text(body.get('returnType'))}"
    described = f'OPTIONS(description="{_escaped(str(body["description"]))}")' if body.get("description") else ""
    if language == "SQL":
        # A SQL function's options follow its body; another language's precede it.
        tail = f"\n{described}" if described else ""
        if kind == "TABLE_VALUED_FUNCTION":
            return f"{text}\nAS (\n{definition}\n){tail};"
        return f"{text}\nAS (\n  {definition}\n){tail};"
    text += f"\nLANGUAGE {'js' if language == 'JAVASCRIPT' else language.lower()}"
    if described:
        text += f"\n{described}"
    return f"{text}\nAS {_body_text(definition)};"


def _escaped(value: str) -> str:
    return value.replace("\\", "\\\\").replace('"', '\\"')


def _column(one: dict[str, Any]) -> str:
    return f"{quoted(str(one.get('name')))} {type_text(one.get('type'))}"


def model_ddl(path: str, body: dict[str, Any]) -> str:
    """What a model is said to be: its type, its options, what it reads and gives."""
    runs = [one for one in body.get("trainingRuns") or [] if isinstance(one, dict)]
    options = (runs[-1].get("trainingOptions") or {}) if runs else {}
    lines = [f"model_type={_option_value(str(body.get('modelType') or ''))}"]
    labels = options.get("inputLabelColumns") or []
    if labels:
        lines.append("input_label_cols=[" + ", ".join(_option_value(str(one)) for one in labels) + "]")
    if body.get("description"):
        lines.append(f'description="{_escaped(str(body["description"]))}"')
    features = [_column(one) for one in body.get("featureColumns") or [] if isinstance(one, dict)]
    outputs = [_column(one) for one in body.get("labelColumns") or [] if isinstance(one, dict)]
    text = f"CREATE MODEL {path}\nOPTIONS(\n  " + ",\n  ".join(lines) + "\n)"
    notes = [f"-- {say('BigQuery does not keep the query a model was trained on.')}"]
    if features:
        notes.append(f"-- {say('Reads')}: " + ", ".join(features))
    if outputs:
        notes.append(f"-- {say('Gives')}: " + ", ".join(outputs))
    return "\n".join(notes) + "\n" + text + "\nAS SELECT …;"


def _option_value(value: str) -> str:
    return f'"{_escaped(value)}"'
