import uuid

import pytest
from sqlalchemy import update
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.core.db import async_session_maker, engine, release_connection
from app.users.models import User


async def _a_user(db: AsyncSession) -> User:
    user = (await db.exec(select(User).limit(1))).one()
    return user


async def test_the_pool_is_sized_by_the_settings() -> None:
    assert engine.pool.size() == settings.DATABASE_POOL_SIZE  # type: ignore[attr-defined]  # QueuePool, not the Pool base


@pytest.mark.usefixtures("db")
async def test_a_transaction_that_only_read_gives_its_connection_back() -> None:
    async with async_session_maker() as session:
        user = (await session.exec(select(User).limit(1))).one()
        assert session.in_transaction()

        await release_connection(session)

        assert not session.in_transaction()
        # Committed rather than rolled back, so what was loaded stays readable.
        assert user.email


@pytest.mark.usefixtures("db")
async def test_a_pending_object_keeps_the_transaction() -> None:
    async with async_session_maker() as session:
        user = (await session.exec(select(User).limit(1))).one()
        user.full_name = f"changed {uuid.uuid4()}"

        await release_connection(session)

        assert session.in_transaction()
        await session.rollback()


@pytest.mark.usefixtures("db")
async def test_a_flushed_write_keeps_the_transaction() -> None:
    async with async_session_maker() as session:
        user = (await session.exec(select(User).limit(1))).one()
        user.full_name = f"flushed {uuid.uuid4()}"
        await session.flush()
        assert not session.dirty

        await release_connection(session)

        assert session.in_transaction()
        await session.rollback()


@pytest.mark.usefixtures("db")
async def test_a_statement_that_writes_keeps_the_transaction() -> None:
    async with async_session_maker() as session:
        user = await _a_user(session)
        await session.exec(
            update(User).where(User.id == user.id).values(full_name=user.full_name)  # type: ignore[call-overload]  # sqlmodel types exec() for selects only
        )

        await release_connection(session)

        assert session.in_transaction()
        await session.rollback()


@pytest.mark.usefixtures("db")
async def test_a_write_counts_only_until_its_transaction_ends() -> None:
    async with async_session_maker() as session:
        user = await _a_user(session)
        user.full_name = f"undone {uuid.uuid4()}"
        await session.flush()
        await session.rollback()

        await _a_user(session)
        await release_connection(session)

        assert not session.in_transaction()
