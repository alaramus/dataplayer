"""What a Google Cloud account is asked for, answered through google-auth (D453–D455).

Synchronous: the caller runs every method in a thread. A token is an OAuth 2
access token for the scope the question needs; Secret Manager is read over its
REST API with that token, so no gRPC client is installed. Refusals are worded
from the exception's class and the HTTP status, never from Google's text.
"""

import base64
import json
import time
from dataclasses import replace
from datetime import UTC, datetime
from typing import Any

import google.auth
import requests
from google.auth import impersonated_credentials
from google.auth.credentials import Credentials, Signing
from google.auth.exceptions import DefaultCredentialsError, RefreshError, TransportError
from google.auth.transport.requests import AuthorizedSession, Request
from google.oauth2 import service_account
from pydantic import BaseModel

from app.adapters.cloud import IssuedSecret, ManagedCluster, Region, SecretRequest
from app.adapters.cloud.accounts import GcpDefault, GcpServiceAccount
from app.adapters.cloud.requests import (
    AlloyDbToken,
    CloudSqlToken,
    GoogleAccessToken,
    GoogleSignature,
    GoogleSignerIdentity,
    StoredSecret,
)
from app.adapters.cloud.stored import read_secret
from app.adapters.protocol import AdapterError
from app.core.translation import say

CLOUD_PLATFORM = "https://www.googleapis.com/auth/cloud-platform"
# What Cloud SQL's IAM database authentication takes for a password.
SQL_LOGIN = "https://www.googleapis.com/auth/sqlservice.login"
# AlloyDB's, which it takes beside `cloud-platform` and Cloud SQL's not at all;
# the narrow one, since a direct connection cannot verify the server (D492).
ALLOYDB_LOGIN = "https://www.googleapis.com/auth/alloydb.login"
SECRET_MANAGER = "https://secretmanager.googleapis.com/v1"
CONTAINER = "https://container.googleapis.com/v1"
VERTEX = "https://aiplatform.googleapis.com/v1"
TIMEOUT_SECONDS = 20
# An impersonated token's life; Google's longest without an organisation policy.
IMPERSONATED_SECONDS = 3600

type GcpSettings = GcpServiceAccount | GcpDefault


class GcpIssuer:
    def issue(self, account: BaseModel, request: SecretRequest) -> IssuedSecret:
        settings = _gcp(account)
        try:
            if isinstance(request, CloudSqlToken):
                return _token(_credentials(settings, SQL_LOGIN))
            if isinstance(request, AlloyDbToken):
                return _token(_credentials(settings, ALLOYDB_LOGIN))
            if isinstance(request, GoogleAccessToken):
                issued = _token(_credentials(settings, CLOUD_PLATFORM))
                return replace(issued, project=_own_project(settings))
            if isinstance(request, StoredSecret):
                return _stored(settings, request)
            if isinstance(request, GoogleSignerIdentity):
                return IssuedSecret(value=_signer(settings).signer_email, expires_at=None)
            if isinstance(request, GoogleSignature):
                signature = _signer(settings).sign_bytes(request.payload)
                # Spent at once: an expiry of now keeps it out of the cache.
                return IssuedSecret(value=signature.hex(), expires_at=time.time())
        except (RefreshError, DefaultCredentialsError, TransportError, requests.RequestException) as failure:
            raise _reduced(failure) from None
        raise AdapterError("config", say("An account of Google Cloud cannot be asked for this"))

    def clusters(self, account: BaseModel) -> list[ManagedCluster]:
        """The GKE clusters of the account's project, every location (D477)."""
        settings = _gcp(account)
        try:
            credentials = _credentials(settings, CLOUD_PLATFORM)
            project = _project(settings)
            session = AuthorizedSession(credentials)
            answer = session.get(f"{CONTAINER}/projects/{project}/locations/-/clusters", timeout=TIMEOUT_SECONDS)
        except (RefreshError, DefaultCredentialsError, TransportError, requests.RequestException) as failure:
            raise _reduced(failure) from None
        if answer.status_code in (401, 403):
            raise AdapterError(
                "auth", say("Google denied listing clusters; the account needs a Kubernetes Engine role")
            )
        if answer.status_code != 200:
            raise AdapterError("unknown", say("Google refused the request; test the account in Preferences"))
        found: list[ManagedCluster] = []
        for cluster in answer.json().get("clusters") or []:
            name, location = str(cluster.get("name") or ""), str(cluster.get("location") or "")
            if name and location:
                found.append(
                    ManagedCluster(
                        name=f"projects/{project}/locations/{location}/clusters/{name}",
                        title=f"{name} · {location} · {project}",
                    )
                )
        return sorted(found, key=lambda one: one.title)

    def vertex_locations(self, account: BaseModel, project: str | None) -> list[Region]:
        """Where Vertex AI answers for the project (D502). Google names no
        location in words, so a location's title is empty."""
        settings = _gcp(account)
        try:
            session = AuthorizedSession(_credentials(settings, CLOUD_PLATFORM))
            url = f"{VERTEX}/projects/{project or _project(settings)}/locations"
            found: list[str] = []
            token = ""
            while True:
                params = {"pageSize": "500"} | ({"pageToken": token} if token else {})
                answer = session.get(url, params=params, timeout=TIMEOUT_SECONDS)
                if answer.status_code in (401, 403):
                    raise AdapterError(
                        "auth",
                        say("Google denied listing Vertex AI locations; the account needs the Vertex AI User role, and the project the Vertex AI API"),
                    )
                if answer.status_code != 200:
                    raise AdapterError("unknown", say("Google refused the request; test the account in Preferences"))
                body = answer.json()
                found.extend(str(one.get("locationId") or "") for one in body.get("locations") or [])
                token = str(body.get("nextPageToken") or "")
                if not token:
                    break
        except (RefreshError, DefaultCredentialsError, TransportError, requests.RequestException) as failure:
            raise _reduced(failure) from None
        names = {name for name in found if name} | {"global"}
        # `global` answers every model; a multi-region (`us`, `eu`) has no dash.
        ordered = sorted(names, key=lambda name: (name != "global", "-" in name, name))
        return [Region(name=name, title="") for name in ordered]

    def test(self, account: BaseModel) -> str:
        settings = _gcp(account)
        try:
            credentials = _credentials(settings, CLOUD_PLATFORM)
            credentials.refresh(Request())
        except (RefreshError, DefaultCredentialsError, TransportError, requests.RequestException) as failure:
            raise _reduced(failure) from None
        identity = settings.impersonate or getattr(credentials, "service_account_email", "")
        if isinstance(identity, str) and identity and identity != "default":
            return say("Signed in as {identity}", identity=identity)
        return say("Google issued a token for this account")


