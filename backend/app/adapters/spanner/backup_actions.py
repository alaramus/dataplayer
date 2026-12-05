"""Making, restoring, copying, keeping and deleting an instance's backups (D541).

Spanner does the work itself and says it through a long-running operation:
minutes for the smallest database (*checked*). Making, restoring and copying
are therefore owned jobs of one target (D123), waited for and cancelled with
Spanner's operation; a new expiry and a deletion answer at once.
"""

import asyncio
import hashlib
import re
from collections.abc import Mapping, Sequence
from datetime import UTC, datetime, timedelta
from typing import Any, ClassVar

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.actions import (
    Action,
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
from app.adapters.operations import (
    ObservedState,
    OperationPlan,
    OperationTarget,
    UnitOutcome,
)
from app.adapters.protocol import AdapterError
from app.adapters.spanner.backups import (
    instant,
    refusal_here,
    short,
)
from app.adapters.spanner.ids import backups_id, in_backups, named
from app.adapters.spanner.reports import in_section
from app.adapters.spanner.session import Gone, SpannerSession, database_path
from app.core.access import Access
from app.core.translation import N_, say

# Spanner's backup id: 2 to 60 characters, a letter first, a letter or digit last.
BACKUP = re.compile(r"[a-z][a-z0-9_\-]{0,58}[a-z0-9]")
DATABASE = re.compile(r"[a-z][a-z0-9_\-]{0,28}[a-z0-9]")
# Spanner keeps a backup from six hours to a year after it is made.
MOST_DAYS = 365
# A backup of the smallest database took more than twenty minutes (checked).
WAIT_SECONDS = 24 * 3600.0
# How long a cancelled operation is waited for, so that reading back finds it settled.
SETTLE_SECONDS = 60.0


def _fingerprint(*parts: str) -> str:
    return hashlib.sha256("\x00".join(parts).encode()).hexdigest()


def _stamp(moment: datetime) -> str:
    return moment.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _aware(moment: datetime) -> datetime:
    return moment if moment.tzinfo else moment.replace(tzinfo=UTC)


def _backup_name(value: str) -> str:
    if BACKUP.fullmatch(value) is None:
        raise ValueError(say('"{name}" is not a Spanner backup id', name=value))
    return value


def _database_name(value: str) -> str:
    if DATABASE.fullmatch(value) is None:
        raise ValueError(say('"{name}" is not a Spanner database id', name=value))
    return value


def _refused(failure: AdapterError | Gone) -> ActionRefused:
    if isinstance(failure, Gone):
        return ActionRefused("not_applicable", say("Spanner no longer has it"))
    return ActionRefused("not_applicable", failure.message)


async def _sent(session: SpannerSession, method: str, path: str, **asked: Any) -> dict[str, Any]:
    """A request Spanner refuses as a whole; its refusal is the action's."""
    try:
        return await session.call(method, path, **asked)
    except Gone as gone:
        raise _refused(gone) from None
    except AdapterError as failure:
        if failure.error_kind not in ("config", "auth"):
            raise
        raise _refused(failure) from None


async def _finished(session: SpannerSession, operation: dict[str, Any]) -> dict[str, Any]:
    """Spanner's operation waited for; Stop cancels it on Spanner too.

    An operation that ends in an error made nothing: Spanner removes a backup
    or a database it could not finish.
    """
    name = str(operation.get("name") or "")
    loop = asyncio.get_running_loop()
    deadline = loop.time() + WAIT_SECONDS
    pause = 2.0
    try:
        while not operation.get("done"):
            if loop.time() > deadline:
                raise AdapterError("timeout", say("Spanner did not finish in time; it may still finish"))
            await asyncio.sleep(pause)
            pause = min(pause * 1.5, 15.0)
            operation = await session.call("GET", f"/{name}")
    except asyncio.CancelledError:
        await asyncio.shield(_cancel(session, name))
        raise
    error = operation.get("error")
    if isinstance(error, Mapping):
        raise ActionRefused("not_applicable", str(error.get("message") or say("Spanner refused it")))
    return operation


async def _cancel(session: SpannerSession, name: str) -> None:
    try:
        await session.call("POST", f"/{name}:cancel", body={})
        loop = asyncio.get_running_loop()
        deadline = loop.time() + SETTLE_SECONDS
        while loop.time() < deadline:
            if (await session.call("GET", f"/{name}")).get("done"):
                return
            await asyncio.sleep(3.0)
    except (AdapterError, Gone):
        return


async def _lacking(session: SpannerSession, resource: str, permissions: Sequence[str]) -> None:
    """Refuse before a job what Google would refuse after many minutes (checked)."""
    try:
        granted = await session.call("POST", f"/{resource}:testIamPermissions", body={"permissions": list(permissions)})
    except (AdapterError, Gone):
        return  # the request itself then says what is wrong
    have = granted.get("permissions") or []
    for permission in permissions:
        if permission not in have:
            raise ActionRefused(
                "not_applicable", say("Spanner denied this; the account lacks the permission {permission}", permission=permission)
            )


class Settling(Exception):
    """Read back while Spanner is still making it: neither done nor undone."""


async def _instance_body(session: SpannerSession, instance: str) -> dict[str, Any]:
    body = await session.instance(instance)
    reason = refusal_here(session, body)
    if reason is not None or body is None:
        raise ActionRefused("not_applicable", reason or say("Spanner no longer has it"))
    return body


def _database_of(node_id: str | None) -> tuple[str, str]:
    if node_id is None or in_section(node_id) or in_backups(node_id) is not None:
        raise ActionRefused("not_applicable", say("Choose a database"))
    try:
        where = named(node_id)
    except ValueError:
        raise ActionRefused("not_applicable", say("Choose a database")) from None
    if where.database is None or where.schema is not None:
        raise ActionRefused("not_applicable", say("Choose a database"))
    return where.instance, where.database


def _backup_of(node_id: str | None) -> tuple[str, str]:
    kept = in_backups(node_id)
    if kept is None or kept.backup is None:
        raise ActionRefused("not_applicable", say("Choose a backup"))
    return kept.instance, kept.backup


async def _backup_body(session: SpannerSession, node_id: str | None) -> tuple[str, str, dict[str, Any]]:
    instance, backup = _backup_of(node_id)
    await _instance_body(session, instance)
    body = await session.backup(instance, backup)
    if body is None:
        raise ActionRefused("not_applicable", say("Spanner no longer has it"))
    return instance, backup, body


def _target(instance: str, name: str) -> OperationTarget:
    return OperationTarget(schema_name=instance, name=name)


async def _backup_state(session: SpannerSession, instance: str, backup: str) -> ObservedState:
    body = await session.backup(instance, backup)
    if body is None:
        return "unchanged"
    if body.get("state") == "READY":
        return "as_requested"
    raise Settling(backup)


async def _instance_choices(session: SpannerSession, config: str | None = None) -> list[FieldChoice]:
    """Instances that keep backups, narrowed to one configuration when a restore needs it."""
    choices = []
    for item in await session.instances():
        if refusal_here(session, item) is not None:
            continue
        if config is not None and short(item.get("config")) != config:
            continue
        name = short(item.get("name"))
        choices.append(FieldChoice(value=name, label=name))
    return choices


# --- making one -------------------------------------------------------------------


class CreateBackupParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(
        title=N_("Backup name"),
        description=N_("2 to 60 lowercase letters, digits, underscores and hyphens, starting with a letter"),
        json_schema_extra=layout(),
    )
    keep_days: int = Field(
        default=7,
        ge=1,
        le=MOST_DAYS,
        title=N_("Keep for (days)"),
        description=N_("Spanner deletes the backup when this time is up"),
        json_schema_extra=layout(),
    )
    version_time: datetime | None = Field(
        default=None,
        title=N_("Data as of"),
        description=N_("Empty: as it is when the backup starts; otherwise a moment inside the database's version retention"),
        json_schema_extra=layout(),
    )

    _check = field_validator("name")(_backup_name)


class CreateBackup(Action[CreateBackupParams]):
    """A backup of a database, kept in its instance, made as a job (D541)."""

    name: ClassVar[str] = "create_backup"
    title: ClassVar[str] = N_("Back up")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"directory"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    params_model = CreateBackupParams

    def __init__(self, session: SpannerSession, catalog: object, relation: object) -> None:
        self._session = session

    async def _checked(self, node_id: str | None, params: CreateBackupParams) -> tuple[str, str, str]:
        """The instance, the database and the request's fingerprint, every refusal said first."""
        instance, database = _database_of(node_id)
        await _instance_body(self._session, instance)
        body = await self._session.database(instance, database)
        if body is None:
            raise ActionRefused("not_applicable", say("Spanner no longer has it"))
        if await self._session.backup(instance, params.name) is not None:
            raise ActionRefused("conflict", say('Something called "{name}" is already there', name=params.name))
        # Spanner keeps one pending backup per database and refuses a second (checked).
        pending = next(
            (
                short(item.get("name"))
                for item in await self._session.backups(instance)
                if short(item.get("database")) == database and item.get("state") == "CREATING"
            ),
            None,
        )
        if pending is not None:
            raise ActionRefused(
                "conflict",
                say("{database} is already being backed up as {name}; Spanner makes one at a time", database=database, name=pending),
            )
        if params.version_time is not None:
            asked = _aware(params.version_time)
            earliest = instant(body.get("earliestVersionTime"))
            if asked > datetime.now(UTC):
                raise ActionRefused("not_applicable", say("The data cannot be taken as of a moment still to come"))
            if earliest is not None and asked < earliest:
                raise ActionRefused(
                    "not_applicable",
                    say("{name} keeps versions only from {moment} on", name=database, moment=_stamp(earliest)),
                )
        moment = _stamp(_aware(params.version_time)) if params.version_time else ""
        return instance, database, _fingerprint("backup", instance, database, params.name, str(params.keep_days), moment)

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        params = self._validated(raw)
        _, database, fingerprint = await self._checked(node_id, params)
        return ActionPreview(
            summary=say("Backup {name} of {database} will be made as a job", name=params.name, database=database),
            items=[
                say("Its data as of {moment}", moment=_stamp(_aware(params.version_time)))
                if params.version_time
                else say("Its data as it is when the backup starts"),
                say("Kept for {count} days, then deleted by Spanner", count=params.keep_days),
                say("Spanner may take many minutes even for a small database"),
            ],
            fingerprint=fingerprint,
        )

    async def plan_job(self, node_id: str | None, raw: Mapping[str, Any], reviewed_fingerprint: str) -> OperationPlan:
        params = self._validated(raw)
        instance, database, fingerprint = await self._checked(node_id, params)
        if fingerprint != reviewed_fingerprint:
            raise ActionRefused("conflict", say("The form changed after it was reviewed"))
        return OperationPlan(
            summary=say("Back up {database} as {name}", database=database, name=params.name),
            unit_fingerprint=fingerprint,
            targets=(_target(instance, params.name),),
        )

    async def run_unit(
        self, node_id: str | None, raw: Mapping[str, Any], unit_fingerprint: str, target: OperationTarget
    ) -> UnitOutcome:
        params = self._validated(raw)
        instance, database, fingerprint = await self._checked(node_id, params)
        if fingerprint != unit_fingerprint:
            raise ActionRefused("conflict", say("The form changed after it was reviewed"))
        project = await self._session.project()
        body: dict[str, Any] = {
            "database": database_path(project, instance, database),
            "expireTime": _stamp(datetime.now(UTC) + timedelta(days=params.keep_days)),
        }
        if params.version_time is not None:
            body["versionTime"] = _stamp(_aware(params.version_time))
        operation = await _sent(
            self._session,
            "POST",
            f"/projects/{project}/instances/{instance}/backups",
            params={"backupId": params.name},
            body=body,
        )
        await _finished(self._session, operation)
        return "completed"

    async def observe(
        self, node_id: str | None, raw: Mapping[str, Any], targets: Sequence[OperationTarget]
    ) -> list[ObservedState]:
        return [await _backup_state(self._session, target.schema_name, target.name) for target in targets]


# --- restoring one ---------------------------------------------------------------


class RestoreBackupParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    database: str = Field(
        title=N_("New database"),
        description=N_("Spanner restores into a database that does not exist yet"),
        json_schema_extra=layout(),
    )
    instance: str = Field(
        default="",
        title=N_("Instance"),
        description=N_("Empty: the backup's own; another must have the same configuration"),
        json_schema_extra=layout(),
    )

    _check = field_validator("database")(_database_name)


class RestoreBackup(Action[RestoreBackupParams]):
    """A backup restored into a new database, as a job (D541).

    Spanner restores into no database that exists, so there is nothing to
    overwrite and nothing to confirm beyond the name.
    """

    name: ClassVar[str] = "restore_backup"
    title: ClassVar[str] = N_("Restore to a new database")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"backup"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    icon: ClassVar[str | None] = "settings_backup_restore"
    in_view: ClassVar[bool] = True
    params_model = RestoreBackupParams

    def __init__(self, session: SpannerSession, catalog: object, relation: object) -> None:
        self._session = session

    async def field_hints(self, node_id: str | None) -> FieldHints:
        try:
            instance, _ = _backup_of(node_id)
            config = short((await _instance_body(self._session, instance)).get("config"))
            return FieldHints(choices={"instance": await _instance_choices(self._session, config)}, values={"instance": instance})
        except (ActionRefused, AdapterError, Gone):
            return FieldHints()

    async def _checked(self, node_id: str | None, params: RestoreBackupParams) -> tuple[str, str, str]:
        instance, backup, body = await _backup_body(self._session, node_id)
        if body.get("state") != "READY":
            raise ActionRefused("not_applicable", say("Spanner restores a backup once it is ready"))
        into = params.instance or instance
        target = await _instance_body(self._session, into)
        own = await self._session.instance(instance)
        if short(target.get("config")) != short((own or {}).get("config")):
            raise ActionRefused(
                "not_applicable",
                say("{into} has another configuration; Spanner restores into one like {instance}", into=into, instance=instance),
            )
        if await self._session.database(into, params.database) is not None:
            raise ActionRefused(
                "conflict", say('{instance} already has a database "{name}"', instance=into, name=params.database)
            )
        project = await self._session.project()
        await _lacking(self._session, f"projects/{project}/instances/{instance}/backups/{backup}", ["spanner.backups.restoreDatabase"])
        await _lacking(self._session, f"projects/{project}/instances/{into}", ["spanner.databases.create"])
        return into, backup, _fingerprint("restore", instance, backup, into, params.database)

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        params = self._validated(raw)
        into, backup, fingerprint = await self._checked(node_id, params)
        return ActionPreview(
            summary=say("{backup} will be restored into a new database {name} as a job", backup=backup, name=params.database),
            items=[
                say("In instance {instance}", instance=into),
                say("Spanner then optimizes the new database for a while; it can be used meanwhile"),
            ],
            fingerprint=fingerprint,
        )

    async def plan_job(self, node_id: str | None, raw: Mapping[str, Any], reviewed_fingerprint: str) -> OperationPlan:
        params = self._validated(raw)
        into, backup, fingerprint = await self._checked(node_id, params)
        if fingerprint != reviewed_fingerprint:
            raise ActionRefused("conflict", say("The form changed after it was reviewed"))
        return OperationPlan(
            summary=say("Restore {backup} into {name}", backup=backup, name=params.database),
            unit_fingerprint=fingerprint,
            targets=(_target(into, params.database),),
        )

    async def run_unit(
        self, node_id: str | None, raw: Mapping[str, Any], unit_fingerprint: str, target: OperationTarget
    ) -> UnitOutcome:
        params = self._validated(raw)
        into, backup, fingerprint = await self._checked(node_id, params)
        if fingerprint != unit_fingerprint:
            raise ActionRefused("conflict", say("The form changed after it was reviewed"))
        instance, _ = _backup_of(node_id)
        project = await self._session.project()
        operation = await _sent(
            self._session,
            "POST",
            f"/projects/{project}/instances/{into}/databases:restore",
            body={"databaseId": params.database, "backup": f"projects/{project}/instances/{instance}/backups/{backup}"},
        )
        await _finished(self._session, operation)
        return "completed"

    async def observe(
        self, node_id: str | None, raw: Mapping[str, Any], targets: Sequence[OperationTarget]
    ) -> list[ObservedState]:
        found: list[ObservedState] = []
        for target in targets:
            body = await self._session.database(target.schema_name, target.name)
            if body is None:
                found.append("unchanged")
            elif body.get("state") in ("READY", "READY_OPTIMIZING"):
                found.append("as_requested")
            else:
                raise Settling(target.name)
        return found


# --- copying one -------------------------------------------------------------------


class CopyBackupParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instance: str = Field(title=N_("Instance"), description=N_("Where the copy is kept"), json_schema_extra=layout())
    name: str = Field(
        title=N_("Backup name"),
        description=N_("2 to 60 lowercase letters, digits, underscores and hyphens, starting with a letter"),
        json_schema_extra=layout(),
    )
    keep_days: int = Field(
        default=7,
        ge=1,
        le=MOST_DAYS,
        title=N_("Keep for (days)"),
        description=N_("Spanner deletes the copy when this time is up"),
        json_schema_extra=layout(),
    )

    _check = field_validator("name")(_backup_name)


class CopyBackup(Action[CopyBackupParams]):
    """A backup copied into an instance, this one or another (`backups:copy`), as a job (D541)."""

    name: ClassVar[str] = "copy_backup"
    title: ClassVar[str] = N_("Copy to an instance")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"backup"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    icon: ClassVar[str | None] = "content_copy"
    in_view: ClassVar[bool] = True
    params_model = CopyBackupParams

    def __init__(self, session: SpannerSession, catalog: object, relation: object) -> None:
        self._session = session

    async def field_hints(self, node_id: str | None) -> FieldHints:
        try:
            _backup_of(node_id)
            return FieldHints(choices={"instance": await _instance_choices(self._session)})
        except (ActionRefused, AdapterError, Gone):
            return FieldHints()

    async def _checked(self, node_id: str | None, params: CopyBackupParams) -> tuple[str, str, str]:
        instance, backup, body = await _backup_body(self._session, node_id)
        if body.get("state") != "READY":
            raise ActionRefused("not_applicable", say("Spanner copies a backup once it is ready"))
        await _instance_body(self._session, params.instance)
        if await self._session.backup(params.instance, params.name) is not None:
            raise ActionRefused(
                "conflict", say('{instance} already has a backup "{name}"', instance=params.instance, name=params.name)
            )
        return instance, backup, _fingerprint("copy", instance, backup, params.instance, params.name, str(params.keep_days))

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        params = self._validated(raw)
        _, backup, fingerprint = await self._checked(node_id, params)
        return ActionPreview(
            summary=say(
                "{backup} will be copied to {instance} as {name}, as a job",
                backup=backup,
                instance=params.instance,
                name=params.name,
            ),
            items=[
                say("Kept for {count} days, then deleted by Spanner", count=params.keep_days),
                say("Spanner may take many minutes even for a small database"),
            ],
            fingerprint=fingerprint,
        )

    async def plan_job(self, node_id: str | None, raw: Mapping[str, Any], reviewed_fingerprint: str) -> OperationPlan:
        params = self._validated(raw)
        _, backup, fingerprint = await self._checked(node_id, params)
        if fingerprint != reviewed_fingerprint:
            raise ActionRefused("conflict", say("The form changed after it was reviewed"))
        return OperationPlan(
            summary=say("Copy {backup} to {instance}", backup=backup, instance=params.instance),
            unit_fingerprint=fingerprint,
            targets=(_target(params.instance, params.name),),
        )

    async def run_unit(
        self, node_id: str | None, raw: Mapping[str, Any], unit_fingerprint: str, target: OperationTarget
    ) -> UnitOutcome:
        params = self._validated(raw)
        instance, backup, fingerprint = await self._checked(node_id, params)
        if fingerprint != unit_fingerprint:
            raise ActionRefused("conflict", say("The form changed after it was reviewed"))
        project = await self._session.project()
        operation = await _sent(
            self._session,
            "POST",
            f"/projects/{project}/instances/{params.instance}/backups:copy",
            body={
                "backupId": params.name,
                "sourceBackup": f"projects/{project}/instances/{instance}/backups/{backup}",
                "expireTime": _stamp(datetime.now(UTC) + timedelta(days=params.keep_days)),
            },
        )
        await _finished(self._session, operation)
        return "completed"

    async def observe(
        self, node_id: str | None, raw: Mapping[str, Any], targets: Sequence[OperationTarget]
    ) -> list[ObservedState]:
        return [await _backup_state(self._session, target.schema_name, target.name) for target in targets]


# --- keeping and deleting ------------------------------------------------------------


class SetExpiryParams(BaseModel):
    model_config = ConfigDict(extra="forbid")

    expires_at: datetime = Field(
        title=N_("Expires at"),
        description=N_("Spanner deletes the backup at this moment; at most a year after it was made"),
    )


class SetBackupExpiry(JsonAction[SetExpiryParams]):
    """When Spanner deletes a backup, moved either way (D541)."""

    name: ClassVar[str] = "set_backup_expiry"
    title: ClassVar[str] = N_("Change expiry")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"backup"})
    acts_on: ClassVar[ActsOn] = "node"
    requires: ClassVar[Access] = "structure"
    icon: ClassVar[str | None] = "event"
    in_view: ClassVar[bool] = True
    params_model = SetExpiryParams

    def __init__(self, session: SpannerSession, catalog: object, relation: object) -> None:
        self._session = session

    async def field_hints(self, node_id: str | None) -> FieldHints:
        try:
            _, _, body = await _backup_body(self._session, node_id)
        except (ActionRefused, AdapterError, Gone):
            return FieldHints()
        moment = instant(body.get("expireTime"))
        return FieldHints(values={"expires_at": moment.isoformat()} if moment else {})

    async def run(self, node_id: str | None, params: SetExpiryParams) -> ActionResult:
        instance, backup, body = await _backup_body(self._session, node_id)
        moment = _aware(params.expires_at)
        if moment <= datetime.now(UTC):
            raise ActionRefused("not_applicable", say("A backup expires at a moment still to come"))
        most = instant(body.get("maxExpireTime"))
        if most is not None and moment > most:
            raise ActionRefused("not_applicable", say("Spanner keeps {name} at most until {moment}", name=backup, moment=_stamp(most)))
        await _sent(
            self._session,
            "PATCH",
            f"/{body['name']}",
            params={"updateMask": "expireTime"},
            body={"expireTime": _stamp(moment)},
        )
        return ActionResult(
            message=say("{name} now expires at {moment}", name=backup, moment=_stamp(moment)),
            reload_node_ids=[backups_id(instance)],
        )


