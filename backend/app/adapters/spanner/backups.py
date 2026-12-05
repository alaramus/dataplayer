"""An instance's own backups as a folder of nodes, each opened as its view (D540).

A backup is an object inside the instance, made, restored and copied by
Spanner itself; nothing of it passes through here. A free instance keeps none
and the emulator answers 501 to every backup request (*checked*), so neither
shows the folder.
"""

from datetime import datetime
from typing import Any

from app.adapters.catalog import BackupNode, DirectoryNode
from app.adapters.content import (
    ContentRequest,
    ContentResult,
    JsonContent,
    NodeRepresentation,
    json_tree,
)
from app.adapters.protocol import NodeNotFound
from app.adapters.spanner.ids import backup_id, backups_id, database_id
from app.adapters.spanner.session import SpannerSession
from app.adapters.views import (
    BytesValue,
    DocumentView,
    EmptyValue,
    FieldsBlock,
    LinkValue,
    SectionBlock,
    StateValue,
    ViewField,
    ViewHeader,
    ViewValue,
    chips,
    moment,
    text,
)
from app.adapters.words import worded_titles
from app.core.translation import N_, say

BACKUPS_TITLE = N_("Backups")
OVERVIEW = NodeRepresentation(kind="view", title=N_("Overview"))
AS_JSON = NodeRepresentation(kind="tree", title=N_("As JSON"))
FREE_INSTANCE = "FREE_INSTANCE"


def short(path: Any) -> str:
    return str(path or "").rsplit("/", 1)[-1]


def instant(value: Any) -> datetime | None:
    """Spanner's RFC 3339 time, nanoseconds and all; None when absent."""
    if not value:
        return None
    try:
        return datetime.fromisoformat(str(value).replace("Z", "+00:00"))
    except ValueError:
        return None


def whole(value: Any) -> int | None:
    try:
        return int(value) if value not in (None, "") else None
    except (TypeError, ValueError):
        return None


def instance_of(path: Any) -> str:
    """`projects/p/instances/i/backups/b` → `i`."""
    parts = str(path or "").split("/")
    return parts[3] if len(parts) > 3 and parts[2] == "instances" else ""


def refusal_here(session: SpannerSession, instance: dict[str, Any] | None) -> str | None:
    """Why this instance keeps no backups, or None when it does."""
    if session.emulated:
        return say("The Spanner emulator keeps no backups")
    if instance is None:
        return say("Spanner no longer has it")
    if instance.get("instanceType") == FREE_INSTANCE:
        return say("A free Spanner instance keeps no backups; upgrade it in Google Cloud to make them")
    return None


def size_of(body: dict[str, Any]) -> int | None:
    """Bytes; JSON leaves a zero out, so a ready backup without a size has none (checked)."""
    size = whole(body.get("sizeBytes"))
    return 0 if size is None and body.get("state") == "READY" else size


def encryption(body: dict[str, Any]) -> str | None:
    """`GOOGLE_DEFAULT_ENCRYPTION`, or the key's last version name for a customer's key."""
    info = body.get("encryptionInfo") or {}
    if not isinstance(info, dict):
        return None
    kind = str(info.get("encryptionType") or "") or None
    key = short(info.get("kmsKeyVersion")) if info.get("kmsKeyVersion") else ""
    return f"{kind} · {key}" if kind and key else kind


def backups_node(instance: str) -> DirectoryNode:
    return DirectoryNode(
        id=backups_id(instance), name=say(BACKUPS_TITLE), has_children=True, representations=[], actions=[]
    )


def backup_node(instance: str, body: dict[str, Any]) -> BackupNode:
    database = short(body.get("database")) or None
    state = str(body.get("state") or "") or None
    return BackupNode(
        id=backup_id(instance, short(body.get("name"))),
        name=short(body.get("name")),
        representations=worded_titles([OVERVIEW, AS_JSON]),
        database=database,
        state=state,
        size_bytes=size_of(body),
        version_time=instant(body.get("versionTime")),
        expire_time=instant(body.get("expireTime")),
        created_at=instant(body.get("createTime")),
        encryption=encryption(body),
        summary=" · ".join(part for part in (database, state) if part) or None,
    )


