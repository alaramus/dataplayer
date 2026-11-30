"""DynamoDB expressions built from closed predicates, every name and value a
placeholder (D513).

A name a client sends is checked against the table's attributes first and
then only ever appears as `#n0`; a value only as `:v0`. Nothing a client
writes becomes part of an expression's text (D2).
"""

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any

from app.adapters.dynamodb.values import Attribute, Tag, element, parsed
from app.adapters.fetch import Filter, InFilter, NullFilter, ScalarFilter
from app.core.translation import say

_COMPARED = {"eq": "=", "ne": "<>", "gt": ">", "gte": ">=", "lt": "<", "lte": "<="}
# `IN` takes at most this many values.
IN_AT_MOST = 100


@dataclass
class Placeholders:
    """The names and values one request's expressions share."""

    names: dict[str, str] = field(default_factory=dict)
    values: dict[str, Attribute] = field(default_factory=dict)

    def name(self, attribute: str) -> str:
        for placeholder, known in self.names.items():
            if known == attribute:
                return placeholder
        placeholder = f"#n{len(self.names)}"
        self.names[placeholder] = attribute
        return placeholder

    def value(self, value: Attribute) -> str:
        placeholder = f":v{len(self.values)}"
        self.values[placeholder] = value
        return placeholder

    def params(self) -> dict[str, Any]:
        found: dict[str, Any] = {}
        if self.names:
            found["ExpressionAttributeNames"] = dict(self.names)
        if self.values:
            found["ExpressionAttributeValues"] = dict(self.values)
        return found


def _typed(text: str, tag: Tag, column: str) -> Attribute:
    try:
        return parsed(text, tag)
    except ValueError:
        raise ValueError(say('Invalid value for column "{name}"', name=column)) from None


def condition(one: Filter, tag: Tag, places: Placeholders) -> str:
    """One filter as a condition on one attribute."""
    path = places.name(one.column)
    match one:
        case NullFilter(op="is_null"):
            # Absent and NULL alike: to a reader both are an empty cell.
            null = places.value({"S": "NULL"})
            return f"(attribute_not_exists({path}) OR attribute_type({path}, {null}))"
        case NullFilter():
            null = places.value({"S": "NULL"})
            return f"(attribute_exists({path}) AND NOT attribute_type({path}, {null}))"
        case InFilter(values=values):
            if len(values) > IN_AT_MOST:
                raise ValueError(say("Name at most {count} values", count=IN_AT_MOST))
            listed = ", ".join(places.value(_typed(text, tag, one.column)) for text in values)
            return f"{path} IN ({listed})"
        case ScalarFilter(op="contains", value=text):
            if tag in ("SS", "NS", "BS"):
                try:
                    held = element(text, tag)
                except ValueError:
                    raise ValueError(say('Invalid value for column "{name}"', name=one.column)) from None
                return f"contains({path}, {places.value(held)})"
            return f"contains({path}, {places.value({'S': text})})"
        case ScalarFilter(op="starts_with", value=text):
            return f"begins_with({path}, {places.value(_typed(text, tag, one.column))})"
        case ScalarFilter(op=op, value=text):
            return f"{path} {_COMPARED[op]} {places.value(_typed(text, tag, one.column))}"
    raise AssertionError("a filter is one of three shapes")


def key_condition(filters: list[ScalarFilter], tag: Tag, places: Placeholders) -> str:
    """The conditions on a sort key a Query may hold: one comparison,
    `begins_with`, or a lower and an upper bound read as BETWEEN."""
    ops = {one.op: one for one in filters}
    if len(filters) == 2 and set(ops) == {"gte", "lte"}:
        path = places.name(filters[0].column)
        low = places.value(_typed(ops["gte"].value, tag, filters[0].column))
        high = places.value(_typed(ops["lte"].value, tag, filters[0].column))
        return f"{path} BETWEEN {low} AND {high}"
    if len(filters) != 1:
        raise ValueError(
            say(
                'Filter the sort key "{name}" once, or between a lower and an upper bound',
                name=filters[0].column,
            )
        )
    return condition(filters[0], tag, places)


def joined(conditions: list[str]) -> str:
    return " AND ".join(conditions)


def all_equal(item: Mapping[str, Attribute], places: Placeholders) -> str:
    """A condition that holds only while every attribute read is still the
    value read."""
    return joined([f"{places.name(name)} = {places.value(dict(value))}" for name, value in item.items()])
