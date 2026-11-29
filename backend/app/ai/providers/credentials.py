"""What a provider is called with: a person's API key, or a Google Cloud
account's token for Vertex AI (D502). Driver-free, so the runner and the
preferences hold one without importing a provider's SDK."""

from collections.abc import Callable, Coroutine
from dataclasses import dataclass, field
from typing import Any

from app.core.translation import say


@dataclass(frozen=True)
class ApiKey:
    value: str

    def __repr__(self) -> str:
        return "ApiKey(<hidden>)"


@dataclass(frozen=True)
class IssuedToken:
    """An access token and when it stops being accepted, seconds since the epoch."""

    value: str
    expires_at: float | None

    def __repr__(self) -> str:
        return "IssuedToken(<hidden>)"


@dataclass(frozen=True)
class GoogleCloudAccess:
    """Vertex AI in a project and a location, as one of the person's Google
    Cloud accounts. `renew` asks the account again, on the event loop the
    credential was made on; the provider calls it when the token runs out in
    the middle of a long answer."""

    project: str
    location: str
    token: IssuedToken
    renew: Callable[[], Coroutine[Any, Any, IssuedToken]] = field(compare=False)

    def __repr__(self) -> str:
        return f"GoogleCloudAccess({self.project}, {self.location})"


type Credential = ApiKey | GoogleCloudAccess


def api_key_of(credential: Credential) -> str:
    """The key of a provider that takes nothing else."""
    if isinstance(credential, ApiKey):
        return credential.value
    raise ValueError(say("This model provider signs in with an API key only"))