def _state(word: str | None) -> StateValue | None:
    if not word:
        return None
    return StateValue(word=word, tone="good" if word == "READY" else "busy" if word == "CREATING" else "neutral")


def _when(value: Any) -> ViewValue:
    return moment(instant(value))


def backup_view(instance: str, body: dict[str, Any], database_here: bool) -> DocumentView:
    """What Spanner says of one backup, its database a link while that database is there."""
    database = short(body.get("database"))
    from_instance = instance_of(body.get("database"))
    origin: ViewValue = (
        LinkValue(text=database, node_id=database_id(from_instance, database))
        if database and database_here
        else text(database) if database else EmptyValue()
    )
    size = size_of(body)
    dialect = "PostgreSQL" if body.get("databaseDialect") == "POSTGRESQL" else "GoogleSQL"
    restored = [short(one) for one in body.get("referencingDatabases") or []]
    copies = [f"{instance_of(one)}/{short(one)}" for one in body.get("referencingBackups") or []]
    fields = [
        ViewField(label=say("Database"), value=origin),
        ViewField(label=say("Dialect"), value=text(dialect)),
        ViewField(label=say("Data as of"), value=_when(body.get("versionTime"))),
        ViewField(label=say("Expires"), value=_when(body.get("expireTime"))),
        ViewField(label=say("May be kept until"), value=_when(body.get("maxExpireTime"))),
        ViewField(label=say("Created"), value=_when(body.get("createTime"))),
        ViewField(label=say("Size"), value=BytesValue(value=size) if size is not None else EmptyValue()),
        ViewField(label=say("Encryption"), value=text(encryption(body) or "") if encryption(body) else EmptyValue()),
    ]
    blocks: list[Any] = [SectionBlock(title=say("Overview"), blocks=[FieldsBlock(fields=fields)])]
    if restored or copies:
        blocks.append(
            SectionBlock(
                title=say("In use"),
                blocks=[
                    FieldsBlock(
                        fields=[
                            ViewField(label=say("Being restored into"), value=chips(restored) if restored else EmptyValue()),
                            ViewField(label=say("Being copied to"), value=chips(copies) if copies else EmptyValue()),
                        ]
                    )
                ],
            )
        )
    return DocumentView(
        header=ViewHeader(title=short(body.get("name")), subtitle=text(instance), state=_state(str(body.get("state") or ""))),
        blocks=blocks,
    )


class SpannerBackups:
    def __init__(self, session: SpannerSession) -> None:
        self._session = session

    async def offered(self, instance: str) -> bool:
        return refusal_here(self._session, await self._session.instance(instance)) is None

    async def list_children(self, instance: str) -> list[BackupNode]:
        if not await self.offered(instance):
            raise NodeNotFound(backups_id(instance))
        found = [backup_node(instance, body) for body in await self._session.backups(instance)]
        return sorted(found, key=lambda node: node.name)

    async def body(self, instance: str, backup: str) -> dict[str, Any]:
        found = None if self._session.emulated else await self._session.backup(instance, backup)
        if found is None:
            raise NodeNotFound(backup_id(instance, backup))
        return found

    async def node(self, instance: str, backup: str) -> BackupNode:
        return backup_node(instance, await self.body(instance, backup))

    async def read_content(self, instance: str, backup: str, request: ContentRequest) -> ContentResult:
        if request.representation not in ("view", "tree"):
            raise ValueError(say("This node does not offer that representation"))
        body = await self.body(instance, backup)
        if request.representation == "tree":
            return JsonContent(value=json_tree(body))
        database = short(body.get("database"))
        from_instance = instance_of(body.get("database"))
        here = bool(database and from_instance) and await self._session.database(from_instance, database) is not None
        return backup_view(instance, body, here)
