"""The administrator's update offer: who, where, and what a press writes (D553)."""

from collections.abc import AsyncGenerator

import pytest
from httpx import AsyncClient
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings
from app.jobs.models import Job
from app.updates.versions import CheckUnavailable
from app.users import crud as user_crud
from app.users.models import User, UserCreate
from tests.utils.user import user_authentication_headers
from tests.utils.utils import random_email, random_lower_string

UPDATE = f"{settings.API_V1_STR}/installation/update"


@pytest.fixture
async def clean(db: AsyncSession) -> AsyncGenerator[None]:
    await db.exec(delete(Job).where(col(Job.kind) == "installation.update"))
    await db.commit()
    yield
    await db.exec(delete(Job).where(col(Job.kind) == "installation.update"))
    await db.commit()


@pytest.fixture
async def other_superuser(
    client: AsyncClient, db: AsyncSession
) -> AsyncGenerator[tuple[User, dict[str, str]]]:
    """A superuser who is not the administrator, made for one test."""
    password = random_lower_string()
    user = await user_crud.create_user(
        session=db,
        user_create=UserCreate(
            email=random_email(), password=password, is_superuser=True
        ),
    )
    headers = await user_authentication_headers(
        client=client, email=user.email, password=password
    )
    yield user, headers
    await user_crud.delete_user(session=db, user=user)


@pytest.fixture
def place(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "DATAPLAYER_IMAGE_VERSION", "1.2.3")
    monkeypatch.setattr(settings, "DEPLOYMENT_PLACE", "local")


async def test_only_the_administrator_is_offered_the_update(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
    other_superuser: tuple[User, dict[str, str]],
) -> None:
    assert (await client.get(UPDATE)).status_code == 401
    assert (await client.get(UPDATE, headers=normal_user_token_headers)).status_code == 403
    # A superuser who is not the one administrator: the settings are not
    # theirs to read, let alone to update from (D549).
    _, other_headers = other_superuser
    refused = await client.get(UPDATE, headers=other_headers)
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "auth.not_administrator"

    response = await client.get(UPDATE, headers=superuser_token_headers)
    assert response.status_code == 200
    assert response.json()["current_version"] == settings.DATAPLAYER_IMAGE_VERSION


@pytest.mark.usefixtures("place", "clean")
async def test_the_state_names_the_place_without_asking_anywhere(
    client: AsyncClient, superuser_token_headers: dict[str, str]
) -> None:
    response = await client.get(UPDATE, headers=superuser_token_headers)

    assert response.status_code == 200
    state = response.json()
    assert state["current_version"] == "1.2.3"
    assert state["place"] == "local"
    assert state["can_update"] is True
    assert state["blocked_reason"] is None
    assert state["latest_version"] is None


@pytest.mark.usefixtures("clean")
async def test_an_internet_installation_is_told_why_and_refuses(
    client: AsyncClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(settings, "DEPLOYMENT_PLACE", "internet")

    state = await client.get(UPDATE, headers=superuser_token_headers)
    assert state.json()["can_update"] is False
    assert state.json()["blocked_reason"] == "internet"

    refused = await client.post(UPDATE, headers=superuser_token_headers)
    assert refused.status_code == 403
    assert refused.json()["detail"]["code"] == "update.blocked"
    assert refused.json()["detail"]["params"] == {"place": "internet"}


@pytest.mark.usefixtures("place", "clean")
async def test_the_check_reports_the_newest_release(
    client: AsyncClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def newest(_image: str) -> str:
        return "1.3.0"

    monkeypatch.setattr("app.updates.routes.newest_version", newest)
    response = await client.post(f"{UPDATE}/check", headers=superuser_token_headers)

    assert response.status_code == 200
    assert response.json()["latest_version"] == "1.3.0"
    assert response.json()["update_available"] is True


@pytest.mark.usefixtures("place", "clean")
async def test_a_failed_check_is_an_unavailable_state_not_a_version(
    client: AsyncClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def newest(_image: str) -> str:
        raise CheckUnavailable("away")

    monkeypatch.setattr("app.updates.routes.newest_version", newest)
    response = await client.post(f"{UPDATE}/check", headers=superuser_token_headers)

    assert response.status_code == 200
    assert response.json()["check_unavailable"] is True
    assert response.json()["latest_version"] is None


@pytest.mark.usefixtures("place", "clean")
async def test_a_press_writes_one_job_for_the_updater(
    client: AsyncClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
    db: AsyncSession,
) -> None:
    async def newest(_image: str) -> str:
        return "1.3.0"

    monkeypatch.setattr("app.updates.routes.newest_version", newest)
    response = await client.post(UPDATE, headers=superuser_token_headers)

    assert response.status_code == 202
    job = response.json()
    assert job["kind"] == "installation.update"
    assert job["parameters"] == {
        "image": "alaramus/dataplayer",
        "from_version": "1.2.3",
        "to_version": "1.3.0",
    }
    stored = (
        await db.exec(select(Job).where(col(Job.kind) == "installation.update"))
    ).one()
    assert stored.process == "updater"
    assert stored.state == "queued"

    again = await client.post(UPDATE, headers=superuser_token_headers)
    assert again.status_code == 409
    assert again.json()["detail"]["code"] == "update.already_running"


@pytest.mark.usefixtures("place", "clean")
async def test_no_newer_version_writes_no_job(
    client: AsyncClient,
    superuser_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def newest(_image: str) -> str:
        return "1.2.3"

    monkeypatch.setattr("app.updates.routes.newest_version", newest)
    response = await client.post(UPDATE, headers=superuser_token_headers)

    assert response.status_code == 409
    assert response.json()["detail"]["code"] == "update.not_available"
