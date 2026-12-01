"""Splitting and classing what a person wrote in the Spanner console (D531).

Spanner has no parser this application could call, so statements are found by
the two dialects' lexical rules: a semicolon inside a string (`'…'`, `"…"`,
GoogleSQL's triple-quoted and raw strings), a quoted name (backticks), a
comment (`--`, `#`, `/* */`) or a PostgreSQL dollar-quoted body is not a
boundary. A statement is classed by its first word.

Parameters are written `@name` in both dialects; in PostgreSQL they are turned
into `$1`, `$2` before the statement is sent, since Spanner's PostgreSQL takes
only positional ones (checked).
"""

import re
from dataclasses import dataclass

from app.adapters.query import PreparedScript, PreparedStatement, StatementClass
from app.core.translation import say

_WORD = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")
_DOLLAR_TAG = re.compile(r"\$([A-Za-z_][A-Za-z0-9_]*)?\$")

_READS = frozenset({"SELECT", "WITH", "GRAPH", "FROM", "VALUES", "TABLE", "SHOW", "("})
_DML = frozenset({"INSERT", "UPDATE", "DELETE"})
_DDL = frozenset({"CREATE", "ALTER", "DROP", "RENAME", "GRANT", "REVOKE", "ANALYZE"})
_TRANSACTION = frozenset({"BEGIN", "START", "COMMIT", "ROLLBACK", "ABORT", "END"})
_DESTRUCTIVE = re.compile(r"^\s*(DROP\b|ALTER\b[\s\S]*\bDROP\b|DELETE\b|TRUNCATE\b)", re.IGNORECASE)


@dataclass(frozen=True)
class Token:
    kind: str  # "word", "param", "string", "other"
    text: str
    start: int


def scan(text: str) -> tuple[list[tuple[int, int]], list[Token]]:
    """The statements' ranges, and the tokens that matter: words and `@name`s.

    Strings, quoted names and comments are skipped whole.
    """
    ranges: list[tuple[int, int]] = []
    tokens: list[Token] = []
    start = 0
    index = 0
    length = len(text)
    while index < length:
        char = text[index]
        two = text[index : index + 2]
        if two == "--" or char == "#":
            end = text.find("\n", index)
            index = length if end < 0 else end + 1
            continue
        if two == "/*":
            end = text.find("*/", index + 2)
            index = length if end < 0 else end + 2
            continue
        if char in ("'", '"'):
            triple = text[index : index + 3]
            if triple in ("'''", '"""'):
                end = text.find(triple, index + 3)
                index = length if end < 0 else end + 3
                continue
            index = _quoted_end(text, index, char)
            continue
        if char == "`":
            index = _quoted_end(text, index, "`")
            continue
        if char == "$":
            tag = _DOLLAR_TAG.match(text, index)
            if tag is not None:
                end = text.find(tag.group(0), tag.end())
                index = length if end < 0 else end + len(tag.group(0))
                continue
        if char == "@" and index + 1 < length and (text[index + 1].isalpha() or text[index + 1] == "_"):
            word = _WORD.match(text, index + 1)
            if word is not None:
                tokens.append(Token("param", word.group(0), index))
                index = word.end()
                continue
        if char == ";":
            ranges.append((start, index))
            start = index + 1
            index += 1
            continue
        if char.isalpha() or char == "_":
            word = _WORD.match(text, index)
            if word is not None:
                tokens.append(Token("word", word.group(0), index))
                index = word.end()
                continue
        if char == "(":
            tokens.append(Token("other", "(", index))
        index += 1
    ranges.append((start, length))
    return ranges, tokens


def _quoted_end(text: str, index: int, quote: str) -> int:
    """Past the closing quote; a backslash escapes, and so does a doubled quote."""
    position = index + 1
    while position < len(text):
        char = text[position]
        if char == "\\" and quote != "`":
            position += 2
            continue
        if char == quote:
            if text[position + 1 : position + 2] == quote:
                position += 2
                continue
            return position + 1
        position += 1
    return len(text)


def kind_of(first: str) -> StatementClass:
    word = first.upper()
    if word in _READS:
        return "read"
    if word in _DML:
        return "dml"
    if word in _DDL:
        return "ddl"
    if word in _TRANSACTION:
        return "transaction"
    if word == "EXPLAIN":
        return "explain"
    if word in ("SET", "RESET"):
        return "session"
    return "unknown"


def prepare(text: str) -> PreparedScript:
    ranges, tokens = scan(text)
    statements: list[PreparedStatement] = []
    names: list[str] = []
    for start, end in ranges:
        piece = text[start:end]
        inside = [token for token in tokens if start <= token.start < end]
        if not inside:
            # Blank, or only comments: nothing to run.
            continue
        first = next((token.text for token in inside if token.kind in ("word", "other")), "")
        kind = kind_of(first)
        lead = len(piece) - len(piece.lstrip())
        trail = len(piece.rstrip())
        parameters: list[str] = []
        for token in inside:
            if token.kind == "param" and token.text not in parameters:
                parameters.append(token.text)
        refused: str | None = None
        if kind == "transaction":
            refused = say("Use the console's transaction choice rather than writing BEGIN, COMMIT or ROLLBACK")
        elif kind in ("session", "explain"):
            refused = say("This statement is not run here; Explain is the console's own button")
        elif kind == "unknown":
            refused = say("Spanner's console runs queries, DML and DDL; this statement is none of them")
        statements.append(
            PreparedStatement(
                ordinal=len(statements),
                start=start + lead,
                end=start + trail,
                text=piece.strip(),
                kind=kind,
                risk="high" if kind == "ddl" else "low",
                destructive=_DESTRUCTIVE.match(piece) is not None,
                refused=refused,
                parameters=parameters,
            )
        )
        for name in parameters:
            if name not in names:
                names.append(name)
    return PreparedScript(statements=statements, parameters=names)


def positional(text: str) -> tuple[str, list[str]]:
    """`@name` turned into `$1`, `$2` for Spanner's PostgreSQL, each name once."""
    _, tokens = scan(text)
    order: list[str] = []
    pieces: list[str] = []
    last = 0
    for token in tokens:
        if token.kind != "param":
            continue
        if token.text not in order:
            order.append(token.text)
        pieces.append(text[last : token.start])
        pieces.append(f"${order.index(token.text) + 1}")
        last = token.start + 1 + len(token.text)
    pieces.append(text[last:])
    return "".join(pieces), order


def returns_rows(text: str) -> bool:
    """Whether a DML statement gives rows back: `THEN RETURN` or `RETURNING`."""
    _, tokens = scan(text)
    words = [token.text.upper() for token in tokens if token.kind == "word"]
    return "RETURNING" in words or any(
        words[index] == "THEN" and words[index + 1] == "RETURN" for index in range(len(words) - 1)
    )