def _gcp(account: BaseModel) -> GcpSettings:
    if not isinstance(account, GcpServiceAccount | GcpDefault):
        raise AdapterError("config", say("An account of Google Cloud cannot be asked for this"))
    return account


def _credentials(settings: GcpSettings, scope: str) -> Credentials:
    """The account's credentials for one scope, acting as another service
    account when one is named."""
    scopes = [CLOUD_PLATFORM] if settings.impersonate else [scope]
    if isinstance(settings, GcpServiceAccount):
        try:
            info = json.loads(settings.key_json.get_secret_value())
            source: Credentials = service_account.Credentials.from_service_account_info(info, scopes=scopes)
        except (ValueError, KeyError):
            raise AdapterError("config", say("The key file could not be read; paste it again")) from None
    else:
        source, _ = google.auth.default(scopes=scopes)
    if not settings.impersonate:
        return source
    return impersonated_credentials.Credentials(
        source_credentials=source,
        target_principal=settings.impersonate,
        target_scopes=[scope],
        lifetime=IMPERSONATED_SECONDS,
    )


def _signer(settings: GcpSettings) -> Signing:
    """The account's credentials as a signer: a key file's own key, or IAM
    `signBlob` as the account it acts as; this server's own credentials only
    where they can sign."""
    credentials = _credentials(settings, CLOUD_PLATFORM)
    if not isinstance(credentials, Signing):
        raise AdapterError(
            "config",
            say("This account cannot sign links; use a key file or act as a service account"),
        )
    return credentials


def _project(settings: GcpSettings) -> str:
    """The project an account lists in: its key file's, or the server's own."""
    if isinstance(settings, GcpServiceAccount):
        info: dict[str, Any] = json.loads(settings.key_json.get_secret_value())
        project = str(info.get("project_id") or "")
    else:
        _, found = google.auth.default(scopes=[CLOUD_PLATFORM])
        project = str(found or "")
    if not project:
        raise AdapterError("config", say("This account names no project to look in"))
    return project


def _own_project(settings: GcpSettings) -> str | None:
    try:
        return _project(settings)
    except AdapterError:
        return None


def _token(credentials: Credentials) -> IssuedSecret:
    credentials.refresh(Request())
    token = credentials.token
    if not isinstance(token, str):
        raise AdapterError("auth", say("Google issued no token for this account"))
    # google-auth keeps the expiry naive, in UTC.
    expiry = credentials.expiry
    expires_at = expiry.replace(tzinfo=UTC).timestamp() if isinstance(expiry, datetime) else None
    return IssuedSecret(value=token, expires_at=expires_at)


def _secret_name(settings: GcpSettings, name: str) -> str:
    """`projects/p/secrets/s/versions/v`, completed from what was typed: the
    latest version when none is named, the key file's project when no project is."""
    if name.startswith("projects/"):
        return name if "/versions/" in name else f"{name}/versions/latest"
    project = ""
    if isinstance(settings, GcpServiceAccount):
        info: dict[str, Any] = json.loads(settings.key_json.get_secret_value())
        project = str(info.get("project_id", ""))
    if not project:
        raise AdapterError(
            "config", say("Name the secret as projects/PROJECT/secrets/NAME")
        )
    return f"projects/{project}/secrets/{name}/versions/latest"


def _stored(settings: GcpSettings, request: StoredSecret) -> IssuedSecret:
    session = AuthorizedSession(_credentials(settings, CLOUD_PLATFORM))
    answer = session.get(f"{SECRET_MANAGER}/{_secret_name(settings, request.name)}:access", timeout=TIMEOUT_SECONDS)
    if answer.status_code in (401, 403):
        raise AdapterError("auth", say("Google denied this; the account needs the Secret Accessor role"))
    if answer.status_code == 404:
        raise AdapterError("config", say("Google has no such secret or version"))
    if answer.status_code != 200:
        raise AdapterError("unknown", say("Google refused the request; test the account in Preferences"))
    data = answer.json().get("payload", {}).get("data", "")
    try:
        text = base64.b64decode(data).decode("utf-8")
    except (ValueError, UnicodeDecodeError):
        raise AdapterError("config", say("The secret holds no text; a password is kept as text")) from None
    return read_secret(text, request)


def _reduced(failure: Exception) -> AdapterError:
    if isinstance(failure, DefaultCredentialsError):
        return AdapterError("auth", say("This server has no Google credentials of its own to sign in with"))
    if isinstance(failure, RefreshError):
        return AdapterError(
            "auth",
            say("Google refused these credentials; check the key and, to act as another service account, its Token Creator role"),
        )
    return AdapterError("network", say("Google could not be reached; check the network"))
