"""Gemini on Vertex AI through a Google Cloud account, in place of a key (D502)."""

import asyncio
import time
import uuid
from collections.abc import Generator
from typing import Any

import pytest
from google.auth.exceptions import RefreshError
from google.genai import errors as genai_errors
from httpx import AsyncClient
from pydantic import BaseModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.adapters import cloud
from app.adapters.cloud import IssuedSecret, Region, SecretRequest
from app.adapters.cloud.accounts import GcpServiceAccount
from app.adapters.cloud.requests import GoogleAccessToken
from app.adapters.protocol import AdapterError
from app.ai.catalog import ModelInfo
from app.ai.models import ProviderAccount, ProviderKey
from app.ai.providers import ProviderChatModels
from app.ai.providers.credentials import GoogleCloudAccess, IssuedToken
from app.ai.providers.failures import SENTENCES
from app.ai.providers.gemini import GeminiModels, _AccountCredentials
from app.core.config import settings
from tests.ai.conftest import (
    AI,
    KEY,
    Script,
    Turn,
    new_conversation,
    send,
    settled,
    text,
    user_id_of,
)
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ACCOUNTS = f"{settings.API_V1_STR}/cloud-accounts"
GEMINI = "gemini:gemini-4-carbon"
PROJECT = "trial-project-1"
SERVICE_KEY = (
    '{"type": "service_account", "client_email": "agent@trial-project-1.iam.gserviceaccount.com",'
    ' "private_key": "x"}'
)


class FakeGoogle:
    """Issues `token-<n>` for the key file's project, or fails as told."""

    def __init__(self) -> None:
        self.calls = 0
        self.fails: Exception | None = None
        self.projects: list[str | None] = []

    def issue(self, account: BaseModel, request: SecretRequest) -> IssuedSecret:
        assert isinstance(account, GcpServiceAccount)
        assert isinstance(request, GoogleAccessToken)
        if self.fails is not None:
            raise self.fails
        self.calls += 1
        return IssuedSecret(value=f"token-{self.calls}", expires_at=time.time() + 3600, project=PROJECT)

    def test(self, account: BaseModel) -> str:
        return "Signed in"

    def vertex_locations(self, account: BaseModel, project: str | None) -> list[Region]:
        if self.fails is not None:
            raise self.fails
        self.projects.append(project)
        return [Region("global", ""), Region("europe-west4", "")]


@pytest.fixture
def google() -> Generator[FakeGoogle]:
    fake = FakeGoogle()
    saved = dict(cloud._issuers)
    cloud.register_issuer("gcp", fake)
    try:
        yield fake
    finally:
        cloud._issuers.clear()
        cloud._issuers.update(saved)


@pytest.fixture
async def person(client: AsyncClient, db: AsyncSession) -> dict[str, str]:
    return await authentication_token_from_email(client=client, email=random_email(), db=db)


async def _account(client: AsyncClient, headers: dict[str, str], **settings_: Any) -> str:
    response = await client.post(
        f"{ACCOUNTS}/",
        headers=headers,
        json={
            "name": f"google {uuid.uuid4().hex[:8]}",
            "settings": {"method": "gcp_service_account", "key_json": SERVICE_KEY} | settings_,
        },
    )
    assert response.status_code == 200, response.text
    return str(response.json()["id"])


