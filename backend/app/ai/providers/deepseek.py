"""DeepSeek, whose API and errors are OpenAI's shape."""

import openai
from langchain_core.language_models import BaseChatModel
from langchain_deepseek import ChatDeepSeek
from pydantic import SecretStr

from app.ai.catalog import ModelInfo, ReasoningEffort
from app.ai.providers.credentials import Credential, api_key_of
from app.ai.providers.failures import FailureKind, from_parts


def _deepseek_effort(effort: ReasoningEffort | None) -> str | None:
    # DeepSeek's buckets are low, high and max; its medium and xhigh are
    # its high, so the scale is sent in the provider's own words.
    if effort in ("medium", "xhigh"):
        return "high"
    return effort


class DeepSeekModels:
    def build(
        self,
        model: ModelInfo,
        credential: Credential,
        *,
        max_output_tokens: int,
        effort: ReasoningEffort | None = None,
    ) -> BaseChatModel:
        # `reasoning_content` must go back to DeepSeek inside a tool loop; the
        # integration keeps it on the message, which the checkpointer stores.
        return ChatDeepSeek(
            model=model.id,
            api_key=SecretStr(api_key_of(credential)),
            max_tokens=max_output_tokens,
            reasoning_effort=_deepseek_effort(effort) if model.reasoning else None,
            output_version="v1",
        )

    def failure(self, error: BaseException) -> FailureKind | None:
        if isinstance(error, openai.APIStatusError):
            return from_parts(
                error.status_code, getattr(error, "body", None), getattr(error, "message", None)
            )
        if isinstance(error, openai.APIConnectionError):
            return "unavailable"
        return None
