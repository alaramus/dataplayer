"""Making, changing and deleting a database's backup schedules (D542).

Spanner answers each at once, so none is a job. Its own refusals were read on
a paid instance and are said before anything is sent where they can be: a
schedule more often than every twelve hours, a retention past 366 days,
incremental backups below the Enterprise edition, a name already taken
(*checked*). The crontab is Spanner's to judge beyond having five fields.
"""

from collections.abc import Mapping, Sequence
from typing import Any, ClassVar, Protocol

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from pydantic.config import JsonDict

from app.adapters.actions import (
    ActionPreview,
    ActionRefused,
    ActionResult,
    ActsOn,
    FieldChoice,
    FieldHints,
    JsonAction,
)
from app.adapters.catalog import NodeKind
from app.adapters.layout import layout
from app.adapters.protocol import AdapterError
from app.adapters.spanner.backup_actions import BACKUP, database_of, instance_body, sent
from app.adapters.spanner.backups import short
from app.adapters.spanner.cadence import (
    CLOCK,
    LAST_DAY,
    REPEATS,
    WEEKDAYS,
    Cadence,
    Repeat,
    Weekday,
    cadence_of,
    crontab_of,
    described,
)
from app.adapters.spanner.ids import in_schedules, schedules_id
from app.adapters.spanner.schedules import cron_of, seconds
from app.adapters.spanner.session import Gone, SpannerSession, database_path
from app.core.access import Access
from app.core.translation import N_, say

# Spanner keeps a scheduled backup at most 8784 hours (checked).
MOST_DAYS = 366
# The editions that offer incremental backups; STANDARD refuses them (checked).
INCREMENTAL_EDITIONS = frozenset({"ENTERPRISE", "ENTERPRISE_PLUS"})
UPDATE_MASK = "spec.cron_spec.text,retention_duration"


def _schedule_name(value: str) -> str:
    if BACKUP.fullmatch(value) is None:
        raise ValueError(say('"{name}" is not a Spanner backup schedule id', name=value))
    return value


def _crontab(value: str) -> str:
    cron = " ".join(value.split())
    if len(cron.split(" ")) != 5:
        raise ValueError(say("A crontab has five fields: minute, hour, day of month, month and day of week"))
    return cron


def _retention(days: int) -> str:
    return f"{days * 86400}s"


async def _schedule_body(session: SpannerSession, node_id: str | None) -> tuple[str, str, str, dict[str, Any]]:
    kept = in_schedules(node_id)
    if kept is None or kept.database is None or kept.schedule is None:
        raise ActionRefused("not_applicable", say("Choose a backup schedule"))
    await instance_body(session, kept.instance)
    body = await session.schedule(kept.instance, kept.database, kept.schedule)
    if body is None:
        raise ActionRefused("not_applicable", say("Spanner no longer has it"))
    return kept.instance, kept.database, kept.schedule, body


# --- when it runs -----------------------------------------------------------------
#
# Asked as "every day at 03:00" rather than as a crontab, which few people read;
# a crontab stays one of the choices for what the words do not cover (D542).
# The fields that do not apply to the choice are out of sight and ignored.

_REPEAT_EXTRA: JsonDict = {**layout(), "x-ui-choices": [{"value": value, "label": label} for value, label in REPEATS.items()]}
_AT_EXTRA: JsonDict = {**layout(shown_when=("repeat", ["daily", "twice_daily", "weekly", "monthly"])), "format": "time"}
_WEEKDAY_EXTRA: JsonDict = {
    **layout(shown_when=("repeat", ["weekly"])),
    "x-ui-choices": [{"value": value, "label": label} for value, label in WEEKDAYS.items()],
}
_DAY_TEXT = N_("1 to 28, so that every month has it")
_DAY_EXTRA = layout(shown_when=("repeat", ["monthly"]))
_CRON_TEXT = N_("Minute, hour, day of month, month, day of week; at least twelve hours apart")
_CRON_EXTRA = layout(shown_when=("repeat", ["crontab"]))


