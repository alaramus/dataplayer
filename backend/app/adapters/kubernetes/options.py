"""How a cluster is reached and signed in to (D464).

The form chooses the way in first; the rest of the type knows only the
endpoint it resolves to (`endpoint.py`). A kubeconfig is parsed on the server
and only its data is read: nothing in it is run and no file it names is
opened.
"""

import json
import re
from typing import Annotated, Any, Literal
from urllib.parse import urlsplit

from pydantic import BaseModel, ConfigDict, Field, SecretStr, field_validator

from app.adapters.cloud import account_field
from app.adapters.layout import PEM_FILE, layout
from app.adapters.tls import CERTIFICATE, pem
from app.adapters.tunnels import ssh_tunnel_field
from app.core.translation import N_, say

# kubectl reads a kubeconfig written as JSON too, so the picker offers it.
KUBECONFIG_FILE = ".yaml,.yml,.json,.conf,.config,.kubeconfig"
# A namespace is a DNS label (RFC 1123).
NAMESPACE = r"^[a-z0-9]([-a-z0-9]{0,61}[a-z0-9])?$"
_NAMESPACE = re.compile(NAMESPACE)
# A cluster's key is pasted without a passphrase, as kubectl takes it.
_KEYS = ("PRIVATE KEY", "RSA PRIVATE KEY", "EC PRIVATE KEY")
_MAX_KUBECONFIG = 256 * 1024
_MAX_TOKEN = 16 * 1024


def _auth_field(auth: str) -> Any:
    return Field(default=auth, title=N_("Sign in with"), json_schema_extra=layout())


def _namespace_field() -> Any:
    return Field(
        default="",
        title=N_("Namespace"),
        max_length=63,
        description=N_(
            "Empty to see every namespace you may list; one name when you may work only in it"
        ),
        json_schema_extra=layout(),
    )


def _server_field() -> Any:
    return Field(
        title=N_("API server"),
        min_length=1,
        max_length=2048,
        description=N_("Its HTTPS address, as a kubeconfig names it: https://host:6443"),
        json_schema_extra=layout(),
    )


def _ca_field() -> Any:
    # Not secret: a CA certificate is what everybody is meant to have.
    return Field(
        default="",
        title=N_("CA certificate"),
        description=N_(
            "PEM: the authority that signed the API server's certificate; empty for a public one"
        ),
        json_schema_extra=layout(multiline=True, file=PEM_FILE),
    )


def is_google_key(text: str) -> bool:
    """Whether pasted text is a Google Cloud service account's JSON key, the
    file people reach for when a cluster is GKE (D477)."""
    try:
        found = json.loads(text)
    except ValueError:
        return False
    return isinstance(found, dict) and found.get("type") == "service_account" and "private_key" in found


def checked_namespace(text: str) -> str:
    name = text.strip()
    if name and not _NAMESPACE.match(name):
        raise ValueError(say("A namespace is lowercase letters, digits and hyphens"))
    return name


def checked_server(text: str) -> str:
    """An https origin and nothing after it but an optional path prefix."""
    address = text.strip().rstrip("/")
    parts = urlsplit(address)
    if parts.scheme != "https" or not parts.hostname:
        raise ValueError(say("The API server is an https:// address"))
    if parts.username or parts.password or parts.query or parts.fragment:
        raise ValueError(say("The API server is an https:// address"))
    try:
        parts.port  # noqa: B018 - raises on a port that is not a number
    except ValueError:
        raise ValueError(say("The API server is an https:// address")) from None
    return address


def checked_ca(text: str) -> str:
    if not text.strip():
        return ""
    return pem(text, CERTIFICATE, say("Paste a certificate in PEM, BEGIN CERTIFICATE and all"))


class _Common(BaseModel):
    """What every way in checks. The fields themselves are declared last in
    each variant: a base class's fields would come first in the form, before
    the choice of how to sign in."""

    model_config = ConfigDict(extra="forbid")

    @field_validator("namespace", check_fields=False)
    @classmethod
    def _namespace(cls, text: str) -> str:
        return checked_namespace(text)


