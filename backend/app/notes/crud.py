"""Database operations for a person's notes."""

import uuid

from sqlalchemy import delete, update
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.sql.dml import Insert, Update
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.problems import Problem
from app.core.schemas import get_datetime_utc
from app.notes.models import Note, NotePublic, NoteSave


def public_of(note: Note) -> NotePublic:
    return NotePublic(
        id=note.id,
        title=note.title,
        body=note.body,
        revision=note.revision,
        created_at=note.created_at,
        updated_at=note.updated_at,
    )


async def list_own(session: AsyncSession, owner_id: uuid.UUID) -> list[NotePublic]:
    rows = await session.exec(
        select(Note)
        .where(Note.owner_id == owner_id)
        .order_by(col(Note.updated_at).desc(), col(Note.id))
    )
    return [public_of(note) for note in rows.all()]


async def read_own(
    session: AsyncSession, owner_id: uuid.UUID, note_id: uuid.UUID
) -> Note | None:
    return (
        await session.exec(select(Note).where(Note.owner_id == owner_id, Note.id == note_id))
    ).first()


async def save_own(
    session: AsyncSession, owner_id: uuid.UUID, note_id: uuid.UUID, body: NoteSave
) -> NotePublic:
    """Save against the revision read by the caller. Repeated writes are harmless."""
    now = get_datetime_utc()
    statement: Insert | Update
    if body.revision == 0:
        statement = (
            insert(Note)
            .values(
                id=note_id, owner_id=owner_id, title=body.title, body=body.body,
                revision=1, created_at=now, updated_at=now,
            )
            .on_conflict_do_nothing()
            .returning(Note)
        )
    else:
        statement = (
            update(Note)
            .where(
                col(Note.id) == note_id,
                col(Note.owner_id) == owner_id,
                col(Note.revision) == body.revision,
            )
            .values(title=body.title, body=body.body, revision=col(Note.revision) + 1, updated_at=now)
            .returning(Note)
        )
    written = (await session.exec(statement)).scalar_one_or_none()
    if written is None:
        # A response may have been lost after the preceding write committed.
        # The same contents can safely be acknowledged without a new revision.
        existing = await read_own(session, owner_id, note_id)
        if existing is None:
            raise Problem(404, "notes.not_found")
        if existing.title != body.title or existing.body != body.body:
            raise Problem(409, "notes.changed")
        return public_of(existing)
    saved = public_of(written)
    await session.commit()
    return saved


async def delete_own(
    session: AsyncSession, owner_id: uuid.UUID, ids: list[uuid.UUID]
) -> int:
    deleted = await session.exec(
        delete(Note).where(col(Note.owner_id) == owner_id, col(Note.id).in_(ids)).returning(col(Note.id))
    )
    count = len(deleted.all())
    await session.commit()
    return count
