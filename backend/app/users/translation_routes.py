"""A person's translation history (D556): listed, read whole, kept, deleted."""

import uuid
from typing import Any

from fastapi import APIRouter

from app.core.db import SessionDep
from app.core.problems import Problem
from app.users import translations
from app.users.deps import CurrentUser
from app.users.translations import (
    TranslationBrief,
    TranslationCreate,
    TranslationPublic,
    TranslationsDelete,
    TranslationsDeleted,
    TranslationsPublic,
)

router = APIRouter(prefix="/translations", tags=["translations"])


@router.get("/", response_model=TranslationsPublic)
async def read_translations(session: SessionDep, current_user: CurrentUser) -> Any:
    """This person's translation history, newest first."""
    return await translations.list_own(session, current_user.id)


@router.get("/{entry_id}", response_model=TranslationPublic)
async def read_translation(
    session: SessionDep, current_user: CurrentUser, entry_id: uuid.UUID
) -> Any:
    """One entry with its whole source text, to be restored."""
    row = await translations.read_own(session, current_user.id, entry_id)
    if row is None:
        raise Problem(404, "translations.not_found")
    return translations.public_of(row)


@router.post("/", response_model=TranslationBrief)
async def record_translation(
    session: SessionDep, current_user: CurrentUser, body: TranslationCreate
) -> Any:
    """Keep a source text, or continue the entry it is being edited in."""
    return await translations.record(session, current_user.id, body)


@router.post("/delete", response_model=TranslationsDeleted)
async def delete_translations(
    session: SessionDep, current_user: CurrentUser, body: TranslationsDelete
) -> Any:
    """Delete the entries named. A POST, because a DELETE with a body is one
    proxies and clients are free to drop."""
    return TranslationsDeleted(
        deleted=await translations.delete_own(session, current_user.id, body.ids)
    )


@router.delete("/", response_model=TranslationsDeleted)
async def clear_translations(session: SessionDep, current_user: CurrentUser) -> Any:
    """Delete every entry this person has."""
    return TranslationsDeleted(deleted=await translations.delete_own(session, current_user.id, None))