class _Cadenced(Protocol):
    cron: str

    @property
    def repeat(self) -> Repeat: ...
    @property
    def at(self) -> str: ...
    @property
    def weekday(self) -> Weekday | None: ...
    @property
    def day(self) -> int | None: ...


def _written[T: _Cadenced](params: T) -> T:
    if params.repeat == "crontab":
        params.cron = _crontab(params.cron)
    elif CLOCK.fullmatch(params.at) is None:
        raise ValueError(say("A time is written as hours and minutes, 03:00"))
    return params


def _crontab_of(params: _Cadenced) -> str:
    cadence = Cadence(params.repeat, at=params.at, weekday=params.weekday or "sun", day=params.day or 1, cron=params.cron)
    return crontab_of(cadence)


def _cadence_values(cron: str) -> dict[str, str]:
    """What the form shows for a crontab: its words, or the crontab itself."""
    cadence = cadence_of(cron)
    return {
        "repeat": cadence.repeat,
        "at": cadence.at,
        "weekday": cadence.weekday,
        "day": str(cadence.day),
        "cron": cadence.cron,
    }


# --- making one -------------------------------------------------------------------


class CreateScheduleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    database: str | None = Field(
        default=None,
        title=N_("Database"),
        description=N_("The database it backs up; on a database, that one"),
        json_schema_extra=layout(),
    )
    name: str = Field(
        title=N_("Schedule name"),
        description=N_("2 to 60 lowercase letters, digits, underscores and hyphens, starting with a letter"),
        json_schema_extra=layout(),
    )
    repeat: Repeat = Field(default="daily", title=N_("Repeat"), json_schema_extra=_REPEAT_EXTRA)
    at: str = Field(
        default="03:00",
        title=N_("Time (UTC)"),
        description=N_("Spanner reads the time in UTC only"),
        json_schema_extra=_AT_EXTRA,
    )
    weekday: Weekday = Field(default="sun", title=N_("Day of the week"), json_schema_extra=_WEEKDAY_EXTRA)
    day: int = Field(
        default=1, ge=1, le=LAST_DAY, title=N_("Day of the month"), description=_DAY_TEXT, json_schema_extra=_DAY_EXTRA
    )
    cron: str = Field(default="", title=N_("Crontab (UTC)"), description=_CRON_TEXT, json_schema_extra=_CRON_EXTRA)
    keep_days: int = Field(
        default=7,
        ge=1,
        le=MOST_DAYS,
        title=N_("Keep each backup (days)"),
        json_schema_extra=layout(),
    )
    incremental: bool = Field(
        default=False,
        title=N_("Incremental backups"),
        description=N_("Only the Enterprise editions make them; otherwise every backup is full"),
        json_schema_extra=layout(),
    )

    _name = field_validator("name")(_schedule_name)
    _when = model_validator(mode="after")(_written)

    def crontab(self) -> str:
        return _crontab_of(self)


