"""Anthropic's Claude, by an API key or on Amazon Bedrock as an AWS account (D509)."""

import re
from functools import cached_property
from typing import Any

import anthropic
from langchain_anthropic import ChatAnthropic
from langchain_core.language_models import BaseChatModel
from pydantic import PrivateAttr, SecretStr

from app.ai.catalog import ModelInfo, ReasoningEffort
from app.ai.providers.credentials import ApiKey, AwsBedrockAccess, Credential
from app.ai.providers.failures import FailureKind, from_parts
from app.core.translation import say

# What may follow a model's name in Bedrock's id: a date, a version.
_SUFFIX = re.compile(r"^(-\d{8})?(-v\d+(:\d+)?)?$")
# The geography a cross-region inference profile is named by, per region.
_GEOGRAPHIES = (("us-gov-", "us-gov"), ("us-", "us"), ("eu-", "eu"), ("ap-northeast-1", "jp"),
                ("ap-southeast-2", "au"), ("ap-", "apac"), ("ca-", "ca"))


def bedrock_id(model: str, offered: tuple[str, ...], region: str) -> str | None:
    """Bedrock's id for a catalog model among those offered: the global
    inference profile, else the region's geography's, else the model itself."""
    geography = next((name for prefix, name in _GEOGRAPHIES if region.startswith(prefix)), "")
    ranked: list[tuple[int, str]] = []
    for one in offered:
        scope, _, rest = one.partition("anthropic.")
        if not rest.startswith(model) or _SUFFIX.match(rest[len(model) :]) is None:
            continue
        scope = scope.rstrip(".")
        rank = 0 if scope == "global" else 1 if scope == geography else 2 if scope == "" else None
        if rank is not None:
            ranked.append((rank, one))
    return min(ranked)[1] if ranked else None


class _BedrockClaude(ChatAnthropic):
    """ChatAnthropic over Anthropic's Bedrock client: the same Messages API,
    signed with the account's keys instead of an API key."""

    _access: AwsBedrockAccess = PrivateAttr()

    @property
    def _llm_type(self) -> str:
        # Not the direct API's name: top-level cache_control is refused there.
        return "anthropic-bedrock-chat"

    def _bedrock_arguments(self) -> dict[str, Any]:
        access = self._access
        return {
            "aws_access_key": access.access_key,
            "aws_secret_key": access.secret_key,
            "aws_session_token": access.session_token,
            "aws_region": access.region,
            "max_retries": self.max_retries,
            "default_headers": self.default_headers or None,
        }

    @cached_property
    def _client(self) -> anthropic.Client:
        # Bedrock's client is not a subclass, and answers the same methods.
        return anthropic.AnthropicBedrock(**self._bedrock_arguments())  # type: ignore[return-value]  # same API

    @cached_property
    def _async_client(self) -> anthropic.AsyncClient:
        return anthropic.AsyncAnthropicBedrock(**self._bedrock_arguments())  # type: ignore[return-value]  # same API


class AnthropicModels:
    def build(
        self,
        model: ModelInfo,
        credential: Credential,
        *,
        max_output_tokens: int,
        effort: ReasoningEffort | None = None,
    ) -> BaseChatModel:
        # `effort` is the integration's field for Anthropic's
        # `output_config.effort`; it rides beside the adaptive thinking.
        if isinstance(credential, AwsBedrockAccess):
            found = bedrock_id(model.id, credential.models, credential.region)
            if found is None:
                raise ValueError(
                    say("Bedrock offers no {model} to this account in {region}", model=model.name, region=credential.region)
                )
            chat = _BedrockClaude(
                model_name=found,
                # Never sent: the Bedrock client signs with the account's keys.
                api_key=SecretStr("bedrock"),
                max_tokens_to_sample=max_output_tokens,
                thinking=_thinking(model),
                effort=effort if model.reasoning else None,
                output_version="v1",
                timeout=None,
                stop=None,
            )
            chat._access = credential
            return chat
        return ChatAnthropic(
            model_name=model.id,
            api_key=SecretStr(_key(credential)),
            max_tokens_to_sample=max_output_tokens,
            thinking=_thinking(model),
            effort=effort if model.reasoning else None,
            output_version="v1",
            # Stated because the aliased fields read as required to mypy; the
            # run's own timeout bounds an answer (D137).
            timeout=None,
            stop=None,
        )

    def failure(self, error: BaseException) -> FailureKind | None:
        if isinstance(error, anthropic.APIStatusError):
            status = getattr(error, "status_code", None)
            # Bedrock's own refusal: the account may not invoke the model there.
            if status == 403 and "bedrock" in error.request.url.host:
                return "bedrock_refused"
            return from_parts(status, getattr(error, "body", None))
        if isinstance(error, anthropic.APIConnectionError):
            return "unavailable"
        return None


def _key(credential: Credential) -> str:
    if isinstance(credential, ApiKey):
        return credential.value
    raise ValueError(say("This model provider signs in with an API key or an AWS account"))


def _thinking(model: ModelInfo) -> dict[str, Any] | None:
    if not model.reasoning:
        return None
    # Adaptive: every model in the catalog refuses a fixed budget with 400.
    # Summarized, because the default shows nothing and the Thinking step
    # would stay empty (D137).
    return {"type": "adaptive", "display": "summarized"}
