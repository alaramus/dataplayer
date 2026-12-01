from datetime import UTC, datetime
from string import Formatter
from typing import Any

from pydantic_core import ErrorDetails
from sqlmodel import SQLModel

import app.core.locales  # noqa: F401 — registers core's translations
from app.core.translation import N_, say


def get_datetime_utc() -> datetime:
    return datetime.now(UTC)


# Pydantic writes its messages in English only, so the common ones are worded
# here by their type and their `ctx`; a type not listed keeps Pydantic's text.
_REFUSALS: dict[str, str] = {
    "missing": N_("Fill in this field"),
    "string_type": N_("Enter text"),
    "int_parsing": N_("Enter a whole number"),
    "int_type": N_("Enter a whole number"),
    "int_from_float": N_("Enter a whole number"),
    "float_parsing": N_("Enter a number"),
    "float_type": N_("Enter a number"),
    "bool_parsing": N_("Choose yes or no"),
    "bool_type": N_("Choose yes or no"),
    "greater_than_equal": N_("Enter at least {ge}"),
    "greater_than": N_("Enter more than {gt}"),
    "less_than_equal": N_("Enter at most {le}"),
    "less_than": N_("Enter less than {lt}"),
    "string_too_short": N_("Enter at least {min_length} characters"),
    "string_too_long": N_("Enter at most {max_length} characters"),
    "literal_error": N_("Choose one of: {expected}"),
    "enum": N_("Choose one of: {expected}"),
    "string_pattern_mismatch": N_("This is not in the expected form"),
}


def refusal_sentence(error: ErrorDetails) -> str:
    """A validation error's message as a person reads it, in the request's
    language: a validator's own sentence without the "Value error, " Pydantic
    puts before it, worded if a catalog knows it."""
    kind = error["type"]
    context = dict(error.get("ctx") or {})
    if kind == "string_too_short" and context.get("min_length") == 1:
        kind = "missing"
    sentence = _REFUSALS.get(kind)
    if sentence is not None and _fills(sentence, context):
        return say(sentence, **context)
    own = str(error["msg"]).removeprefix("Value error, ")
    return say(own)


def _fills(sentence: str, context: dict[str, Any]) -> bool:
    return all(name in context for _, name, _, _ in Formatter().parse(sentence) if name)


# Generic message
class Message(SQLModel):
    message: str
