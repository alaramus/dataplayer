"""Google Cloud Storage as a source: the file explorer over its objects (D493).

Everything the file source does is the explorer's and comes with it; what is
here is the store: how its token is asked for, which actions it offers and
its address.
"""

import asyncio
import hashlib
from collections.abc import Mapping
from typing import Any, ClassVar

import httpx

from app.adapters.actions import Action, ActionOffers
from app.adapters.catalog import CatalogNode, FileNode
from app.adapters.cloud import CloudAccess, IssuedSecret, issue
from app.adapters.cloud.requests import (
    GoogleAccessToken,
    GoogleSignature,
    GoogleSignerIdentity,
)
from app.adapters.explorer.actions import (
    EXPLORER_ACTION_TYPES,
    ConnectFolder,
    CreateBucket,
    CreateFolder,
    ExplorerActionType,
)
from app.adapters.explorer.explorer import Explorer
from app.adapters.gcs.actions import GCS_ACTION_TYPES
from app.adapters.gcs.client import GcsClient, Token
from app.adapters.gcs.options import GcsOptions
from app.adapters.gcs.storage import GcsStorage
from app.adapters.protocol import AdapterError
from app.adapters.registry import AdapterContext, register
from app.core.translation import N_, say

# How long a worker thread waits for the account's token.
ASK_SECONDS = 30.0
ADDRESS = "https://storage.googleapis.com"


class GcsAdapter(Explorer):
    """The explorer over one bucket, or over every bucket of a project."""

    # As S3's (D381): no folder becomes a connection of its own, and where the
    # root lists buckets New bucket stands in for New folder.
    explorer_action_types: ClassVar[tuple[ExplorerActionType, ...]] = tuple(
        made
        for action_type in EXPLORER_ACTION_TYPES
        if action_type is not ConnectFolder
        for made in ((CreateFolder, CreateBucket) if action_type is CreateFolder else (action_type,))
    ) + GCS_ACTION_TYPES

    def __init__(
        self,
        options: GcsOptions,
        context: AdapterContext,
        transport: httpx.BaseTransport | None = None,
    ) -> None:
        self._options = options
        client = GcsClient(_token(options, context.cloud), transport)
        self._gcs = GcsStorage(options, client, _owner(options), _Signer(options, context.cloud))
        super().__init__(self._gcs)

    async def list_children(self, node_id: str | None) -> list[CatalogNode]:
        """Each file names what it admits, so the menu does not offer Rename on
        an old version or Restore on the live file (D495)."""
        children = await super().list_children(node_id)
        every = [action.name for action in await self.all_actions() if "file" in action.applies_to]
        return [self._admitting(child, every) for child in children]

    def _admitting(self, node: CatalogNode, every: list[str]) -> CatalogNode:
        if not isinstance(node, FileNode):
            return node
        try:
            old = self._gcs.generation_of(self._gcs.place(node.id)) is not None
        except ValueError:
            return node
        if old:
            admitted = [name for name in every if name in _ON_OLD_VERSIONS | _VERSION_ACTIONS]
        else:
            admitted = [name for name in every if name != "restore_version"]
        return node.model_copy(update={"actions": admitted})

    async def available(self, node_id: str | None) -> list[Action[Any]]:
        return self._for_this_file(node_id, await super().available(node_id))

    async def action_offers(self, node_id: str | None) -> ActionOffers:
        offers = await super().action_offers(node_id)
        return ActionOffers(
            actions=self._for_this_file(node_id, list(offers.actions)), refusals=offers.refusals
        )

    def _for_this_file(self, node_id: str | None, offered: list[Action[Any]]) -> list[Action[Any]]:
        """An old version keeps what reads it, removes it or puts it back; a
        live file is not offered Restore (D495)."""
        if node_id is None or node_id == "":
            return offered
        try:
            old = self._gcs.generation_of(self._gcs.place(node_id)) is not None
        except ValueError:
            return offered
        kept: list[Action[Any]] = []
        for action in offered:
            on_versions = getattr(action, "on_versions", None)
            if on_versions is None:
                # One of the explorer's: on an old version only what reads or
                # removes it.
                if not old or action.name in _ON_OLD_VERSIONS:
                    kept.append(action)
            elif (on_versions if old else getattr(action, "on_live", True)):
                kept.append(action)
        return kept

    def connection_string(self) -> str:
        return self.draft_connection_string(self._options.model_dump(mode="python")) or ADDRESS

    @classmethod
    def draft_connection_string(cls, options: Mapping[str, Any]) -> str | None:
        """`gs://bucket/folder`, or Google's address when no bucket is named;
        never the account."""
        bucket = _text(options.get("bucket"))
        if bucket == "":
            return ADDRESS
        prefix = _text(options.get("prefix")).strip("/")
        return f"gs://{bucket}/{prefix}" if prefix else f"gs://{bucket}"

    @classmethod
    def options_from_url(cls, url: str) -> dict[str, Any]:
        """`gs://bucket/folder` names a bucket and a folder, and nothing else."""
        text = url.strip()
        if not text.startswith("gs://"):
            raise ValueError(say("That is not a gs:// address"))
        parts = [part for part in text[len("gs://") :].split("/") if part]
        if not parts:
            raise ValueError(say("That is not a gs:// address"))
        return {"bucket": parts[0], "prefix": "/".join(parts[1:])}


