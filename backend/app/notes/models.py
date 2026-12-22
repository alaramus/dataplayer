"""Personal notes and their API representations."""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict
from pydantic import Field as Constrained
from sqlalchemy import Column, DateTime, Index, Text
from sqlmodel import Field, SQLModel

from app.core.schemas import get_datetime_utc

MAX_TITLE = 255
MAX_BODY = 1_000_000


class Note(SQLModel, table=True):
    """One note owned by one person. Revisions guard concurrent edits."""

    __tablename__ = "personal_note"
    __table_args__ = (Index("ix_personal_note_owner_updated", "owner_id", "updated_at"),)

    id: uuid.UUID = Field(primary_key=True)
    owner_id: uuid.UUID = Field(foreign_key="user.id", nullable=False, ondelete="CASCADE")
    title: str = Field(default="", max_length=MAX_TITLE)
    body: str = Field(default="", sa_column=Column(Text, nullable=False))
    revision: int = Field(default=1)
    created_at: datetime = Field(default_factory=get_datetime_utc, sa_type=DateTime(timezone=True))
    updated_at: datetime = Field(default_factory=get_datetime_utc, sa_type=DateTime(timezone=True))


class NoteSave(BaseModel):
    """Revision zero creates a note with the supplied id."""

    model_config = ConfigDict(extra="forbid")

    title: str = Constrained(default="", max_length=MAX_TITLE)
    body: str = Constrained(default="", max_length=MAX_BODY)
    revision: int = Constrained(ge=0)


class NotePublic(BaseModel):
    id: uuid.UUID
    title: str
    body: str
    revision: int
    created_at: datetime
    updated_at: datetime


class NotesPublic(BaseModel):
    items: list[NotePublic]


class NotesDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[uuid.UUID] = Constrained(min_length=1, max_length=1000)


class NotesDeleted(BaseModel):
    deleted: int