class KubeconfigOptions(_Common):
    model_config = ConfigDict(extra="forbid", title=N_("A kubeconfig"))

    auth: Literal["kubeconfig"] = _auth_field("kubeconfig")
    kubeconfig: SecretStr = Field(
        title=N_("Kubeconfig"),
        description=N_(
            "The file's text, with its certificates and keys in it: "
            "kubectl config view --minify --flatten writes one"
        ),
        json_schema_extra=layout(multiline=True, file=KUBECONFIG_FILE),
    )
    context: str = Field(
        default="",
        title=N_("Context"),
        max_length=253,
        description=N_("Empty for the file's current context"),
        json_schema_extra=layout(),
    )
    namespace: str = _namespace_field()
    ssh_tunnel: str = ssh_tunnel_field()

    @field_validator("kubeconfig")
    @classmethod
    def _bounded(cls, value: SecretStr) -> SecretStr:
        text = value.get_secret_value()
        if not text.strip() or len(text) > _MAX_KUBECONFIG:
            raise ValueError(say("Paste a kubeconfig of at most 256 KB"))
        if is_google_key(text):
            raise ValueError(
                say(
                    "This is a Google Cloud service account's key, not a kubeconfig: sign in with "
                    "a Google Cloud account (GKE) and add the key there as a new account"
                )
            )
        return value


class TokenOptions(_Common):
    model_config = ConfigDict(extra="forbid", title=N_("A token"))

    auth: Literal["token"] = _auth_field("token")
    server: str = _server_field()
    ca_certificate: str = _ca_field()
    token: SecretStr = Field(
        title=N_("Token"),
        description=N_("A bearer token the cluster accepts, a service account's for instance"),
        json_schema_extra=layout(),
    )
    namespace: str = _namespace_field()
    ssh_tunnel: str = ssh_tunnel_field()

    @field_validator("server")
    @classmethod
    def _server(cls, text: str) -> str:
        return checked_server(text)

    @field_validator("ca_certificate")
    @classmethod
    def _ca(cls, text: str) -> str:
        return checked_ca(text)

    @field_validator("token")
    @classmethod
    def _token(cls, value: SecretStr) -> SecretStr:
        token = value.get_secret_value().strip()
        if not token or len(token) > _MAX_TOKEN or any(c.isspace() for c in token):
            raise ValueError(say("A token is one word of at most 16 KB"))
        return SecretStr(token)


class CertificateOptions(_Common):
    model_config = ConfigDict(extra="forbid", title=N_("A client certificate"))

    auth: Literal["certificate"] = _auth_field("certificate")
    server: str = _server_field()
    ca_certificate: str = _ca_field()
    client_certificate: str = Field(
        title=N_("Client certificate"),
        description=N_("PEM: a certificate the cluster accepts"),
        json_schema_extra=layout(multiline=True, file=PEM_FILE),
    )
    client_key: SecretStr = Field(
        title=N_("Client key"),
        description=N_("PEM: its key, not encrypted"),
        json_schema_extra=layout(multiline=True, file=PEM_FILE),
    )
    namespace: str = _namespace_field()
    ssh_tunnel: str = ssh_tunnel_field()

    @field_validator("server")
    @classmethod
    def _server(cls, text: str) -> str:
        return checked_server(text)

    @field_validator("ca_certificate")
    @classmethod
    def _ca(cls, text: str) -> str:
        return checked_ca(text)

    @field_validator("client_certificate")
    @classmethod
    def _certificate(cls, text: str) -> str:
        return pem(text, CERTIFICATE, say("Paste a certificate in PEM, BEGIN CERTIFICATE and all"))

    @field_validator("client_key")
    @classmethod
    def _key(cls, key: SecretStr) -> SecretStr:
        text = key.get_secret_value()
        if "ENCRYPTED" in text:
            raise ValueError(say("The key is encrypted; paste one without a passphrase"))
        return SecretStr(pem(text, _KEYS, say("Paste a private key in PEM, BEGIN PRIVATE KEY and all")))