def _owner(options: GcsOptions) -> str:
    """Whose copies these are: the account and where it stands (D152). Named
    by the account's id, never by a token, which changes every hour."""
    named = f"{options.account}|{options.project}|{options.bucket}|{options.prefix}|{options.show_versions}"
    return hashlib.sha256(named.encode()).hexdigest()


def _token(options: GcsOptions, cloud: CloudAccess | None) -> Token:
    """How the client asks for the account's token, from the worker thread a
    request runs in, of the event loop the source was made on (D453)."""
    try:
        loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
    except RuntimeError:
        loop = None
    account = options.account

    def asked() -> IssuedSecret:
        if loop is None or _runs(loop):
            # A request is never made on the loop's own thread; one that were
            # would wait for itself.
            raise AdapterError("unknown", say("The store could not do that"))
        return asyncio.run_coroutine_threadsafe(
            issue(cloud, account, ("gcp",), GoogleAccessToken()), loop
        ).result(ASK_SECONDS)

    return asked


class _Signer:
    """The account's key as a link needs it, asked of the Google provider
    from a worker thread; the key itself never comes here (D496)."""

    def __init__(self, options: GcsOptions, cloud: CloudAccess | None) -> None:
        try:
            self._loop: asyncio.AbstractEventLoop | None = asyncio.get_running_loop()
        except RuntimeError:
            self._loop = None
        self._cloud = cloud
        self._account = options.account

    def identity(self) -> str:
        return self._asked(GoogleSignerIdentity()).value

    def sign(self, payload: bytes) -> bytes:
        return bytes.fromhex(self._asked(GoogleSignature(payload)).value)

    def _asked(self, request: GoogleSignerIdentity | GoogleSignature) -> IssuedSecret:
        loop = self._loop
        if loop is None or _runs(loop):
            raise AdapterError("unknown", say("The store could not do that"))
        return asyncio.run_coroutine_threadsafe(
            issue(self._cloud, self._account, ("gcp",), request), loop
        ).result(ASK_SECONDS)


# The explorer's actions an old version keeps: it is read, downloaded and
# removed; everything else would write it.
_ON_OLD_VERSIONS = frozenset({"download", "delete"})
# What GCS itself offers an old version.
_VERSION_ACTIONS = frozenset({"restore_version", "copy_signed_link"})


def _runs(loop: asyncio.AbstractEventLoop) -> bool:
    try:
        return asyncio.get_running_loop() is loop
    except RuntimeError:
        return False


def _text(value: object) -> str:
    return value.strip() if isinstance(value, str) else ""


@register(
    name="gcs",
    title=N_("Google Cloud Storage"),
    category="files",
    description=N_(
        "Buckets and objects of Google Cloud Storage, signed in with a Google "
        "Cloud account. Browse and work with objects as with your own files: "
        "tables, SQL over files, the editor, archives, search and copying "
        "between connections; storage classes, old versions and signed links. "
        "Leave the bucket empty to see every bucket of the project."
    ),
    options_schema=GcsOptions,
    adapter_class=GcsAdapter,
)
def _build(options: GcsOptions, context: AdapterContext) -> GcsAdapter:
    return GcsAdapter(options, context)
