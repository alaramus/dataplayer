"""What Google Cloud Storage adds to the explorer's actions (D494–D496).

Each works on one file through the storage, from a worker thread (D151):
another storage class, an old version put back, a link that reads it.
"""

from typing import Any, ClassVar, Literal

from anyio import to_thread
from pydantic import BaseModel, ConfigDict, Field

from app.adapters.actions import ActionResult, ActsOn, JsonAction
from app.adapters.catalog import NodeKind
from app.adapters.explorer.storage import ROOT, node_id_of
from app.adapters.gcs.storage import STORAGE_CLASSES, GcsStorage
from app.core.access import Access
from app.core.translation import N_, say

StorageClass = Literal["STANDARD", "NEARLINE", "COLDLINE", "ARCHIVE"]

CLASS_TITLES = {
    "STANDARD": N_("Standard"),
    "NEARLINE": N_("Nearline, read about once a month"),
    "COLDLINE": N_("Coldline, read about once a quarter"),
    "ARCHIVE": N_("Archive, read less than once a year"),
}

# How long a signed link may be used, in seconds; Google's ceiling is a week.
Lifetime = Literal["900", "3600", "86400", "604800"]
LIFETIME_TITLES = {
    "900": N_("15 minutes"),
    "3600": N_("1 hour"),
    "86400": N_("1 day"),
    "604800": N_("7 days"),
}


class ChangeClassParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    storage_class: StorageClass = Field(
        default="NEARLINE",
        title=N_("Storage class"),
        description=N_(
            "A colder class costs less to keep and more to read, and is billed "
            "for a least time: 30, 90 or 365 days"
        ),
        json_schema_extra={
            "x-ui-choices": [{"value": one, "label": CLASS_TITLES[one]} for one in STORAGE_CLASSES]
        },
    )


class RestoreParams(BaseModel):
    """Restore has no form: the version chosen is the whole request."""

    model_config = ConfigDict(extra="forbid")


class SignedLinkParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    lifetime: Lifetime = Field(
        default="3600",
        title=N_("Valid for"),
        description=N_("Anyone holding the link reads the file until then, without signing in"),
        json_schema_extra={
            "x-ui-choices": [{"value": one, "label": title} for one, title in LIFETIME_TITLES.items()]
        },
    )


class _OnAFile:
    acts_on: ClassVar[ActsOn] = "node"
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"file"})
    # Said by the adapter, which knows an old version from the live file.
    on_versions: ClassVar[bool] = False
    on_live: ClassVar[bool] = True

    def __init__(self, storage: GcsStorage) -> None:
        self._storage = storage


class ChangeStorageClass(_OnAFile, JsonAction[ChangeClassParams]):
    name: ClassVar[str] = "change_storage_class"
    title: ClassVar[str] = N_("Change storage class")
    bulk: ClassVar[bool] = True
    params_model = ChangeClassParams

    async def run(self, node_id: str | None, params: ChangeClassParams) -> ActionResult:
        place = self._storage.place(node_id)
        await to_thread.run_sync(self._storage.change_class, place, params.storage_class)
        return ActionResult(
            message=say("{name} is now {kind}", name=place.name, kind=say(CLASS_TITLES[params.storage_class])),
            reload_node_ids=[node_id_of(self._storage.parent(place))],
        )


class RestoreVersion(_OnAFile, JsonAction[RestoreParams]):
    name: ClassVar[str] = "restore_version"
    title: ClassVar[str] = N_("Restore this version")
    on_versions: ClassVar[bool] = True
    on_live: ClassVar[bool] = False
    params_model = RestoreParams

    async def run(self, node_id: str | None, params: RestoreParams) -> ActionResult:
        place = self._storage.place(node_id)
        restored = await to_thread.run_sync(self._storage.restore, place)
        parent = self._storage.parent(restored)
        return ActionResult(
            message=say("{name} restored", name=restored.name),
            reload_node_ids=[node_id_of(parent) if parent != ROOT else None],
            made_node_ids=[made] if (made := node_id_of(restored)) is not None else [],
        )


class CopySignedLink(_OnAFile, JsonAction[SignedLinkParams]):
    name: ClassVar[str] = "copy_signed_link"
    title: ClassVar[str] = N_("Copy signed link")
    on_versions: ClassVar[bool] = True
    # A link reads the file without signing in: only its owner may hand one out.
    requires: ClassVar[Access] = "own"
    params_model = SignedLinkParams

    async def run(self, node_id: str | None, params: SignedLinkParams) -> ActionResult:
        place = self._storage.place(node_id)
        link = await to_thread.run_sync(self._storage.signed_link, place, int(params.lifetime))
        return ActionResult(
            message=say(
                "A link to {name}, valid for {lifetime}",
                name=place.name,
                lifetime=say(LIFETIME_TITLES[params.lifetime]),
            ),
            reload_node_ids=[],
            copy_text=link,
        )


GCS_ACTION_TYPES: tuple[Any, ...] = (ChangeStorageClass, RestoreVersion, CopySignedLink)
