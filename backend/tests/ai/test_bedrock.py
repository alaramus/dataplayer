"""Claude on Amazon Bedrock through an AWS account, in place of a key (D509).

The account's issuer is a fake here: Bedrock's model lists have no moto, and
only a real account can say Bedrock accepts its keys.
"""

import time
import uuid
from collections.abc import Generator
from typing import Any

import anthropic
import httpx
import pytest
from httpx import AsyncClient
from pydantic import BaseModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.adapters import cloud
from app.adapters.cloud import IssuedSecret, SecretRequest
from app.adapters.cloud.accounts import AwsAccessKey
from app.adapters.cloud.requests import BedrockAccess
from app.adapters.protocol import AdapterError
from app.ai.catalog import ModelInfo
from app.ai.providers.anthropic import AnthropicModels, bedrock_id
from app.ai.providers.credentials import AwsBedrockAccess
from app.core.config import settings
from tests.ai.conftest import AI, Script, Turn, new_conversation, send, settled, text
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

ACCOUNTS = f"{settings.API_V1_STR}/cloud-accounts"
OFFERED = (
    "anthropic.claude-sonnet-5-5-20261101-v1:0",
    "eu.anthropic.claude-sonnet-5-5-20261101-v1:0",
    "global.anthropic.claude-sonnet-5-5-20261101-v1:0",
    "us.anthropic.claude-haiku-5-5-20261101-v1:0",
    "anthropic.claude-sonnet-5-5-1-20261201-v1:0",
)


class FakeAws:
    """Issues keys and Bedrock's list for the region asked, or fails as told."""

    def __init__(self) -> None:
        self.regions: list[str] = []
        self.fails: Exception | None = None

    def issue(self, account: BaseModel, request: SecretRequest) -> IssuedSecret:
        assert isinstance(account, AwsAccessKey)
        assert isinstance(request, BedrockAccess)
        if self.fails is not None:
            raise self.fails
        self.regions.append(request.region)
        return IssuedSecret(
            value="secret",
            user="AKIAEXAMPLE",
            expires_at=time.time() + 3600,
            region=request.region,
            described={"models": list(OFFERED)},
        )

    def test(self, account: BaseModel) -> str:
        return "Signed in"


@pytest.fixture
def aws() -> Generator[FakeAws]:
    fake = FakeAws()
    saved = dict(cloud._issuers)
    cloud.register_issuer("aws", fake)
    try:
        yield fake
    finally:
        cloud._issuers.clear()
        cloud._issuers.update(saved)


@pytest.fixture
async def person(client: AsyncClient, db: AsyncSession) -> dict[str, str]:
    return await authentication_token_from_email(client=client, email=random_email(), db=db)


async def _aws_account(client: AsyncClient, headers: dict[str, str]) -> str:
    response = await client.post(
        f"{ACCOUNTS}/",
        headers=headers,
        json={
            "name": f"aws {uuid.uuid4().hex[:8]}",
            "settings": {
                "method": "aws_access_key",
                "access_key_id": "AKIAIOSFODNN7EXAMPLE",
                "secret_access_key": "wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
            },
        },
    )
    assert response.status_code == 200, response.text
    return str(response.json()["id"])


def _claude(settings_: dict[str, Any]) -> dict[str, Any]:
    found: dict[str, Any] = next(one for one in settings_["keys"] if one["provider"] == "anthropic")
    return found


def test_the_global_profile_wins_then_the_geography_then_the_model() -> None:
    assert bedrock_id("claude-sonnet-5-5", OFFERED, "eu-west-1") == "global.anthropic.claude-sonnet-5-5-20261101-v1:0"
    without_global = tuple(one for one in OFFERED if not one.startswith("global."))
    assert bedrock_id("claude-sonnet-5-5", without_global, "eu-west-1") == "eu.anthropic.claude-sonnet-5-5-20261101-v1:0"
    assert bedrock_id("claude-sonnet-5-5", without_global, "ap-south-1") == "anthropic.claude-sonnet-5-5-20261101-v1:0"
    # Another geography's profile is not called from here.
    assert bedrock_id("claude-haiku-5-5", OFFERED, "eu-west-1") is None
    assert bedrock_id("claude-haiku-5-5", OFFERED, "us-east-2") == "us.anthropic.claude-haiku-5-5-20261101-v1:0"
    assert bedrock_id("claude-opus-5-5", OFFERED, "us-east-1") is None


