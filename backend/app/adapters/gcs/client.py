"""Google Cloud Storage's JSON API with httpx and an account's token (D493).

Synchronous, as a storage is (D151): every request is made from the worker
thread that asked. The token is asked for through `Token`, which reaches the
event loop the source was made on, and kept until a minute before it expires.
Google's own text never reaches the caller: a refusal is reduced to a kind and
a sentence by its status, as the BigQuery source reduces its own.
"""

import logging
import threading
import time
from collections.abc import Callable, Mapping
from typing import Any
from urllib.parse import quote

import httpx

from app.adapters.cloud import IssuedSecret
from app.adapters.protocol import AdapterError
from app.core.logs import record_failure, with_ref
from app.core.translation import N_, say

logger = logging.getLogger(__name__)

API = "https://storage.googleapis.com/storage/v1"
UPLOAD = "https://storage.googleapis.com/upload/storage/v1"
TIMEOUT_SECONDS = 30.0
# Asked again this long before Google stops taking the token.
_RENEW_SECONDS = 60.0

# The account's token now, asked for from a worker thread.
type Token = Callable[[], IssuedSecret]


class PreconditionFailed(Exception):
    """A generation precondition did not hold: a taken name, a changed version."""


def object_url(bucket: str, name: str, *, upload: bool = False) -> str:
    base = UPLOAD if upload else API
    if name == "":
        return f"{base}/b/{quote(bucket, safe='')}/o"
    return f"{base}/b/{quote(bucket, safe='')}/o/{quote(name, safe='')}"


def bucket_url(bucket: str = "") -> str:
    return f"{API}/b" if bucket == "" else f"{API}/b/{quote(bucket, safe='')}"


class GcsClient:
    """One connection's requests, signed with its account's current token."""

    def __init__(self, token: Token, transport: httpx.BaseTransport | None = None) -> None:
        self._token = token
        self._kept: IssuedSecret | None = None
        self._lock = threading.Lock()
        self._http = httpx.Client(timeout=TIMEOUT_SECONDS, transport=transport)

    @property
    def project(self) -> str | None:
        """The project the account's key file names, once a token was issued."""
        return self._issued().project

    def _issued(self) -> IssuedSecret:
        with self._lock:
            kept = self._kept
            if kept is None or (
                kept.expires_at is not None and kept.expires_at - _RENEW_SECONDS < time.time()
            ):
                kept = self._token()
                self._kept = kept
            return kept

    def request(
        self,
        method: str,
        url: str,
        *,
        params: Mapping[str, str] | None = None,
        json: Any = None,
        content: bytes | None = None,
        headers: Mapping[str, str] | None = None,
        accept: tuple[int, ...] = (200,),
    ) -> httpx.Response:
        """The answer, or a refusal as a kind: a 404 is FileNotFoundError and
        a 412 PreconditionFailed, for the storage to word."""
        sent = {"Authorization": f"Bearer {self._issued().value}", **(headers or {})}
        try:
            answer = self._http.request(
                method, url, params=params, json=json, content=content, headers=sent
            )
        except httpx.TimeoutException:
            raise AdapterError("timeout", say("Google Cloud Storage did not answer in time")) from None
        except httpx.HTTPError:
            raise AdapterError(
                "network", say("Google Cloud Storage could not be reached; check the network")
            ) from None
        if answer.status_code in accept:
            return answer
        raise refusal(answer)


def refusal(answer: httpx.Response) -> Exception:
    """A status worded without Google's text, which names buckets and keys."""
    status = answer.status_code
    if status == 404:
        return FileNotFoundError(say("That is no longer in the store"))
    if status == 412:
        return PreconditionFailed()
    if status == 401:
        return AdapterError("auth", say("Google refused the account's token; test the account in Preferences"))
    if status == 403:
        return AdapterError(
            "auth", say("Google denied this; the account needs a Storage role on this project or bucket")
        )
    if status == 409:
        return FileExistsError(say("That name is taken"))
    if status == 429:
        return AdapterError("unknown", say("Google asked to slow down; try again in a moment"))
    ref = record_failure(logger, N_("Google Cloud Storage refused a request"), _Refused(status))
    return AdapterError("unknown", with_ref(say("Google Cloud Storage refused the request"), ref))


class _Refused(Exception):
    """Logged by status alone: the body may name what the caller may not see."""

    def __init__(self, status: int) -> None:
        super().__init__(f"HTTP {status}")
