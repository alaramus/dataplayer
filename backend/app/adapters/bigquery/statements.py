"""Where one GoogleSQL statement ends and what kind it is (D485).

Pure: text in, prepared statements out. Boundaries come from sqlglot's
BigQuery tokenizer and the class from its parser, as ClickHouse's do (D270).
A parameter is `@name`; `@@name` is a system variable and is not one.

Refused by their leading words, because they reach outside the warehouse or
outside what the console owns: `EXPORT DATA`, `LOAD DATA`, external tables,
connections, `GRANT`/`REVOKE`, capacity, reservations and assignments, a
transaction written by hand, script variables (each statement is its own job
here, so a variable would not reach the next one), procedures (whose bodies
hold semicolons) and Legacy SQL. `CALL` and what the parser cannot read are
`unknown` and run alone as the owner (D383).
"""

import logging
from functools import cache

lazy from sqlglot import exp, parse_one
lazy from sqlglot.dialects.bigquery import BigQuery
lazy from sqlglot.errors import ParseError, TokenError

# sqlglot re-exports these without naming them in __all__.
lazy from sqlglot.tokens import Token, Tokenizer, TokenType  # type: ignore[attr-defined]

from app.adapters.families import refusal_by_words
from app.adapters.query import PreparedScript, PreparedStatement, StatementClass
from app.core.translation import N_, say_if

# sqlglot logs the statement it could not parse; SQL stays out of logs (D64).
logging.getLogger("sqlglot").setLevel(logging.CRITICAL)
logging.getLogger("sqlglot").propagate = False

@cache
def _tokenizer() -> Tokenizer:
    return BigQuery().tokenizer_class()


@cache
def _reads() -> tuple[type[exp.Expression], ...]:
    return (exp.Select, exp.Union, exp.Intersect, exp.Except, exp.Values)


@cache
def _writes() -> tuple[type[exp.Expression], ...]:
    return (exp.Insert, exp.Update, exp.Delete, exp.Merge)

_OUTSIDE = N_("This reaches outside the warehouse and is not run from the console")
_PERMISSIONS = N_("Permissions are not administered from the query editor")
_CAPACITY = N_("Capacity, reservations and assignments are not managed from the console")
_OWNED_STATE = N_(
    "The console owns the transaction and the session; this statement would change them"
)
_VARIABLES = N_(
    "Each statement runs as a job of its own, so a script variable would not reach the next; "
    "use a parameter instead"
)
_PROCEDURES = N_("Procedures are not made from the console")
_LEGACY = N_("Legacy SQL is not run here; write GoogleSQL")

_FAMILIES: dict[tuple[str, ...], str] = {
    ("EXPORT", "DATA"): _OUTSIDE,
    ("LOAD", "DATA"): _OUTSIDE,
    ("CREATE", "EXTERNAL"): _OUTSIDE,
    ("CREATE", "CONNECTION"): _OUTSIDE,
    ("GRANT",): _PERMISSIONS,
    ("REVOKE",): _PERMISSIONS,
    ("CREATE", "CAPACITY"): _CAPACITY,
    ("ALTER", "CAPACITY"): _CAPACITY,
    ("DROP", "CAPACITY"): _CAPACITY,
    ("CREATE", "RESERVATION"): _CAPACITY,
    ("ALTER", "RESERVATION"): _CAPACITY,
    ("DROP", "RESERVATION"): _CAPACITY,
    ("CREATE", "ASSIGNMENT"): _CAPACITY,
    ("DROP", "ASSIGNMENT"): _CAPACITY,
    ("BEGIN",): _OWNED_STATE,
    ("COMMIT",): _OWNED_STATE,
    ("ROLLBACK",): _OWNED_STATE,
    ("DECLARE",): _VARIABLES,
    ("SET",): _VARIABLES,
    ("CREATE", "PROCEDURE"): _PROCEDURES,
    ("END",): _PROCEDURES,
}

# Words between CREATE and what it creates, left out before families are read.
_MODIFIERS = frozenset({"OR", "REPLACE", "TEMP", "TEMPORARY", "IF", "NOT", "EXISTS"})


def _tokens(text: str) -> list[Token]:
    try:
        return list(_tokenizer().tokenize(text))
    except TokenError:
        return []


def split(text: str) -> list[tuple[int, int]]:
    """The range of every statement, read off the dialect's tokens."""
    tokens = _tokens(text)
    if not tokens:
        stripped = text.strip()
        if not stripped:
            return []
        start = text.index(stripped[0])
        return [(start, start + len(stripped))]
    ranges: list[tuple[int, int]] = []
    first: Token | None = None
    last: Token | None = None
    for token in tokens:
        if token.token_type is TokenType.SEMICOLON:
            if first is not None and last is not None:
                ranges.append((first.start, last.end + 1))
            first = last = None
            continue
        if first is None:
            first = token
        last = token
    if first is not None and last is not None:
        ranges.append((first.start, last.end + 1))
    return ranges


def parameter_names(text: str) -> list[str]:
    """Every `@name` in order of first use; `@@name` is a system variable."""
    tokens = _tokens(text)
    found: list[str] = []
    for index, token in enumerate(tokens):
        if token.token_type is not TokenType.PARAMETER or index + 1 >= len(tokens):
            continue
        before = tokens[index - 1] if index > 0 else None
        name = tokens[index + 1]
        if before is not None and before.token_type is TokenType.PARAMETER and before.end + 1 == token.start:
            continue
        if name.token_type is TokenType.PARAMETER or name.start != token.end + 1:
            continue
        if name.text.isidentifier() and name.text not in found:
            found.append(name.text)
    return found