def _model(model_id: str = "claude-sonnet-5-5") -> ModelInfo:
    return ModelInfo(
        provider="anthropic",
        id=model_id,
        name="Claude",
        context_window=200_000,
        max_output_tokens=8192,
        reasoning=True,
        image_input=True,
    )


def _access() -> AwsBedrockAccess:
    return AwsBedrockAccess(
        region="eu-west-1", access_key="AKIAEXAMPLE", secret_key="secret", session_token=None, models=OFFERED
    )


def test_a_bedrock_model_is_signed_with_the_account_s_keys_in_its_region() -> None:
    chat: Any = AnthropicModels().build(_model(), _access(), max_output_tokens=1024)

    assert chat.model == "global.anthropic.claude-sonnet-5-5-20261101-v1:0"
    client = chat._async_client
    assert isinstance(client, anthropic.AsyncAnthropicBedrock)
    assert client.aws_region == "eu-west-1"
    assert "bedrock-runtime.eu-west-1" in str(client.base_url)
    assert "secret" not in repr(_access())
    with pytest.raises(ValueError, match="Bedrock offers no Claude"):
        AnthropicModels().build(_model("claude-opus-5-5"), _access(), max_output_tokens=1024)


def test_bedrock_refusing_the_model_is_said_as_the_account_s() -> None:
    request = httpx.Request("POST", "https://bedrock-runtime.eu-west-1.amazonaws.com/model/x/invoke")
    refused = anthropic.PermissionDeniedError(
        "denied", response=httpx.Response(403, request=request), body={"message": "no access"}
    )

    assert AnthropicModels().failure(refused) == "bedrock_refused"


@pytest.mark.usefixtures("aws")
async def test_claude_is_called_on_bedrock_through_an_aws_account(
    client: AsyncClient, person: dict[str, str], script: Script
) -> None:
    account = await _aws_account(client, person)

    through = await client.put(
        f"{AI}/keys/anthropic/account", headers=person, json={"account_id": account, "location": "eu-west-1"}
    )

    assert through.status_code == 200, through.text
    state = _claude(through.json())
    assert state["set"] is True and state["account_kind"] == "aws"
    assert state["account"] == {"account_id": account, "location": "eu-west-1", "project": None}
    model = next(one for one in (await client.get(f"{AI}/models", headers=person)).json() if one["provider"] == "anthropic")
    assert model["available"] is True
    await client.patch(f"{AI}/settings", headers=person, json={"model_key": model["key"]})
    script.turns = [Turn(pieces=[text("Hello from Bedrock")])]

    run = await send(client, person, await new_conversation(client, person), "hi")
    done = await settled(client, person, run["id"])

    assert done["status"] == "succeeded", done
    assert script.built[0][1].startswith("bedrock:eu-west-1:AKIAEXAMPLE:")


@pytest.mark.usefixtures("aws")
async def test_claude_takes_only_an_aws_account_in_a_region(
    client: AsyncClient, person: dict[str, str]
) -> None:
    account = await _aws_account(client, person)
    google = await client.post(
        f"{ACCOUNTS}/",
        headers=person,
        json={
            "name": f"google {uuid.uuid4().hex[:8]}",
            "settings": {
                "method": "gcp_service_account",
                "key_json": '{"type": "service_account", "client_email": "a@p-123456.iam.gserviceaccount.com", "private_key": "x"}',
            },
        },
    )

    for refused in (
        await client.put(f"{AI}/keys/anthropic/account", headers=person, json={"account_id": google.json()["id"], "location": "eu-west-1"}),
        await client.put(f"{AI}/keys/anthropic/account", headers=person, json={"account_id": account, "location": "global"}),
        await client.put(f"{AI}/keys/gemini/account", headers=person, json={"account_id": account}),
    ):
        assert refused.status_code == 422, refused.text
    assert _claude((await client.get(f"{AI}/settings", headers=person)).json())["set"] is False


async def test_a_refusing_aws_account_fails_the_check_with_its_own_sentence(
    client: AsyncClient, person: dict[str, str], aws: FakeAws
) -> None:
    account = await _aws_account(client, person)
    aws.fails = AdapterError("auth", "AWS denied listing Bedrock's models")

    checked = await client.post(
        f"{AI}/keys/anthropic/check",
        headers=person,
        json={"account": {"account_id": account, "location": "us-east-1"}},
    )

    assert checked.status_code == 200, checked.text
    assert checked.json() == {"ok": False, "message": "AWS denied listing Bedrock's models"}
