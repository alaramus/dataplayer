from collections.abc import AsyncGenerator

import pytest
from httpx import AsyncClient
from sqlalchemy.exc import IntegrityError
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.users import administrator, crud
from app.users.models import User, UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

USERS = f"{settings.API_V1_STR}/users"


async def _first(db: AsyncSession) -> User:
    user = await crud.get_user_by_email(session=db, email=settings.FIRST_SUPERUSER)
    assert user is not None
    return user


@pytest.fixture
async def superuser(
    client: AsyncClient, db: AsyncSession
) -> AsyncGenerator[tuple[User, dict[str, str]]]:
    """A second superuser, and the administrator back where it was after."""
    password = random_lower_string()
    user = await crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(), password=password, is_superuser=True
        ),
    )
    headers = await user_authentication_headers(
        client=client, email=user.email, password=password
    )
    yield user, headers
    await administrator.hand_over(db, await _first(db))
    await db.refresh(user)
    await crud.delete_user(session=db, user=user)


async def test_the_first_superuser_is_the_administrator(
    client: AsyncClient, superuser_token_headers: dict[str, str], db: AsyncSession
) -> None:
    me = (await client.get(f"{USERS}/me", headers=superuser_token_headers)).json()
    assert me["is_admin"] is True
    found = await administrator.current(db)
    assert found is not None
    assert found.email == settings.FIRST_SUPERUSER


async def test_a_superuser_cannot_touch_the_administrators_account(
    client: AsyncClient,
    db: AsyncSession,
    superuser: tuple[User, dict[str, str]],
) -> None:
    _, headers = superuser
    first = await _first(db)

    for response in (
        await client.delete(f"{USERS}/{first.id}", headers=headers),
        await client.patch(
            f"{USERS}/{first.id}", json={"full_name": "Someone"}, headers=headers
        ),
        await client.post(f"{USERS}/{first.id}/invitation", headers=headers),
        await client.post(f"{USERS}/{first.id}/administrator", headers=headers),
    ):
        assert response.status_code == 403
    await db.refresh(first)
    assert first.is_admin
    assert first.password_set


async def test_a_superuser_still_manages_other_accounts(
    client: AsyncClient,
    db: AsyncSession,
    superuser: tuple[User, dict[str, str]],
) -> None:
    _, headers = superuser
    other = await crud.create_user(
        session=db,
        user_create=UserCreate(email=random_email(), password=random_lower_string()),
    )
    response = await client.patch(
        f"{USERS}/{other.id}", json={"is_active": False}, headers=headers
    )
    assert response.status_code == 200
    assert (await client.delete(f"{USERS}/{other.id}", headers=headers)).status_code == 200


async def test_only_the_administrator_reads_the_servers_settings(
    client: AsyncClient,
    superuser_token_headers: dict[str, str],
    superuser: tuple[User, dict[str, str]],
) -> None:
    _, headers = superuser
    url = f"{settings.API_V1_STR}/installation/settings"
    refused = await client.get(url, headers=headers)
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "auth.not_administrator"
    assert (await client.get(url, headers=superuser_token_headers)).status_code == 200


async def test_the_administrator_stays_an_active_superuser(
    client: AsyncClient, superuser_token_headers: dict[str, str], db: AsyncSession
) -> None:
    first = await _first(db)
    for change in ({"is_active": False}, {"is_superuser": False}):
        response = await client.patch(
            f"{USERS}/{first.id}", json=change, headers=superuser_token_headers
        )
        assert response.status_code == 409
        assert response.json()["detail"]["code"] == "users.administrator_stays"


async def test_the_role_is_handed_on_and_the_one_before_stays_a_superuser(
    client: AsyncClient,
    superuser_token_headers: dict[str, str],
    db: AsyncSession,
    superuser: tuple[User, dict[str, str]],
) -> None:
    second, headers = superuser
    response = await client.post(
        f"{USERS}/{second.id}/administrator", headers=superuser_token_headers
    )
    assert response.status_code == 200
    assert response.json()["is_admin"] is True

    first = await _first(db)
    await db.refresh(first)
    assert first.is_admin is False
    assert first.is_superuser is True
    # The one before is now only a superuser: the new administrator is out of reach.
    response = await client.delete(
        f"{USERS}/{second.id}", headers=superuser_token_headers
    )
    assert response.status_code == 403
    settings_url = f"{settings.API_V1_STR}/installation/settings"
    assert (await client.get(settings_url, headers=headers)).status_code == 200


async def test_the_role_goes_only_to_somebody_who_can_sign_in(
    client: AsyncClient, superuser_token_headers: dict[str, str], db: AsyncSession
) -> None:
    switched_off = await crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(), password=random_lower_string(), is_active=False
        ),
    )
    response = await client.post(
        f"{USERS}/{switched_off.id}/administrator", headers=superuser_token_headers
    )
    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "users.cannot_become_administrator"
    await crud.delete_user(session=db, user=switched_off)


async def test_the_database_holds_one_administrator_at_most(db: AsyncSession) -> None:
    other = await crud.create_user(
        session=db,
        user_create=UserCreate(email=random_email(), password=random_lower_string()),
    )
    other.is_admin = True
    db.add(other)
    with pytest.raises(IntegrityError):
        await db.commit()
    await db.rollback()
    await db.refresh(other)
    await crud.delete_user(session=db, user=other)
