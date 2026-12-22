"""The current user's notes."""

import uuid

from fastapi import APIRouter

from app.core.db import SessionDep
from app.notes import crud
from app.notes.models import (
    NotePublic,
    NoteSave,
    NotesDelete,
    NotesDeleted,
    NotesPublic,
)
from app.users.deps import CurrentUser

router = APIRouter(prefix="/notes", tags=["notes"])


@router.get("/", response_model=NotesPublic)
async def list_notes(session: SessionDep, current_user: CurrentUser) -> NotesPublic:
    return NotesPublic(items=await crud.list_own(session, current_user.id))


@router.put("/{note_id}", response_model=NotePublic)
async def save_note(
    session: SessionDep, current_user: CurrentUser, note_id: uuid.UUID, body: NoteSave
) -> NotePublic:
    return await crud.save_own(session, current_user.id, note_id, body)


@router.post("/delete", response_model=NotesDeleted)
async def delete_notes(
    session: SessionDep, current_user: CurrentUser, body: NotesDelete
) -> NotesDeleted:
    return NotesDeleted(deleted=await crud.delete_own(session, current_user.id, body.ids))