class CreateBackupSchedule(JsonAction[CreateScheduleParams]):
    """A schedule by which Spanner backs a database up by itself (D542)."""

    name: ClassVar[str] = "create_backup_schedule"
    title: ClassVar[str] = N_("New backup schedule")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"directory"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    params_model = CreateScheduleParams

    def __init__(self, session: SpannerSession, catalog: object, relation: object) -> None:
        self._session = session

    def _where(self, node_id: str | None, params: CreateScheduleParams) -> tuple[str, str]:
        """The instance and database, from the database it is asked on or from the form on the folder."""
        kept = in_schedules(node_id)
        if kept is not None and kept.database is None:
            if not params.database:
                raise ActionRefused("not_applicable", say("Choose a database"))
            return kept.instance, params.database
        instance, database = database_of(node_id)
        if params.database and params.database != database:
            raise ActionRefused("not_applicable", say("Choose a database"))
        return instance, database

    async def field_hints(self, node_id: str | None) -> FieldHints:
        try:
            kept = in_schedules(node_id)
            if kept is not None and kept.database is None:
                names = sorted(short(item.get("name")) for item in await self._session.databases(kept.instance))
                return FieldHints(choices={"database": [FieldChoice(value=name, label=name) for name in names]})
            _, database = database_of(node_id)
            return FieldHints(choices={"database": [FieldChoice(value=database, label=database)]}, values={"database": database})
        except (ActionRefused, AdapterError, Gone):
            return FieldHints()

    async def _checked(self, node_id: str | None, params: CreateScheduleParams) -> tuple[str, str]:
        instance, database = self._where(node_id, params)
        body = await instance_body(self._session, instance)
        if await self._session.database(instance, database) is None:
            raise ActionRefused("not_applicable", say("Spanner no longer has it"))
        if await self._session.schedule(instance, database, params.name) is not None:
            raise ActionRefused("conflict", say('Something called "{name}" is already there', name=params.name))
        edition = str(body.get("edition") or "STANDARD")
        if params.incremental and edition not in INCREMENTAL_EDITIONS:
            raise ActionRefused(
                "not_applicable",
                say("Incremental backups need the Enterprise edition; {instance} is {edition}", instance=instance, edition=edition),
            )
        return instance, database

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        params = self._validated(raw)
        _, database = await self._checked(node_id, params)
        return ActionPreview(
            summary=say("Spanner will back up {database} by the schedule {name}", database=database, name=params.name),
            items=[
                described(params.crontab()),
                say("Each backup kept for {count} days", count=params.keep_days),
                say("Incremental backups") if params.incremental else say("Full backups"),
            ],
        )

    async def run(self, node_id: str | None, params: CreateScheduleParams) -> ActionResult:
        instance, database = await self._checked(node_id, params)
        project = await self._session.project()
        kind = "incrementalBackupSpec" if params.incremental else "fullBackupSpec"
        await sent(
            self._session,
            "POST",
            f"/{database_path(project, instance, database)}/backupSchedules",
            params={"backupScheduleId": params.name},
            body={"spec": {"cronSpec": {"text": params.crontab()}}, "retentionDuration": _retention(params.keep_days), kind: {}},
        )
        return ActionResult(
            message=say("Schedule {name} made for {database}", name=params.name, database=database),
            reload_node_ids=[schedules_id(instance)],
        )


# --- changing one -----------------------------------------------------------------


class ChangeScheduleParams(BaseModel):
    """No defaults: the form opens on what the schedule holds, and fills only empty fields (D300)."""

    model_config = ConfigDict(extra="forbid")

    repeat: Repeat = Field(title=N_("Repeat"), json_schema_extra=_REPEAT_EXTRA)
    at: str = Field(title=N_("Time (UTC)"), description=N_("Spanner reads the time in UTC only"), json_schema_extra=_AT_EXTRA)
    weekday: Weekday | None = Field(default=None, title=N_("Day of the week"), json_schema_extra=_WEEKDAY_EXTRA)
    day: int | None = Field(
        default=None, ge=1, le=LAST_DAY, title=N_("Day of the month"), description=_DAY_TEXT, json_schema_extra=_DAY_EXTRA
    )
    cron: str = Field(default="", title=N_("Crontab (UTC)"), description=_CRON_TEXT, json_schema_extra=_CRON_EXTRA)
    keep_days: int = Field(
        ge=1,
        le=MOST_DAYS,
        title=N_("Keep each backup (days)"),
        json_schema_extra=layout(),
    )

    _when = model_validator(mode="after")(_written)

    def crontab(self) -> str:
        return _crontab_of(self)


