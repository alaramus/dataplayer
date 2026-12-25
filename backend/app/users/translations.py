"""A person's translation history, from the translator window only (D556).

Only the source text is kept, with the language it was translated from and
when: restoring an entry puts that text back and retranslates it into
whatever target is current, so no translation is ever stored. A translation
of a selection is never sent here. Kept as plain text, as the copy history
is (D460): it is text the person already had on their screen, and it follows
the account to any browser.
"""

import uuid
from datetime import datetime

from pydantic import BaseModel, ConfigDict
from pydantic import Field as Constrained
from sqlalchemy import Column, DateTime, Index, Text, func
from sqlmodel import Field, SQLModel, col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.schemas import get_datetime_utc

# The characters of one source text that are kept whole.
MAX_CHARS = 1_000_000
# The entries kept per person; the oldest go as new ones come.
KEEP = 50
# How much of a source text the list shows. The whole text is asked for when
# an entry is restored.
PREVIEW_CHARS = 300

# A BCP 47 tag ("en", "zh-Hant") or "auto" when nothing better was known: the
# browser's detector answers in tags the interface's own list does not hold.
SOURCE_PATTERN = r"^([A-Za-z]{2,3}(-[A-Za-z0-9]{2,8})*|auto)$"


class TranslationHistory(SQLModel, table=True):
    __tablename__ = "translation_history"
    __table_args__ = (Index("ix_translation_history_owner_at", "owner_id", "translated_at"),)

    id: uuid.UUID = Field(default_factory=uuid.uuid4, primary_key=True)
    owner_id: uuid.UUID = Field(foreign_key="user.id", nullable=False, ondelete="CASCADE")
    text: str = Field(sa_column=Column(Text, nullable=False))
    source_language: str = Field(max_length=16)
    translated_at: datetime = Field(default_factory=get_datetime_utc, sa_type=DateTime(timezone=True))


class TranslationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    # The entry being edited, when the translator window is continuing one
    # session of typing rather than starting another (D556).
    id: uuid.UUID | None = None
    text: str = Constrained(min_length=1, max_length=MAX_CHARS)
    source_language: str = Constrained(pattern=SOURCE_PATTERN)


class TranslationBrief(BaseModel):
    """One entry as the list shows it: the start of its source text."""

    id: uuid.UUID
    preview: str
    length: int
    source_language: str
    translated_at: datetime


class TranslationPublic(TranslationBrief):
    text: str


class TranslationsPublic(BaseModel):
    items: list[TranslationBrief]
    total: int


class TranslationsDelete(BaseModel):
    model_config = ConfigDict(extra="forbid")

    ids: list[uuid.UUID] = Constrained(min_length=1, max_length=KEEP)


class TranslationsDeleted(BaseModel):
    deleted: int


def brief_of(row: TranslationHistory) -> TranslationBrief:
    return TranslationBrief(
        id=row.id,
        preview=row.text[:PREVIEW_CHARS],
        length=len(row.text),
        source_language=row.source_language,
        translated_at=row.translated_at,
    )


def public_of(row: TranslationHistory) -> TranslationPublic:
    return TranslationPublic(**brief_of(row).model_dump(), text=row.text)


async def list_own(session: AsyncSession, owner_id: uuid.UUID) -> TranslationsPublic:
    statement = (
        select(TranslationHistory)
        .where(TranslationHistory.owner_id == owner_id)
        .order_by(col(TranslationHistory.translated_at).desc())
        .limit(KEEP)
    )
    rows = await session.exec(statement)
    total = await session.exec(
        select(func.count()).select_from(TranslationHistory).where(TranslationHistory.owner_id == owner_id)
    )
    return TranslationsPublic(items=[brief_of(row) for row in rows.all()], total=total.one())


async def read_own(
    session: AsyncSession, owner_id: uuid.UUID, entry_id: uuid.UUID
) -> TranslationHistory | None:
    row = await session.get(TranslationHistory, entry_id)
    return row if row is not None and row.owner_id == owner_id else None


async def record(
    session: AsyncSession, owner_id: uuid.UUID, body: TranslationCreate
) -> TranslationBrief:
    """Keep a source text, continuing the entry it belongs to.

    The same text from the same source is never kept twice: recording it
    again moves the one entry to the top, as a repeated copy does (D460).
    Recording with an id updates that entry in place, which is how one
    session of typing becomes one entry rather than one per pause.
    """
    row = await read_own(session, owner_id, body.id) if body.id is not None else None
    if row is None:
        row = (
            await session.exec(
                select(TranslationHistory).where(
                    TranslationHistory.owner_id == owner_id,
                    TranslationHistory.text == body.text,
                    TranslationHistory.source_language == body.source_language,
                )
            )
        ).first()
    if row is None:
        row = TranslationHistory(owner_id=owner_id, text=body.text, source_language=body.source_language)
    row.text = body.text
    row.source_language = body.source_language
    row.translated_at = get_datetime_utc()
    session.add(row)
    await session.flush()
    # Updating an entry to a text another entry already holds leaves no
    # duplicate behind.
    duplicate = (
        await session.exec(
            select(TranslationHistory).where(
                TranslationHistory.owner_id == owner_id,
                TranslationHistory.text == body.text,
                TranslationHistory.source_language == body.source_language,
                TranslationHistory.id != row.id,
            )
        )
    ).all()
    if duplicate:
        await session.exec(
            delete(TranslationHistory).where(col(TranslationHistory.id).in_([one.id for one in duplicate]))
        )
    kept = (
        select(TranslationHistory.id)
        .where(TranslationHistory.owner_id == owner_id)
        .order_by(col(TranslationHistory.translated_at).desc())
        .offset(KEEP)
    )
    outgrown = list((await session.exec(kept)).all())
    if outgrown:
        await session.exec(delete(TranslationHistory).where(col(TranslationHistory.id).in_(outgrown)))
    await session.commit()
    await session.refresh(row)
    return brief_of(row)


async def delete_own(
    session: AsyncSession, owner_id: uuid.UUID, ids: list[uuid.UUID] | None
) -> int:
    """Delete these entries of this person, or every one for None.

    An id that is not theirs, or is gone already, is not counted: deleting is
    asked for what the list showed, and another tab may have been quicker.
    """
    statement = select(TranslationHistory.id).where(TranslationHistory.owner_id == owner_id)
    if ids is not None:
        statement = statement.where(col(TranslationHistory.id).in_(ids))
    found = list((await session.exec(statement)).all())
    if found:
        await session.exec(delete(TranslationHistory).where(col(TranslationHistory.id).in_(found)))
        await session.commit()
    return len(found)