def parse(text: str) -> exp.Expr | None:
    try:
        return parse_one(text, read="bigquery")
    except (ParseError, TokenError, ValueError):
        return None


def _words(text: str) -> list[str]:
    words = [token.text.upper() for token in _tokens(text)[:8]]
    if words[:1] == ["CREATE"]:
        return ["CREATE", *[word for word in words[1:] if word not in _MODIFIERS]]
    return words


def is_legacy(text: str) -> bool:
    return text.lstrip().upper().startswith(("#LEGACYSQL", "-- LEGACYSQL"))


def classify(node: exp.Expr | None) -> StatementClass:
    if node is None:
        return "unknown"
    if isinstance(node, _reads()):
        return "dml" if node.find(*_writes()) is not None else "read"
    if isinstance(node, exp.Describe):
        return "read"
    if isinstance(node, _writes()):
        return "dml"
    if isinstance(node, (exp.Create, exp.Drop, exp.Alter, exp.TruncateTable)):
        return "ddl"
    if isinstance(node, (exp.Transaction, exp.Commit, exp.Rollback)):
        return "transaction"
    if isinstance(node, (exp.Set, exp.Declare)):
        return "session"
    if isinstance(node, exp.Command) and str(node.this).upper() == "EXPLAIN":
        return "explain"
    return "unknown"


def _refusal(node: exp.Expr | None, text: str, before: str) -> str | None:
    # A `#legacySQL` comment is not a token, so it sits before the statement.
    if is_legacy(text) or is_legacy(before.rsplit(";", 1)[-1]):
        return _LEGACY
    found = refusal_by_words(_words(text), _FAMILIES)
    if found is not None:
        return found
    if isinstance(node, (exp.Export, exp.LoadData)):
        return _OUTSIDE
    if isinstance(node, exp.Grant):
        return _PERMISSIONS
    if isinstance(node, (exp.Transaction, exp.Commit, exp.Rollback)):
        return _OWNED_STATE
    if isinstance(node, (exp.Set, exp.Declare)):
        return _VARIABLES
    if isinstance(node, exp.Block):
        return _PROCEDURES
    return None


def _destructive(node: exp.Expr | None) -> bool:
    """Whether what this does cannot be read back out of the statement (D66)."""
    if isinstance(node, (exp.Drop, exp.TruncateTable)):
        return True
    if isinstance(node, exp.Create) and node.args.get("replace"):
        return True
    if isinstance(node, exp.Alter):
        return any(
            isinstance(action, exp.Drop)
            or (isinstance(action, exp.AlterColumn) and action.args.get("dtype") is not None)
            for action in node.args.get("actions") or ()
        )
    return False


def _risky(node: exp.Expr | None, kind: StatementClass) -> bool:
    """A write whose reach is not written down, or a change of structure (D66)."""
    if kind in ("ddl", "unknown"):
        return True
    if kind != "dml" or node is None:
        return False
    if isinstance(node, exp.Merge):
        return True
    return any(
        isinstance(found, (exp.Update, exp.Delete)) and found.args.get("where") is None
        for found in node.walk()
    )


def _targets(node: exp.Expr | None) -> list[str]:
    if node is None or isinstance(node, exp.Command):
        return []
    found = [
        ".".join(part for part in (table.catalog, table.db, table.name) if part)
        for table in node.find_all(exp.Table)
    ]
    return [name for name in dict.fromkeys(found) if name]


def format_text(text: str) -> str:
    """Lay the text out again, only where the result parses back the same."""
    ranges = split(text)
    if not ranges:
        return text
    pieces: list[str] = []
    cursor = 0
    for start, end in ranges:
        pieces.append(text[cursor:start])
        pieces.append(_formatted(text[start:end]))
        cursor = end
    pieces.append(text[cursor:])
    return "".join(pieces)


def _formatted(statement: str) -> str:
    node = parse(statement)
    if node is None or isinstance(node, exp.Command) or classify(node) == "unknown":
        return statement
    try:
        laid_out = node.sql(dialect="bigquery", pretty=True)
        if parse_one(laid_out, read="bigquery") != node:
            return statement
    except (ParseError, TokenError, ValueError):
        return statement
    return laid_out


def prepare(text: str) -> PreparedScript:
    statements: list[PreparedStatement] = []
    parameters: list[str] = []
    previous = 0
    for ordinal, (start, end) in enumerate(split(text)):
        piece = text[start:end]
        before, previous = text[previous:start], end
        node = parse(piece)
        kind = classify(node)
        found = parameter_names(piece)
        parameters.extend(name for name in found if name not in parameters)
        statements.append(
            PreparedStatement(
                ordinal=ordinal,
                start=start,
                end=end,
                text=piece,
                kind=kind,
                risk="high" if _risky(node, kind) else "low",
                destructive=_destructive(node),
                refused=say_if(_refusal(node, piece, before)),
                parameters=found,
                targets=_targets(node),
            )
        )
    return PreparedScript(statements=statements, parameters=parameters)
