"""The columns of a page of a Spanner table, and what the grid may do with each (D529)."""

from app.adapters.fetch import FetchColumn
from app.adapters.spanner.inspection import ColumnFacts, TableFacts
from app.adapters.spanner.types import column_facts, column_type


def read_columns(facts: TableFacts) -> list[ColumnFacts]:
    """The columns a SELECT may name: a TOKENLIST is for search indexes only."""
    return [column for column in facts.columns if column.type.readable]


def columns_of(facts: TableFacts) -> list[FetchColumn]:
    found: list[FetchColumn] = []
    for column in read_columns(facts):
        described = column_facts(column.type)
        found.append(
            FetchColumn(
                name=column.name,
                type=column_type(column.type),
                sortable=described.sortable,
                filter_operators=described.operators,
                nullable=column.nullable,
                has_default=column.default is not None or column.generated is not None,
            )
        )
    return found
