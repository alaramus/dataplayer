"""Turning a catalog entry and a key or a cloud account into a chat model, one module per provider.

Each provider's SDK is imported by its own module and nowhere else (D139), so
an upgrade of one has one place to change. That module is imported when its
provider is first asked for, not with this package: a server nobody chats on
holds none of the SDKs. A provider also says what its own
errors mean: the text of a provider's exception is never passed on, because it
may carry the request it failed on (D2c).
"""

import importlib
from typing import TYPE_CHECKING, Protocol

from app.ai.catalog import ChatProvider, ModelInfo, ReasoningEffort
from app.ai.providers.credentials import Credential
from app.ai.providers.failures import SENTENCES, UNKNOWN_FAILURE, FailureKind

if TYPE_CHECKING:
    from langchain_core.language_models import BaseChatModel


class ProviderModels(Protocol):
    """What one provider module offers."""

    def build(
        self,
        model: ModelInfo,
        credential: Credential,
        *,
        max_output_tokens: int,
        effort: ReasoningEffort | None = None,
    ) -> BaseChatModel: ...

    def failure(self, error: BaseException) -> FailureKind | None: ...


class ChatModels(Protocol):
    """The factory the runner is handed, so a test can hand it another."""

    def build(
        self,
        model: ModelInfo,
        credential: Credential,
        *,
        max_output_tokens: int,
        effort: ReasoningEffort | None = None,
    ) -> BaseChatModel: ...

    def sentence(self, model: ModelInfo, error: BaseException) -> str: ...


# The module and class of each provider, imported on first use.
_WHERE: dict[ChatProvider, tuple[str, str]] = {
    "openai": ("openai", "OpenAIModels"),
    "anthropic": ("anthropic", "AnthropicModels"),
    "gemini": ("gemini", "GeminiModels"),
    "deepseek": ("deepseek", "DeepSeekModels"),
}
_loaded: dict[ChatProvider, ProviderModels] = {}


def _provider(name: ChatProvider) -> ProviderModels:
    if name not in _loaded:
        module, cls = _WHERE[name]
        made: ProviderModels = getattr(importlib.import_module(f"app.ai.providers.{module}"), cls)()
        _loaded[name] = made
    return _loaded[name]


class ProviderChatModels:
    """The real factory: the catalog's provider picks the module."""

    def build(
        self,
        model: ModelInfo,
        credential: Credential,
        *,
        max_output_tokens: int,
        effort: ReasoningEffort | None = None,
    ) -> BaseChatModel:
        return _provider(model.provider).build(
            model, credential, max_output_tokens=max_output_tokens, effort=effort
        )

    def sentence(self, model: ModelInfo, error: BaseException) -> str:
        kind = _provider(model.provider).failure(error)
        return UNKNOWN_FAILURE if kind is None else SENTENCES[kind]
