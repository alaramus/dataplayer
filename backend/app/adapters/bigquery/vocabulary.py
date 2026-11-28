"""The types a BigQuery column is given here, and which of them widen (D486)."""

from app.adapters.relation import ColumnTypeOption
from app.core.translation import N_

# The closed vocabulary of a new column's type (D27), spelt as GoogleSQL
# writes it. A code is never SQL. STRUCT, ARRAY and RANGE are written in the
# console: a form of one type cannot say what they hold.
BIGQUERY_COLUMN_TYPE_OPTIONS = [
    ColumnTypeOption(code="text", title=N_("Text"), sql="STRING"),
    ColumnTypeOption(code="int64", title=N_("Big integer"), sql="INT64"),
    ColumnTypeOption(code="numeric", title=N_("Decimal"), sql="NUMERIC"),
    ColumnTypeOption(code="bignumeric", title=N_("Big decimal"), sql="BIGNUMERIC"),
    ColumnTypeOption(code="float64", title=N_("Floating point"), sql="FLOAT64"),
    ColumnTypeOption(code="boolean", title=N_("Boolean"), sql="BOOL"),
    ColumnTypeOption(code="bytes", title=N_("Bytes"), sql="BYTES"),
    ColumnTypeOption(code="date", title=N_("Date"), sql="DATE"),
    ColumnTypeOption(code="datetime", title=N_("Date and time"), sql="DATETIME"),
    ColumnTypeOption(code="time", title=N_("Time"), sql="TIME"),
    ColumnTypeOption(code="timestamp", title=N_("Timestamp"), sql="TIMESTAMP"),
    ColumnTypeOption(code="json", title=N_("JSON"), sql="JSON"),
    ColumnTypeOption(code="geography", title=N_("Geography"), sql="GEOGRAPHY"),
]
COLUMN_TYPES = {option.code: option for option in BIGQUERY_COLUMN_TYPE_OPTIONS}

# What `ALTER COLUMN SET DATA TYPE` takes: a type the old one is assignable
# to (*checked*: INT64 to STRING is refused).
WIDENS_TO: dict[str, frozenset[str]] = {
    "INT64": frozenset({"NUMERIC", "BIGNUMERIC", "FLOAT64"}),
    "NUMERIC": frozenset({"BIGNUMERIC", "FLOAT64"}),
}