def _gemini(settings_: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = next(one for one in settings_["keys"] if one["provider"] == "gemini")
    return found


async def test_gemini_and_claude_take_an_account_of_their_cloud(client: AsyncClient, person: dict[str, str]) -> None:
    keys = (await client.get(f"{AI}/settings", headers=person)).json()["keys"]

    assert {one["provider"]: one["account_kind"] for one in keys if one["takes_account"]} == {
        "gemini": "gcp",
        "anthropic": "aws",
    }


@pytest.mark.usefixtures("google")
async def test_an_account_stands_in_for_the_key_and_a_key_for_the_account(
    client: AsyncClient, person: dict[str, str], db: AsyncSession
) -> None:
    account = await _account(client, person)
    await client.put(f"{AI}/keys/gemini", headers=person, json={"key": KEY})

    through = await client.put(
        f"{AI}/keys/gemini/account", headers=person, json={"account_id": account, "location": "europe-west4"}
    )

    assert through.status_code == 200, through.text
    state = _gemini(through.json())
    assert state["set"] is True
    assert state["account"] == {"account_id": account, "location": "europe-west4", "project": None}
    models = (await client.get(f"{AI}/models", headers=person)).json()
    assert all(one["available"] for one in models if one["provider"] == "gemini")
    # The key it replaced is gone, not kept behind the account.
    owner = await user_id_of(client, person)
    assert await db.get(ProviderKey, (owner, "gemini")) is None

    keyed = await client.put(f"{AI}/keys/gemini", headers=person, json={"key": KEY})

    assert _gemini(keyed.json())["account"] is None
    assert _gemini(keyed.json())["set"] is True
    db.expire_all()
    assert await db.get(ProviderAccount, (owner, "gemini")) is None


@pytest.mark.usefixtures("google")
async def test_an_account_is_the_person_s_own_of_google_cloud_and_only_for_gemini(
    client: AsyncClient, person: dict[str, str], db: AsyncSession
) -> None:
    other = await authentication_token_from_email(client=client, email=random_email(), db=db)
    strangers = await _account(client, other)
    aws = await client.post(
        f"{ACCOUNTS}/",
        headers=person,
        json={
            "name": f"aws {uuid.uuid4().hex[:8]}",
            "settings": {
                "method": "aws_access_key",
                "access_key_id": "AKIAIOSFODNN7EXAMPLE",
                "secret_access_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            },
        },
    )
    own = await _account(client, person)

    for refused in (
        await client.put(f"{AI}/keys/gemini/account", headers=person, json={"account_id": strangers}),
        await client.put(f"{AI}/keys/gemini/account", headers=person, json={"account_id": aws.json()["id"]}),
        await client.put(f"{AI}/keys/openai/account", headers=person, json={"account_id": own}),
        await client.put(
            f"{AI}/keys/gemini/account", headers=person, json={"account_id": own, "location": "Europe West"}
        ),
    ):
        assert refused.status_code == 422, refused.text
    assert _gemini((await client.get(f"{AI}/settings", headers=person)).json())["set"] is False


@pytest.mark.usefixtures("google")
async def test_an_answer_is_called_on_vertex_with_the_account_s_token(
    client: AsyncClient, person: dict[str, str], script: Script
) -> None:
    account = await _account(client, person)
    await client.put(f"{AI}/keys/gemini/account", headers=person, json={"account_id": account})
    await client.patch(f"{AI}/settings", headers=person, json={"model_key": GEMINI})
    script.turns = [Turn(pieces=[text("Hello from Vertex")])]

    run = await send(client, person, await new_conversation(client, person), "hi")
    done = await settled(client, person, run["id"])

    assert done["status"] == "succeeded", done
    assert script.built[0][:2] == (GEMINI, f"vertex:{PROJECT}:global:token-1")


@pytest.mark.usefixtures("google")
async def test_a_project_named_wins_over_the_account_s_own(
    client: AsyncClient, person: dict[str, str], script: Script
) -> None:
    account = await _account(client, person)
    await client.put(
        f"{AI}/keys/gemini/account",
        headers=person,
        json={"account_id": account, "location": "us-central1", "project": "billing-project"},
    )
    await client.patch(f"{AI}/settings", headers=person, json={"model_key": GEMINI})

    run = await send(client, person, await new_conversation(client, person), "hi")
    await settled(client, person, run["id"])

    assert script.built[0][1].startswith("vertex:billing-project:us-central1:")


async def test_a_refusing_account_stops_the_answer_before_it_starts_and_says_why(
    client: AsyncClient, person: dict[str, str], script: Script, google: FakeGoogle
) -> None:
    account = await _account(client, person)
    await client.put(f"{AI}/keys/gemini/account", headers=person, json={"account_id": account})
    await client.patch(f"{AI}/settings", headers=person, json={"model_key": GEMINI})
    google.fails = AdapterError("auth", "Google refused these credentials")

    refused = await client.post(
        f"{AI}/conversations/{await new_conversation(client, person)}/messages",
        headers=person,
        data={"text": "hi"},
    )
    checked = await client.post(f"{AI}/keys/gemini/check", headers=person)

    assert refused.status_code == 409, refused.text
    assert "Google refused these credentials" in refused.text
    assert checked.json() == {"ok": False, "message": "Google refused these credentials"}
    assert script.built == []


@pytest.mark.usefixtures("google")
async def test_deleting_the_account_takes_the_way_in_with_it(
    client: AsyncClient, person: dict[str, str]
) -> None:
    account = await _account(client, person)
    await client.put(f"{AI}/keys/gemini/account", headers=person, json={"account_id": account})

    deleted = await client.delete(f"{ACCOUNTS}/{account}", headers=person)

    assert deleted.status_code == 200, deleted.text
    assert _gemini((await client.get(f"{AI}/settings", headers=person)).json())["set"] is False


def _access(renew: Any) -> GoogleCloudAccess:
    return GoogleCloudAccess(
        project=PROJECT,
        location="global",
        token=IssuedToken(value="first", expires_at=time.time() - 10),
        renew=renew,
    )


async def test_a_token_run_out_is_renewed_from_the_sdk_s_thread() -> None:
    async def renew() -> IssuedToken:
        return IssuedToken(value="second", expires_at=time.time() + 3600)

    credentials = _AccountCredentials(_access(renew), asyncio.get_running_loop())
    assert credentials.expired

    await asyncio.to_thread(credentials.refresh, None)

    assert credentials.token == "second"
    assert not credentials.expired


async def test_a_renewal_on_the_loop_s_own_thread_or_refused_by_the_account_is_a_refresh_error() -> None:
    async def refuses() -> IssuedToken:
        raise AdapterError("auth", "Google refused these credentials")

    credentials = _AccountCredentials(_access(refuses), asyncio.get_running_loop())

    with pytest.raises(RefreshError):
        credentials.refresh(None)
    with pytest.raises(RefreshError) as raised:
        await asyncio.to_thread(credentials.refresh, None)
    assert "Google refused" not in str(raised.value)


async def test_a_vertex_model_is_built_for_the_project_and_location() -> None:
    async def renew() -> IssuedToken:
        return IssuedToken(value="second", expires_at=None)

    model = ModelInfo(
        provider="gemini", id="gemini-test", name="Gemini test",
        context_window=1000, max_output_tokens=100, reasoning=False, image_input=False,
    )
    chat = GeminiModels().build(model, _access(renew), max_output_tokens=100)

    assert getattr(chat, "vertexai", None) is True
    assert getattr(chat, "project", None) == PROJECT
    assert getattr(chat, "location", None) == "global"


def test_vertex_refusing_the_account_is_said_as_the_account_s_not_the_key_s() -> None:
    model = ModelInfo(
        provider="gemini", id="gemini-test", name="Gemini test",
        context_window=1000, max_output_tokens=100, reasoning=False, image_input=False,
    )
    denied = genai_errors.ClientError(
        403,
        {
            "error": {
                "code": 403,
                "message": "Permission 'aiplatform.endpoints.predict' denied on resource",
                "status": "PERMISSION_DENIED",
            }
        },
    )
    models = ProviderChatModels()

    assert models.sentence(model, denied) == SENTENCES["account_refused"]
    assert models.sentence(model, RefreshError("x")) == SENTENCES["account_refused"]


async def test_the_key_window_is_offered_the_locations_google_names_for_the_account(
    client: AsyncClient, person: dict[str, str], db: AsyncSession, google: FakeGoogle
) -> None:
    account = await _account(client, person)
    other = await authentication_token_from_email(client=client, email=random_email(), db=db)

    listed = await client.get(f"{ACCOUNTS}/{account}/vertex-locations", headers=person)
    for_project = await client.get(
        f"{ACCOUNTS}/{account}/vertex-locations", headers=person, params={"project": "billing-project"}
    )
    strangers = await client.get(f"{ACCOUNTS}/{account}/vertex-locations", headers=other)
    google.fails = AdapterError("auth", "Google denied listing Vertex AI locations")
    refused = await client.get(f"{ACCOUNTS}/{account}/vertex-locations", headers=person)

    assert listed.json() == [{"name": "global", "title": ""}, {"name": "europe-west4", "title": ""}]
    assert for_project.status_code == 200
    assert google.projects == [None, "billing-project"]
    assert strangers.status_code == 404
    assert refused.status_code == 502
    assert refused.json()["detail"]["message"] == "Google denied listing Vertex AI locations"
