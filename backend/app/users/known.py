"""Users this process has just read, so a request does not read its caller again.

Every authenticated request read its user by id: a fifth of the CPU of the
cheapest one. A write to a user through this process drops them at once —
watched on the session, so no route can forget — and that holds while the
backend is one process (D124). A write from another process (prestart, a
script) is seen within `TTL_SECONDS`.
"""

import time
import uuid
from typing import Any

from sqlalchemy import event, inspect
from sqlalchemy.orm import (
    ORMExecuteState,
    Session,
    UOWTransaction,
    make_transient_to_detached,
)
from sqlmodel.ext.asyncio.session import AsyncSession

from app.users.models import User

TTL_SECONDS = 30.0
# Far above the accounts one server has; a bound, not a tuning knob.
MAX_ENTRIES = 10_000

_COLUMNS = tuple(attribute.key for attribute in inspect(User).column_attrs)
_TOUCHED = "dataplayer.users_touched"


class _Known:
    def __init__(self) -> None:
        self._entries: dict[uuid.UUID, tuple[float, dict[str, Any]]] = {}
        # Bumped by every write, so a read that overlapped one is not kept.
        self.generation = 0

    def get(self, user_id: uuid.UUID) -> dict[str, Any] | None:
        entry = self._entries.get(user_id)
        if entry is None:
            return None
        stored_at, values = entry
        if time.monotonic() - stored_at > TTL_SECONDS:
            self._entries.pop(user_id, None)
            return None
        return values

    def keep(self, user: User, generation: int) -> None:
        if generation != self.generation:
            return
        if len(self._entries) >= MAX_ENTRIES:
            self._entries.clear()
        values = {key: getattr(user, key) for key in _COLUMNS}
        self._entries[user.id] = (time.monotonic(), values)

    def forget(self, user_ids: set[uuid.UUID] | None) -> None:
        """Drop these users, or everybody when the write named no one."""
        self.generation += 1
        if user_ids is None:
            self._entries.clear()
        else:
            for user_id in user_ids:
                self._entries.pop(user_id, None)


_known = _Known()


async def load(session: AsyncSession, subject: str | None) -> User | None:
    """The user a token's subject names, attached to `session` as if just read
    from it, or nobody.

    A fresh instance per request: a route that changes its caller changes this
    copy and commits it, and the write is what drops the entry.
    """
    if subject is None:
        return None
    try:
        user_id = uuid.UUID(subject)
    except ValueError:
        return None
    values = _known.get(user_id)
    if values is not None:
        held = session.sync_session.identity_map.get(
            session.sync_session.identity_key(User, user_id)
        )
        if isinstance(held, User):
            return held
        user = User(**values)
        # Clean and persistent, as a query would have left it, so a route that
        # adds it back and commits writes only what it changed.
        make_transient_to_detached(user)
        session.add(user)
        return user
    generation = _known.generation
    found = await session.get(User, user_id)
    if found is not None:
        _known.keep(found, generation)
    return found


@event.listens_for(Session, "after_flush")
def _flushed(session: Session, _: UOWTransaction) -> None:
    touched = {
        instance.id
        for instance in (*session.dirty, *session.deleted)
        if isinstance(instance, User)
    }
    if touched:
        _known.forget(touched)
        session.info.setdefault(_TOUCHED, set()).update(touched)


@event.listens_for(Session, "do_orm_execute")
def _executed(state: ORMExecuteState) -> None:
    # A bulk UPDATE or DELETE of users, or text the session cannot read, may
    # reach any user: everyone goes. An INSERT changes nobody already read.
    if state.is_update or state.is_delete:
        mapper = state.bind_mapper
        if mapper is None or mapper.class_ is User:
            _known.forget(None)
    elif not state.is_select and not state.is_insert:
        _known.forget(None)


@event.listens_for(Session, "after_commit")
def _committed(session: Session) -> None:
    # Again after the commit: a request that read between the flush and the
    # commit saw the old row and may have kept it.
    touched = session.info.pop(_TOUCHED, None)
    if touched:
        _known.forget(touched)


@event.listens_for(Session, "after_rollback")
def _rolled_back(session: Session) -> None:
    session.info.pop(_TOUCHED, None)
