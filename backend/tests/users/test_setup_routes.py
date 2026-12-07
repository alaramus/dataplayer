"""Claiming an installation with the code from the log (D546)."""

from collections.abc import Iterator

import pytest
from httpx import AsyncClient
from sqlmodel import delete
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.main import app
from app.users import administrator, crud, setup_routes
from app.users.first_admin import FirstAdmin, new_code
from app.users.models import User
from tests.utils.utils import random_email

URL = f"{settings.API_V1_STR}/setup/"


@pytest.fixture
def first() -> Iterator[FirstAdmin]:
    """A fresh claim in place of the one the lifespan made, put back after."""
    kept = app.state.first_admin
    claim = FirstAdmin()
    app.state.first_admin = claim
    yield claim
    app.state.first_admin = kept


@pytest.fixture
def nobody_yet(monkeypatch: pytest.MonkeyPatch) -> None:
    """The suite's own accounts exist throughout, so emptiness is pretended."""

    async def nobody(_: AsyncSession) -> bool:
        return False

    monkeypatch.setattr(setup_routes, "anyone_exists", nobody)


def test_a_code_is_three_groups_without_look_alike_characters() -> None:
    code = new_code()

    groups = code.split("-")
    assert [len(group) for group in groups] == [4, 4, 4]
    assert not set("".join(groups)) & set("01OI")


def test_the_code_is_accepted_however_it_was_typed() -> None:
    claim = FirstAdmin()
    code = claim.open()

    assert claim.accepts(code.lower().replace("-", " "))
    assert not claim.accepts("AAAA-AAAA-AAAA")
    claim.close()
    assert not claim.accepts(code)


@pytest.mark.usefixtures("db")
async def test_an_installation_with_accounts_waits_for_nobody(
    client: AsyncClient, first: FirstAdmin
) -> None:
    code = first.open()

    state = await client.get(URL)
    assert state.status_code == 200
    assert state.json() == {"waiting": False}

    claimed = await client.post(
        URL, json={"code": code, "email": random_email(), "password": "a-long-password"}
    )
    assert claimed.status_code == 409
    assert claimed.json()["detail"]["code"] == "setup.done"


@pytest.mark.usefixtures("nobody_yet")
async def test_a_wrong_code_makes_nobody(
    client: AsyncClient, db: AsyncSession, first: FirstAdmin
) -> None:
    first.open()
    email = random_email()

    r = await client.post(URL, json={"code": "AAAA-AAAA-AAAA", "email": email, "password": "a-long-password"})

    assert r.status_code == 403
    assert r.json()["detail"]["code"] == "setup.wrong_code"
    assert await crud.get_user_by_email(session=db, email=email) is None
    assert first.waiting


@pytest.mark.usefixtures("nobody_yet")
async def test_the_right_code_makes_a_signed_in_administrator_once(
    client: AsyncClient, db: AsyncSession, first: FirstAdmin
) -> None:
    code = first.open()
    email = random_email()
    try:
        r = await client.post(
            URL, json={"code": code, "email": email, "password": "a-long-password"}
        )
        assert r.status_code == 200
        me = await client.get(
            f"{settings.API_V1_STR}/users/me",
            headers={"Authorization": f"Bearer {r.json()['access_token']}"},
        )
        assert me.json()["email"] == email
        assert me.json()["is_superuser"] is True
        assert me.json()["is_admin"] is True

        again = await client.post(
            URL, json={"code": code, "email": random_email(), "password": "a-long-password"}
        )
        assert again.status_code == 409
        assert not first.waiting
    finally:
        # The claim made the administrator: give the role back to the suite's.
        suite = await crud.get_user_by_email(session=db, email=settings.FIRST_SUPERUSER)
        assert suite is not None
        await administrator.hand_over(db, suite)
        await db.exec(delete(User).where(User.email == email))  # type: ignore[arg-type]  # SQLModel types the column as str
        await db.commit()


async def test_a_short_password_is_refused_before_the_code_is_read(
    client: AsyncClient, first: FirstAdmin
) -> None:
    code = first.open()

    r = await client.post(URL, json={"code": code, "email": random_email(), "password": "short"})

    assert r.status_code == 422
    assert first.waiting
