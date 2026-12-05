"""A database's backup schedules, shown together in the instance's Backups folder (D542).

Spanner makes the backups itself, on a crontab read in UTC; a time zone sent
with it is dropped without a word (*checked*). A paid instance gives every new
database a daily full backup of its own (`default_daily_full_backup_schedule`).
"""

from typing import Any

from app.adapters.catalog import BackupScheduleNode, DirectoryNode
from app.adapters.content import ContentRequest, ContentResult, JsonContent, json_tree
from app.adapters.protocol import NodeNotFound
from app.adapters.spanner.backups import (
    AS_JSON,
    OVERVIEW,
    instant,
    refusal_here,
    short,
    whole,
)
from app.adapters.spanner.cadence import described
from app.adapters.spanner.ids import database_id, schedule_id, schedules_id
from app.adapters.spanner.session import Gone, SpannerSession
from app.adapters.views import (
    DocumentView,
    EmptyValue,
    FieldsBlock,
    LinkValue,
    SectionBlock,
    ViewField,
    ViewHeader,
    moment,
    text,
)
from app.adapters.words import worded_titles
from app.core.translation import N_, say

SCHEDULES_TITLE = N_("Schedules")


def schedules_node(instance: str) -> DirectoryNode:
    return DirectoryNode(
        id=schedules_id(instance),
        name=say(SCHEDULES_TITLE),
        has_children=True,
        representations=[],
        actions=["create_backup_schedule"],
    )


def _cron_spec(body: dict[str, Any]) -> dict[str, Any]:
    spec = body.get("spec")
    found = spec.get("cronSpec") if isinstance(spec, dict) else None
    return found if isinstance(found, dict) else {}


def cron_of(body: dict[str, Any]) -> str | None:
    return str(_cron_spec(body).get("text") or "") or None


def schedule_node(instance: str, database: str, body: dict[str, Any]) -> BackupScheduleNode:
    cron = cron_of(body)
    return BackupScheduleNode(
        id=schedule_id(instance, database, short(body.get("name"))),
        name=short(body.get("name")),
        representations=worded_titles([OVERVIEW, AS_JSON]),
        database=database,
        cron=cron,
        retention_seconds=seconds(body.get("retentionDuration")),
        incremental="incrementalBackupSpec" in body,
        updated_at=instant(body.get("updateTime")),
        summary=" · ".join(part for part in (database, described(cron) if cron else None) if part) or None,
    )


def seconds(value: Any) -> int | None:
    """Protobuf's duration, `"604800s"`, as whole seconds."""
    text_value = str(value or "")
    return whole(text_value.removesuffix("s").split(".")[0]) if text_value.endswith("s") else None


def _days(value: Any) -> str:
    total = seconds(value)
    if total is None:
        return ""
    days, rest = divmod(total, 86400)
    return say("{count} days", count=days) if rest == 0 else say("{count} hours", count=total // 3600)


def schedule_view(instance: str, database: str, body: dict[str, Any], database_here: bool) -> DocumentView:
    cron = cron_of(body)
    window = _days(_cron_spec(body).get("creationWindow"))
    kept = _days(body.get("retentionDuration"))
    encryption = str((body.get("encryptionConfig") or {}).get("encryptionType") or "")
    fields = [
        ViewField(
            label=say("Database"),
            value=LinkValue(text=database, node_id=database_id(instance, database)) if database_here else text(database),
        ),
        ViewField(label=say("Runs"), value=text(described(cron)) if cron else EmptyValue()),
        ViewField(label=say("Crontab"), value=text(cron) if cron else EmptyValue()),
        ViewField(label=say("Starts within"), value=text(window) if window else EmptyValue()),
        ViewField(label=say("Keeps each backup"), value=text(kept) if kept else EmptyValue()),
        ViewField(
            label=say("Backups"), value=text(say("Incremental") if "incrementalBackupSpec" in body else say("Full"))
        ),
        ViewField(label=say("Encryption"), value=text(encryption) if encryption else EmptyValue()),
        ViewField(label=say("Changed"), value=moment(instant(body.get("updateTime")))),
    ]
    return DocumentView(
        header=ViewHeader(title=short(body.get("name")), subtitle=text(f"{instance} · {database}")),
        blocks=[SectionBlock(title=say("Overview"), blocks=[FieldsBlock(fields=fields)])],
    )


class SpannerSchedules:
    def __init__(self, session: SpannerSession) -> None:
        self._session = session

    async def offered(self, instance: str) -> bool:
        return refusal_here(self._session, await self._session.instance(instance)) is None

    async def list_children(self, instance: str) -> list[BackupScheduleNode]:
        """Every database's schedules, one request a database."""
        if not await self.offered(instance):
            raise NodeNotFound(schedules_id(instance))
        found: list[BackupScheduleNode] = []
        for item in await self._session.databases(instance):
            database = short(item.get("name"))
            try:
                bodies = await self._session.schedules(instance, database)
            except Gone:
                continue  # dropped between the two requests
            found.extend(schedule_node(instance, database, body) for body in bodies)
        return sorted(found, key=lambda node: (node.database or "", node.name))

    async def body(self, instance: str, database: str, schedule: str) -> dict[str, Any]:
        found = None if self._session.emulated else await self._session.schedule(instance, database, schedule)
        if found is None:
            raise NodeNotFound(schedule_id(instance, database, schedule))
        return found

    async def node(self, instance: str, database: str, schedule: str) -> BackupScheduleNode:
        return schedule_node(instance, database, await self.body(instance, database, schedule))

    async def read_content(self, instance: str, database: str, schedule: str, request: ContentRequest) -> ContentResult:
        if request.representation not in ("view", "tree"):
            raise ValueError(say("This node does not offer that representation"))
        body = await self.body(instance, database, schedule)
        if request.representation == "tree":
            return JsonContent(value=json_tree(body))
        here = await self._session.database(instance, database) is not None
        return schedule_view(instance, database, body, here)
