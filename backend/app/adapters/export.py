"""A whole tabular read as bounded batches, never as one unbounded result."""

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.fetch import Filter, Sort
from app.core.translation import say

EXPORT_BATCH_SIZE = 500


class ExportRequest(BaseModel):
    """Every row matching one safe query, in the requested column order."""

    model_config = ConfigDict(extra="forbid")

    node_id: str
    columns: list[str] = Field(min_length=1)
    filters: list[Filter] = Field(default_factory=list)
    sort: list[Sort] = Field(default_factory=list)
    # What the person accepted to be billed, after a source that charges by
    # the byte asked (D490); part of the request, as a page's is (D484).
    spend_bytes: int | None = Field(default=None, ge=0)

    @field_validator("columns")
    @classmethod
    def columns_are_unique(cls, value: list[str]) -> list[str]:
        if len(value) != len(set(value)):
            raise ValueError(say("Export columns must be unique"))
        return value


class ExportCostQuestion(Exception):
    """An export that would cost money above what the person was asked about.

    Raised before any row is read, so nothing was billed; the export is sent
    again with `spend_bytes` once they accept `bytes` (D490).
    """

    def __init__(self, message: str, spent: int) -> None:
        super().__init__(message)
        self.message = message
        self.bytes = spent


class ExportBatch(BaseModel):
    """One bounded piece of an export stream."""

    model_config = ConfigDict(extra="forbid")

    rows: list[list[str | None]] = Field(max_length=EXPORT_BATCH_SIZE)