# `projects/P/locations/L/clusters/N`, as the Container API names a cluster.
GKE_CLUSTER = r"^projects/[a-z][-a-z0-9]{4,28}[a-z0-9]/locations/[a-z0-9-]{1,63}/clusters/[a-z]([-a-z0-9]{0,38}[a-z0-9])?$"
# `arn:PARTITION:eks:REGION:ACCOUNT:cluster/NAME`, as EKS names a cluster.
EKS_CLUSTER = r"^arn:aws(-cn|-us-gov)?:eks:[a-z]{2}(-[a-z]+)+-\d:\d{12}:cluster/[0-9A-Za-z][A-Za-z0-9_-]{0,99}$"
# A field naming a cluster the form's account may see, of either cloud.
MANAGED_CLUSTER_PURPOSE = "managed-cluster"

GkeEndpoint = Literal["public", "private", "dns"]


class GkeOptions(_Common):
    """A GKE cluster read again at every session through the Container API,
    signed in to with an access token its Google Cloud account issues (D477)."""

    model_config = ConfigDict(extra="forbid", title=N_("A Google Cloud account (GKE)"))

    auth: Literal["gke"] = _auth_field("gke")
    account: str = account_field(
        "gcp",
        title=N_("Google Cloud account"),
        description=N_("Its IAM role decides what the cluster lets it do: Kubernetes Engine Developer, for one"),
    )
    cluster: str = Field(
        pattern=GKE_CLUSTER,
        max_length=300,
        title=N_("Cluster"),
        description=N_("One the account may see; projects/PROJECT/locations/LOCATION/clusters/NAME"),
        json_schema_extra=layout(purpose=MANAGED_CLUSTER_PURPOSE),
    )
    endpoint: GkeEndpoint = Field(
        default="public",
        title=N_("Control plane address"),
        description=N_(
            "Public; private, through an SSH tunnel into its network; or its DNS name, "
            "when the cluster lets traffic from outside Google Cloud reach it"
        ),
        json_schema_extra={
            **layout(),
            "x-ui-choices": [
                {"value": "public", "label": N_("Public")},
                {"value": "private", "label": N_("Private")},
                {"value": "dns", "label": N_("DNS name")},
            ],
        },
    )
    namespace: str = _namespace_field()
    ssh_tunnel: str = ssh_tunnel_field()


class EksOptions(_Common):
    """An EKS cluster read again at every session through DescribeCluster,
    signed in to with the token its AWS account signs (D503)."""

    model_config = ConfigDict(extra="forbid", title=N_("An AWS account (EKS)"))

    auth: Literal["eks"] = _auth_field("eks")
    account: str = account_field(
        "aws",
        title=N_("AWS account"),
        description=N_("Its IAM identity needs an access entry on the cluster: that is who RBAC sees"),
    )
    cluster: str = Field(
        pattern=EKS_CLUSTER,
        max_length=300,
        title=N_("Cluster"),
        description=N_("One the account may see, by its ARN: arn:aws:eks:REGION:ACCOUNT:cluster/NAME"),
        json_schema_extra=layout(purpose=MANAGED_CLUSTER_PURPOSE),
    )
    namespace: str = _namespace_field()
    ssh_tunnel: str = ssh_tunnel_field()


# A way in whose cluster is read from its cloud at every session.
type ManagedOptions = GkeOptions | EksOptions
MANAGED = (GkeOptions, EksOptions)

type KubernetesConnection = KubeconfigOptions | TokenOptions | CertificateOptions | GkeOptions | EksOptions

KubernetesOptions = Annotated[
    KubeconfigOptions | TokenOptions | CertificateOptions | GkeOptions | EksOptions,
    Field(discriminator="auth"),
]
