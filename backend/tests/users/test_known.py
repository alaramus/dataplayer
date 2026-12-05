"""A user read once is not read again until something writes to them."""

import uuid

import pytest
from httpx import AsyncClient
from sqlmodel import select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.core.db import async_session_maker, engine
from app.users import crud, known
from app.users.models import User, UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

ME = f"{settings.API_V1_STR}/users/me"


async def _person(
    client: AsyncClient, db: AsyncSession
) -> tuple[User, dict[str, str]]:
    email, password = random_email(), random_lower_string()
    user = await crud.create_user(
        session=db, user_create=UserCreate(email=email, password=password)
    )
    headers = await user_authentication_headers(
        client=client, email=email, password=password
    )
    return user, headers


@pytest.mark.usefixtures("db")
async def test_a_user_read_once_is_answered_without_the_database() -> None:
    async with async_session_maker() as session:
        user = (await session.exec(select(User).limit(1))).one()
        user_id = user.id
    async with async_session_maker() as session:
        assert await known.load(session, str(user_id)) is not None
    async with async_session_maker() as session:
        before = engine.pool.checkedout()  # type: ignore[attr-defined]  # QueuePool, not the Pool base
        again = await known.load(session, str(user_id))

        assert again is not None and again.id == user_id
        # Attached to the session, yet no connection was taken for it.
        assert again in session
        assert engine.pool.checkedout() == before  # type: ignore[attr-defined]


async def test_blocking_a_user_takes_effect_on_their_next_request(
    client: AsyncClient, db: AsyncSession, superuser_token_headers: dict[str, str]
) -> None:
    user, headers = await _person(client, db)
    assert (await client.get(ME, headers=headers)).status_code == 200

    blocked = await client.patch(
        f"{settings.API_V1_STR}/users/{user.id}",
        headers=superuser_token_headers,
        json={"is_active": False},
    )

    assert blocked.status_code == 200, blocked.text
    assert (await client.get(ME, headers=headers)).status_code == 401


async def test_deleting_a_user_takes_effect_on_their_next_request(
    client: AsyncClient, db: AsyncSession, superuser_token_headers: dict[str, str]
) -> None:
    user, headers = await _person(client, db)
    assert (await client.get(ME, headers=headers)).status_code == 200

    deleted = await client.delete(
        f"{settings.API_V1_STR}/users/{user.id}", headers=superuser_token_headers
    )

    assert deleted.status_code == 200, deleted.text
    assert (await client.get(ME, headers=headers)).status_code == 401


async def test_a_change_to_oneself_is_read_back_at_once(
    client: AsyncClient, db: AsyncSession
) -> None:
    _, headers = await _person(client, db)
    assert (await client.get(ME, headers=headers)).status_code == 200
    name = f"renamed {uuid.uuid4()}"

    changed = await client.patch(ME, headers=headers, json={"full_name": name})

    assert changed.status_code == 200, changed.text
    assert (await client.get(ME, headers=headers)).json()["full_name"] == name


async def test_a_bulk_update_of_users_drops_everyone(
    client: AsyncClient, db: AsyncSession
) -> None:
    user, headers = await _person(client, db)
    assert (await client.get(ME, headers=headers)).status_code == 200

    async with async_session_maker() as session:
        await session.exec(
            update(User).where(User.id == user.id).values(is_active=False)  # type: ignore[call-overload]  # sqlmodel types exec() for selects only
        )
        await session.commit()

    assert (await client.get(ME, headers=headers)).status_code == 401


async def test_a_token_naming_no_user_id_is_nobody() -> None:
    async with async_session_maker() as session:
        assert await known.load(session, None) is None
        assert await known.load(session, "not-a-uuid") is None


def _row(user_id: uuid.UUID) -> User:
    return User(id=user_id, email="a@example.com", hashed_password="x")


def test_a_read_that_overlapped_a_write_is_not_kept() -> None:
    cache = known._Known()
    user_id = uuid.uuid4()
    generation = cache.generation

    cache.forget({user_id})
    cache.keep(_row(user_id), generation)

    assert cache.get(user_id) is None


def test_an_entry_lasts_no_longer_than_its_ttl(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    cache = known._Known()
    user_id = uuid.uuid4()
    now = 1000.0
    monkeypatch.setattr(known.time, "monotonic", lambda: now)
    cache.keep(_row(user_id), cache.generation)
    assert cache.get(user_id) is not None

    now += known.TTL_SECONDS + 1

    assert cache.get(user_id) is None