class DeleteBackupParams(BaseModel):
    model_config = ConfigDict(extra="forbid")


class DeleteBackup(JsonAction[DeleteBackupParams]):
    """Delete backups for good, once what still uses each was said (D541).

    Spanner deletes no backup a database is still being restored from or a
    copy is still being made of; the preview says so instead of trying.
    """

    name: ClassVar[str] = "delete_backup"
    title: ClassVar[str] = N_("Delete backup")
    applies_to: ClassVar[frozenset[NodeKind]] = frozenset({"backup"})
    acts_on: ClassVar[ActsOn] = "node"
    destructive: ClassVar[bool] = True
    requires: ClassVar[Access] = "structure"
    bulk: ClassVar[bool] = True
    params_model = DeleteBackupParams

    def __init__(self, session: SpannerSession, catalog: object, relation: object) -> None:
        self._session = session

    async def _planned(self, node_ids: Sequence[str | None]) -> tuple[ActionPreview, list[tuple[str, dict[str, Any]]]]:
        if len(set(node_ids)) != len(node_ids):
            raise ActionRefused("not_applicable", say("A backup may be deleted only once"))
        chosen = [await _backup_body(self._session, node_id) for node_id in node_ids]
        held = [
            say("{name} is still in use: {what}", name=backup, what=", ".join(short(one) for one in users))
            for _, backup, body in chosen
            if (users := [*(body.get("referencingDatabases") or []), *(body.get("referencingBackups") or [])])
        ]
        if held:
            return ActionPreview(
                summary=say("Spanner deletes no backup a restore or a copy still reads; wait for them:"),
                items=held,
                blocked=True,
            ), []
        items = [
            say("Delete {name}, a backup of {database} as of {moment}", name=backup, database=short(body.get("database")), moment=str(body.get("versionTime") or ""))
            for _, backup, body in chosen
        ]
        return ActionPreview(summary=say("Deleted backups cannot be recovered:"), items=items), [
            (instance, body) for instance, _, body in chosen
        ]

    async def preview(self, node_id: str | None, raw: Mapping[str, Any]) -> ActionPreview:
        self._validated(raw)
        return (await self._planned([node_id]))[0]

    async def preview_on_set(self, node_ids: Sequence[str], raw: Mapping[str, Any]) -> ActionPreview:
        self._validated(raw)
        return (await self._planned(list(node_ids)))[0]

    async def run(self, node_id: str | None, params: DeleteBackupParams) -> ActionResult:
        return await self._delete([node_id])

    async def perform_on_set(self, node_ids: Sequence[str], raw: Mapping[str, Any]) -> ActionResult:
        self._validated(raw)
        return await self._delete(list(node_ids))

    async def _delete(self, node_ids: Sequence[str | None]) -> ActionResult:
        preview, chosen = await self._planned(node_ids)
        if preview.blocked:
            raise ActionRefused("not_applicable", preview.summary)
        for _, body in chosen:
            await _sent(self._session, "DELETE", f"/{body['name']}")
        names = [short(body.get("name")) for _, body in chosen]
        return ActionResult(
            message=say("{name} deleted", name=names[0]) if len(names) == 1 else say("{count} backups deleted", count=len(names)),
            reload_node_ids=[*sorted({backups_id(instance) for instance, _ in chosen})],
        )


BACKUP_ACTION_TYPES = (CreateBackup, RestoreBackup, CopyBackup, SetBackupExpiry, DeleteBackup)
ON_BACKUP = frozenset({RestoreBackup.name, CopyBackup.name, SetBackupExpiry.name, DeleteBackup.name})
