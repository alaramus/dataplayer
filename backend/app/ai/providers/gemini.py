"""Google's Gemini, by an API key or on Vertex AI as a Google Cloud account (D502)."""

import asyncio
import threading
from datetime import UTC, datetime
from typing import Literal

from google.auth.credentials import Credentials
from google.auth.exceptions import RefreshError
from google.auth.transport import Request
from google.genai import errors
from langchain_core.language_models import BaseChatModel
from langchain_google_genai import ChatGoogleGenerativeAI
from pydantic import SecretStr

from app.ai.catalog import ModelInfo, ReasoningEffort
from app.ai.providers.credentials import (
    ApiKey,
    Credential,
    GoogleCloudAccess,
    IssuedToken,
)
from app.ai.providers.failures import FailureKind, from_parts
from app.core.translation import say

# How long a thread of the SDK waits for the account to issue a new token.
RENEW_SECONDS = 30.0
# Vertex names its own service when it refuses: a missing role or an API not
# enabled in the project, which is the account's doing and not a key's.
_VERTEX_HINTS = ("aiplatform", "vertex ai")


def _thinking_level(
    effort: ReasoningEffort | None,
) -> Literal["minimal", "low", "medium", "high"] | None:
    # The installed integration accepts minimal..high only, so the scale's
    # xhigh and max are Gemini's high here; nothing above high is sent.
    match effort:
        case "low" | "medium" | "high":
            return effort
        case "xhigh" | "max":
            return "high"
        case None:
            return None


class GeminiModels:
    def build(
        self,
        model: ModelInfo,
        credential: Credential,
        *,
        max_output_tokens: int,
        effort: ReasoningEffort | None = None,
    ) -> BaseChatModel:
        # Thought summaries only arrive when asked for; thought signatures go
        # back inside a tool loop through the message the checkpointer stores.
        if isinstance(credential, ApiKey):
            return ChatGoogleGenerativeAI(
                model=model.id,
                google_api_key=SecretStr(credential.value),
                max_output_tokens=max_output_tokens,
                include_thoughts=model.reasoning,
                reasoning_effort=_thinking_level(effort) if model.reasoning else None,
                output_version="v1",
            )
        if not isinstance(credential, GoogleCloudAccess):
            raise ValueError(say("This model provider signs in with an API key or a Google Cloud account"))
        return ChatGoogleGenerativeAI(
            model=model.id,
            vertexai=True,
            project=credential.project,
            location=credential.location,
            credentials=_AccountCredentials(credential, asyncio.get_running_loop()),
            max_output_tokens=max_output_tokens,
            include_thoughts=model.reasoning,
            reasoning_effort=_thinking_level(effort) if model.reasoning else None,
            output_version="v1",
        )

    def failure(self, error: BaseException) -> FailureKind | None:
        # LangChain re-raises a 4xx as an error of its own that carries only a
        # sentence; the SDK's error, with the status and the body, is its cause.
        # Read at the surface, a spent free-tier quota said "could not answer".
        seen: BaseException | None = error
        while seen is not None:
            if isinstance(seen, RefreshError):
                return "account_refused"
            if isinstance(seen, errors.APIError):
                code = getattr(seen, "code", None)
                details = getattr(seen, "details", None)
                message = getattr(seen, "message", None)
                if code == 403 and _mentions_vertex(details, message):
                    return "account_refused"
                return from_parts(code, details, message)
            seen = seen.__cause__
        return None


def _mentions_vertex(*values: object) -> bool:
    haystack = " ".join(str(value).lower() for value in values if value)
    return any(hint in haystack for hint in _VERTEX_HINTS)


class _AccountCredentials(Credentials):
    """A token the account issued, asked for again when it runs out.

    google-genai refreshes in a thread of its own (`asyncio.to_thread`), so a
    new token is asked of the account on the loop that made the credential and
    waited for here. Refreshing on that loop's own thread would wait for ever,
    and is refused instead.
    """

    def __init__(self, access: GoogleCloudAccess, loop: asyncio.AbstractEventLoop) -> None:
        super().__init__()  # type: ignore[no-untyped-call]  # google-auth's constructor is untyped
        self._renew = access.renew
        self._loop = loop
        self._loop_thread = threading.get_ident()
        self._take(access.token)

    def _take(self, token: IssuedToken) -> None:
        self.token = token.value
        # google-auth compares a naive expiry in UTC.
        self.expiry = (
            None
            if token.expires_at is None
            else datetime.fromtimestamp(token.expires_at, UTC).replace(tzinfo=None)
        )

    def refresh(self, request: Request) -> None:
        if threading.get_ident() == self._loop_thread:
            raise RefreshError("a token cannot be renewed on the event loop's own thread")
        try:
            token = asyncio.run_coroutine_threadsafe(self._renew(), self._loop).result(
                timeout=RENEW_SECONDS
            )
        except Exception:
            # The account's own refusal is already a safe sentence, but the
            # SDK wraps whatever is raised here; the kind is what crosses.
            raise RefreshError("the Google Cloud account did not issue a token") from None
        self._take(token)