class ChangeBackupSchedule(JsonAction[ChangeScheduleParams]):
    """When a schedule runs and how long it keeps what it makes (D542)."""

    name: ClassVar[str] = "change_backup_schedule"
    title: ClassVar[str] = N_("Change schedule")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"backup_schedule"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    icon: ClassVar[str | None] = "edit_calendar"
    in_view: ClassVar[bool] = True
    params_model = ChangeScheduleParams

    def __init__(self, session: SpannerSession, catalog: object, relation: object) -> None:
        self._session = session

    async def field_hints(self, node_id: str | None) -> FieldHints:
        try:
            _, _, _, body = await _schedule_body(self._session, node_id)
        except (ActionRefused, AdapterError, Gone):
            return FieldHints()
        values = _cadence_values(cron_of(body) or "")
        kept = seconds(body.get("retentionDuration"))
        if kept is not None:
            values["keep_days"] = str(max(1, kept // 86400))
        return FieldHints(values=values)

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        params = self._validated(raw)
        _, database, schedule, body = await _schedule_body(self._session, node_id)
        return ActionPreview(
            summary=say("Schedule {name} of {database} will change", name=schedule, database=database),
            items=[
                say("From: {old}", old=described(cron_of(body) or "")),
                say("To: {new}", new=described(params.crontab())),
                say("Each backup kept for {count} days", count=params.keep_days),
                say("Backups already made keep their own expiry"),
            ],
        )

    async def run(self, node_id: str | None, params: ChangeScheduleParams) -> ActionResult:
        instance, _, schedule, body = await _schedule_body(self._session, node_id)
        await sent(
            self._session,
            "PATCH",
            f"/{body['name']}",
            params={"updateMask": UPDATE_MASK},
            body={"spec": {"cronSpec": {"text": params.crontab()}}, "retentionDuration": _retention(params.keep_days)},
        )
        return ActionResult(message=say("Schedule {name} changed", name=schedule), reload_node_ids=[schedules_id(instance)])


# --- deleting ---------------------------------------------------------------------


class DeleteScheduleParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeleteBackupSchedule(JsonAction[DeleteScheduleParams]):
    """Stop a schedule for good; the backups it made stay until they expire (D542)."""

    name: ClassVar[str] = "delete_backup_schedule"
    title: ClassVar[str] = N_("Delete schedule")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"backup_schedule"})
    acts_on: ClassVar[ActsOn] = "node"
    destructive: ClassVar[bool] = True
    requires: ClassVar[Access] = "structure"
    bulk: ClassVar[bool] = True
    params_model = DeleteScheduleParams

    def __init__(self, session: SpannerSession, catalog: object, relation: object) -> None:
        self._session = session

    async def _planned(self, node_ids: Sequence[str | None]) -> tuple[ActionPreview, list[tuple[str, dict[str, Any]]]]:
        if len(set(node_ids)) != len(node_ids):
            raise ActionRefused("not_applicable", say("A schedule may be deleted only once"))
        chosen = [await _schedule_body(self._session, node_id) for node_id in node_ids]
        items = [
            say("Delete {name}, which backs up {database}: {when}", name=schedule, database=database, when=described(cron_of(body) or ""))
            for _, database, schedule, body in chosen
        ]
        preview = ActionPreview(
            summary=say("Spanner stops making these backups; those already made stay until they expire:"), items=items
        )
        return preview, [(instance, body) for instance, _, _, body in chosen]

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        self._validated(raw)
        return (await self._planned([node_id]))[0]

    async def preview_on_set(self, node_ids: Sequence[str], raw: Mapping[str, Any]) -> ActionPreview:
        self._validated(raw)
        return (await self._planned(list(node_ids)))[0]

    async def run(self, node_id: str | None, params: DeleteScheduleParams) -> ActionResult:
        return await self._delete([node_id])

    async def perform_on_set(self, node_ids: Sequence[str], raw: Mapping[str, Any]) -> ActionResult:
        self._validated(raw)
        return await self._delete(list(node_ids))

    async def _delete(self, node_ids: Sequence[str | None]) -> ActionResult:
        _, chosen = await self._planned(node_ids)
        for _, body in chosen:
            await sent(self._session, "DELETE", f"/{body['name']}")
        names = [short(body.get("name")) for _, body in chosen]
        return ActionResult(
            message=say("{name} deleted", name=names[0]) if len(names) == 1 else say("{count} schedules deleted", count=len(names)),
            reload_node_ids=[*sorted({schedules_id(instance) for instance, _ in chosen})],
        )


SCHEDULE_ACTION_TYPES = (CreateBackupSchedule, ChangeBackupSchedule, DeleteBackupSchedule)
ON_SCHEDULE = frozenset({ChangeBackupSchedule.name, DeleteBackupSchedule.name})
