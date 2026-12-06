"""Rows written out as a typed file, for a layer that may not import the format's library (D547).

The writer lives in the explorer, which owns pyarrow
(`file-format-sdks-are-contained`). It registers itself when imported, and
this module imports it by name the first time one is asked for, as the
registry loads a driver (D1): an import here would carry pyarrow into every
layer that writes a download.
"""

import importlib
from typing import Literal, Protocol

from pydantic import BaseModel, ConfigDict

from app.adapters.relation import ColumnType

_WRITER_MODULE = "app.adapters.explorer.parquet_out"
PARQUET_MEDIA_TYPE = "application/vnd.apache.parquet"

TableFileFormat = Literal["csv", "parquet"]


class FileColumn(BaseModel):
    """A column as a file is written with it: its heading and what it holds."""

    model_config = ConfigDict(extra="forbid")

    name: str
    type: ColumnType


class RowsWriter(Protocol):
    """One file being written; each call answers the bytes it is ready to hand on.

    Synchronous and CPU-bound: a caller on the event loop runs it in a thread.
    """

    def add(self, rows: list[list[str | None]]) -> bytes: ...

    def finish(self) -> bytes: ...


class OpensRowsWriter(Protocol):
    def __call__(self, columns: list[FileColumn]) -> RowsWriter: ...


_OPENERS: dict[str, OpensRowsWriter] = {}


def register_parquet_writer(opener: OpensRowsWriter) -> None:
    _OPENERS["parquet"] = opener


def parquet_writer(columns: list[FileColumn]) -> RowsWriter:
    if "parquet" not in _OPENERS:
        importlib.import_module(_WRITER_MODULE)
    return _OPENERS["parquet"](columns)
