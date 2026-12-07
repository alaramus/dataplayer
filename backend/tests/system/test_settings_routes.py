from collections.abc import AsyncGenerator

import pytest
from httpx import AsyncClient
from sqlmodel import delete
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core import installation
from app.core.config import settings
from app.core.installation import InstallationSetting

URL = f"{settings.API_V1_STR}/installation/settings"


@pytest.fixture
async def clean(db: AsyncSession) -> AsyncGenerator[None]:
    await db.exec(delete(InstallationSetting))
    await db.commit()
    yield
    await db.exec(delete(InstallationSetting))
    await db.commit()
    await installation.load(db, starting=False)


async def test_only_an_administrator_reads_or_changes_the_settings(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    assert (await client.get(URL)).status_code == 401
    assert (await client.get(URL, headers=normal_user_token_headers)).status_code == 403
    response = await client.patch(
        URL,
        json={"values": {"TRANSFER_MAX_ACTIVE": 9}},
        headers=normal_user_token_headers,
    )
    assert response.status_code == 403


async def test_the_list_holds_every_setting_and_no_secret(
    client: AsyncClient, superuser_token_headers: dict[str, str]
) -> None:
    response = await client.get(URL, headers=superuser_token_headers)
    assert response.status_code == 200
    states = {state["name"]: state for state in response.json()}
    assert set(states) == set(installation.FIELDS)
    assert settings.CONNECTOR_SECRET_KEY not in response.text
    assert settings.SECRET_KEY not in response.text
    assert states["DOCKER_SOCKET"]["kind"] == "shown"
    assert states["TRANSFER_MAX_ACTIVE"]["kind"] == "editable"
    assert states["TRANSFER_MAX_ACTIVE"]["minimum"] == 1


@pytest.mark.usefixtures("clean")
async def test_a_change_is_kept_applied_and_undone(
    client: AsyncClient, superuser_token_headers: dict[str, str]
) -> None:
    before = settings.TRANSFER_MAX_ACTIVE
    response = await client.patch(
        URL,
        json={"values": {"TRANSFER_MAX_ACTIVE": before + 3}},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    changed = next(
        state for state in response.json() if state["name"] == "TRANSFER_MAX_ACTIVE"
    )
    assert changed["value"] == before + 3
    assert changed["source"] == "override"
    assert settings.TRANSFER_MAX_ACTIVE == before + 3

    response = await client.delete(
        f"{URL}/TRANSFER_MAX_ACTIVE", headers=superuser_token_headers
    )
    assert response.status_code == 200
    assert response.json()["value"] == before
    assert settings.TRANSFER_MAX_ACTIVE == before


@pytest.mark.usefixtures("clean")
async def test_an_unknown_a_fixed_and_a_wrong_value_are_refused(
    client: AsyncClient, superuser_token_headers: dict[str, str]
) -> None:
    response = await client.patch(
        URL, json={"values": {"NO_SUCH_THING": 1}}, headers=superuser_token_headers
    )
    assert response.status_code == 404
    response = await client.patch(
        URL, json={"values": {"SECRET_KEY": "x"}}, headers=superuser_token_headers
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "installation.not_editable"
    response = await client.patch(
        URL,
        json={"values": {"DOCKER_SOCKET": "/tmp/x"}},
        headers=superuser_token_headers,
    )
    assert response.status_code == 422
    response = await client.patch(
        URL,
        json={"values": {"TRANSFER_MAX_ACTIVE": 0}},
        headers=superuser_token_headers,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["code"] == "installation.value_refused"


@pytest.mark.usefixtures("clean")
async def test_a_mail_password_set_here_is_never_sent_back(
    client: AsyncClient, superuser_token_headers: dict[str, str]
) -> None:
    before = settings.SMTP_PASSWORD
    response = await client.patch(
        URL,
        json={"values": {"SMTP_PASSWORD": "a-mail-secret"}},
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert "a-mail-secret" not in response.text
    password = next(
        state for state in response.json() if state["name"] == "SMTP_PASSWORD"
    )
    assert password["is_set"] is True
    listing = await client.get(URL, headers=superuser_token_headers)
    assert "a-mail-secret" not in listing.text
    await client.delete(f"{URL}/SMTP_PASSWORD", headers=superuser_token_headers)
    assert settings.SMTP_PASSWORD == before


@pytest.mark.usefixtures("clean")
async def test_several_values_are_saved_together_or_not_at_all(
    client: AsyncClient, superuser_token_headers: dict[str, str]
) -> None:
    transfers, runs = settings.TRANSFER_MAX_ACTIVE, settings.QUERY_MAX_ACTIVE_RUNS
    response = await client.patch(
        URL,
        json={
            "values": {"TRANSFER_MAX_ACTIVE": transfers + 1, "QUERY_MAX_ACTIVE_RUNS": 0}
        },
        headers=superuser_token_headers,
    )
    assert response.status_code == 422
    assert response.json()["detail"]["params"]["name"] == "QUERY_MAX_ACTIVE_RUNS"
    assert settings.TRANSFER_MAX_ACTIVE == transfers

    response = await client.patch(
        URL,
        json={
            "values": {
                "TRANSFER_MAX_ACTIVE": transfers + 1,
                "QUERY_MAX_ACTIVE_RUNS": runs + 1,
            }
        },
        headers=superuser_token_headers,
    )
    assert response.status_code == 200
    assert settings.TRANSFER_MAX_ACTIVE == transfers + 1
    assert settings.QUERY_MAX_ACTIVE_RUNS == runs + 1
