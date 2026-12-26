"""The models the agent may use, read from one file and checked strictly (D140).

The list changes with a release and nowhere else: `models.json` beside this
module is the whole of it. A file that does not validate stops the server from
starting, and a test reads it in CI, so a typo is found before anybody opens the
settings.
"""

from functools import cache
from pathlib import Path
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field, TypeAdapter, model_validator

ChatProvider = Literal["openai", "anthropic", "deepseek", "gemini"]
Provider = ChatProvider | Literal["typesafe"]

# How each provider is named wherever a person reads it: the settings, the
# list of models, a message asking for its key. The one copy — the client is
# sent it with every model rather than keeping a list of its own, which
# dropped the models of any provider it had not heard of.
PROVIDER_TITLES: dict[Provider, str] = {
    "openai": "OpenAI",
    "anthropic": "Anthropic",
    "deepseek": "DeepSeek",
    "gemini": "Gemini",
    "typesafe": "TypeSafe (Jev)",
}

# Where a person signs in and creates a key, offered beside the key field so a
# first key is one click away. Kept beside the titles for the same reason.
PROVIDER_KEY_PAGES: dict[Provider, str] = {
    "openai": "https://platform.openai.com/api-keys",
    "anthropic": "https://console.anthropic.com/settings/keys",
    "deepseek": "https://platform.deepseek.com/api_keys",
    "gemini": "https://aistudio.google.com/apikey",
    "typesafe": "https://console.typesafe.ai/keys",
}

PROVIDERS: tuple[Provider, ...] = tuple(PROVIDER_TITLES)
CHAT_PROVIDERS: tuple[ChatProvider, ...] = ("openai", "anthropic", "deepseek", "gemini")
# Reached through a cloud account as well as by a key, and the account's
# kind: Gemini on Vertex AI (D502), Claude on Amazon Bedrock (D509).
AccountKindOf = Literal["gcp", "aws"]
ACCOUNT_KINDS: dict[Provider, AccountKindOf] = {"gemini": "gcp", "anthropic": "aws"}
ACCOUNT_PROVIDERS: frozenset[Provider] = frozenset(ACCOUNT_KINDS)

# Jev's automatic choice: one provider, or every provider with a key (D157).
# Stored as text like the fallback model key, so `all` is a release rather
# than a migration of the column's type.
AutoProvider = ChatProvider | Literal["all"]

# How hard a model works before it answers: one scale over every provider's
# own parameter, chosen beside the model (D140). Nothing chosen sends
# nothing, and the provider's own default stands.
ReasoningEffort = Literal["low", "medium", "high", "xhigh", "max"]
EFFORTS: tuple[ReasoningEffort, ...] = ("low", "medium", "high", "xhigh", "max")


def chat_provider_of(value: str | None) -> ChatProvider | None:
    return next((provider for provider in CHAT_PROVIDERS if provider == value), None)


def auto_provider_of(value: str | None) -> AutoProvider | None:
    if value == "all":
        return "all"
    return chat_provider_of(value)


def effort_of(value: str | None) -> ReasoningEffort | None:
    """The stored text as the closed set it is, like `auto_provider_of`:
    a level a later release stopped offering reads as no choice held."""
    return next((effort for effort in EFFORTS if effort == value), None)


CATALOG_FILE = Path(__file__).with_name("models.json")


class ModelInfo(BaseModel):
    """One model, and what the agent needs to know about it before calling it."""

    model_config = ConfigDict(extra="forbid", frozen=True)

    provider: ChatProvider
    id: str = Field(min_length=1, max_length=128)
    name: str = Field(min_length=1, max_length=128)
    # Tokens in and out. The window decides when a conversation is summarised
    # (AI6); the output ceiling bounds one answer together with the setting.
    context_window: int = Field(gt=0)
    max_output_tokens: int = Field(gt=0)
    reasoning: bool
    image_input: bool

    @property
    def key(self) -> str:
        """The model as a preference stores it: two providers may share an id."""
        return f"{self.provider}:{self.id}"


class ModelCatalog(BaseModel):
    model_config = ConfigDict(extra="forbid", frozen=True)

    models: tuple[ModelInfo, ...]

    @model_validator(mode="after")
    def _one_entry_per_model(self) -> ModelCatalog:
        seen: set[str] = set()
        for model in self.models:
            if model.key in seen:
                raise ValueError(f"{model.key} is listed twice")
            seen.add(model.key)
        return self

    def find(self, key: str | None) -> ModelInfo | None:
        """The model a stored choice names, or nothing if the file dropped it."""
        return next((model for model in self.models if model.key == key), None)


_ENTRIES: TypeAdapter[list[ModelInfo]] = TypeAdapter(list[ModelInfo])


def read(path: Path = CATALOG_FILE) -> ModelCatalog:
    """Read and validate a catalog file. Raises on anything it does not accept."""
    entries = _ENTRIES.validate_json(path.read_bytes())
    return ModelCatalog(models=tuple(entries))


@cache
def catalog() -> ModelCatalog:
    """The catalog this build shipped with, read once per process."""
    return read()
