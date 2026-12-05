"""A database's backup schedules: the folder, the view, the actions and their refusals (D542).

As with backups, one scenario runs here against a fake of Google's API and, by
hand, against a paid instance; what the emulator answers is tested against it.
"""

from collections.abc import Mapping
from typing import Any

import httpx
import pytest

from app.adapters.actions import ActionRefused
from app.adapters.catalog import BackupScheduleNode, DirectoryNode
from app.adapters.content import ContentRequest, JsonContent
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.spanner.adapter import SpannerAdapter
from app.adapters.spanner.ids import (
    backups_id,
    database_id,
    in_backups,
    in_schedules,
    named,
    schedule_id,
    schedules_id,
)
from app.adapters.spanner.options import SpannerEmulator
from app.adapters.spanner.schedules import schedule_node, schedule_view, seconds
from app.adapters.views import DocumentView, LinkValue
from tests.adapters.spanner_stand import Stand, spanner_stand  # noqa: F401 - the fixture
from tests.adapters.test_spanner_backups import (
    FREE,
    PAID,
    PROJECT,
    FakeGoogle,
    _now,
    _paid_adapter,
)

DEFAULT = "default_daily_full_backup_schedule"


class FakeSchedules(FakeGoogle):
    """The fake of Google, with schedules answered as a paid STANDARD instance answered them (checked)."""

    def __init__(self) -> None:
        super().__init__()
        self.schedules: dict[tuple[str, str, str], dict[str, Any]] = {}
        for database in ("bk_google", "bk_pg"):
            self._keep(PAID, database, DEFAULT, "52 14 * * *", "604800s", "fullBackupSpec")

    def _keep(self, instance: str, database: str, name: str, cron: str, retention: str, kind: str) -> dict[str, Any]:
        body = {
            "name": f"projects/{PROJECT}/instances/{instance}/databases/{database}/backupSchedules/{name}",
            "retentionDuration": retention,
            "encryptionConfig": {"encryptionType": "USE_DATABASE_ENCRYPTION"},
            # A time zone sent is dropped: every schedule answers UTC (checked).
            "spec": {"cronSpec": {"text": cron, "timeZone": "UTC", "creationWindow": "14400s"}},
            kind: {},
            "updateTime": _now(),
        }
        self.schedules[(instance, database, name)] = body
        return body

    def handle(self, request: httpx.Request) -> httpx.Response:
        parts = request.url.path.removeprefix("/v1/").split("/")
        if len(parts) >= 7 and parts[4] == "databases" and parts[6] == "backupSchedules":
            body = request.read()
            payload: Any = httpx.Response(200, content=body).json() if body else None
            self.sent.append((request.method, "/".join(parts), payload))
            return self._schedules(request.method, parts[3], parts[5], parts[7:], request.url.params, payload)
        return super().handle(request)

    def _schedules(self, method: str, instance: str, database: str, rest: list[str], params: Mapping[str, str], payload: Any) -> httpx.Response:
        if self.instances[instance].get("instanceType") == "FREE_INSTANCE":
            return self._refuse(400, "FAILED_PRECONDITION", "Backups are not supported for free instances.")
        if not rest and method == "GET":
            found = [body for (i, d, _), body in self.schedules.items() if (i, d) == (instance, database)]
            return httpx.Response(200, json={"backupSchedules": found} if found else {})
        if not rest and method == "POST":
            name = params["backupScheduleId"]
            if (instance, database, name) in self.schedules:
                return self._refuse(409, "ALREADY_EXISTS", f"Backup schedule already exists: {name}")
            if "incrementalBackupSpec" in payload and self.instances[instance].get("edition") == "STANDARD":
                return self._refuse(400, "FAILED_PRECONDITION", "Feature INCREMENTAL_BACKUPS is not available to Instance, in Edition STANDARD.")
            refused = self._judged(payload)
            if refused is not None:
                return refused
            kind = "incrementalBackupSpec" if "incrementalBackupSpec" in payload else "fullBackupSpec"
            return httpx.Response(200, json=self._keep(instance, database, name, payload["spec"]["cronSpec"]["text"], payload["retentionDuration"], kind))
        found = self.schedules.get((instance, database, rest[0])) if rest else None
        if found is None:
            return self._refuse(404, "NOT_FOUND", f"Backup schedule not found: {rest}")
        if method == "GET":
            return httpx.Response(200, json=found)
        if method == "PATCH":
            refused = self._judged(payload)
            if refused is not None:
                return refused
            found["spec"]["cronSpec"]["text"] = payload["spec"]["cronSpec"]["text"]
            found["retentionDuration"] = payload["retentionDuration"]
            found["updateTime"] = _now()
            return httpx.Response(200, json=found)
        if method == "DELETE":
            del self.schedules[(instance, database, rest[0])]
            return httpx.Response(200, json={})
        return self._refuse(400, "INVALID_ARGUMENT", "method")

    def _judged(self, payload: Any) -> httpx.Response | None:
        cron = str(payload["spec"]["cronSpec"]["text"])
        minute, hour = cron.split(" ")[:2]
        if "*" in minute or "*" in hour:
            return self._refuse(400, "INVALID_ARGUMENT", f"Invalid Crontab expression {cron}. Backups must be scheduled at least 12h apart.")
        return None


def _adapter(fake: FakeSchedules) -> SpannerAdapter:
    return _paid_adapter(fake)


# --- the scenario, here and against a paid instance ---------------------------------


async def scenario_schedules_round_trip(adapter: SpannerAdapter, instance: str, database: str, tag: str) -> None:
    """Make a schedule from the folder, look at it, change it, be refused, delete it."""
    name = f"sc-{tag}"
    folder = schedules_id(instance)
    backups = await adapter.list_children(backups_id(instance))
    assert isinstance(backups[0], DirectoryNode) and backups[0].id == folder

    create = adapter.action("create_backup_schedule")
    form = {"database": database, "name": name, "repeat": "daily", "at": "03:00", "keep_days": 2}
    preview = await create.preview(folder, form)  # type: ignore[attr-defined]
    assert "Every day at 03:00 UTC" in preview.items
    result = await create.perform(folder, form)  # type: ignore[attr-defined]
    assert result.reload_node_ids == [folder]

    listed = await adapter.list_children(folder)
    node = next(one for one in listed if one.id == schedule_id(instance, database, name))
    assert isinstance(node, BackupScheduleNode) and node.cron == "0 3 * * *" and node.retention_seconds == 2 * 86400
    assert node.summary == f"{database} · Every day at 03:00 UTC" and not node.incremental
    assert [one.id for one in await adapter.path_to(node.id)] == [instance, backups_id(instance), folder, node.id]
    view = await adapter.read_content(ContentRequest(node_id=node.id, representation="view"))
    assert isinstance(view, DocumentView) and view.header.title == name
    assert isinstance(await adapter.read_content(ContentRequest(node_id=node.id, representation="tree")), JsonContent)
    assert {action.name for action in await adapter.available(node.id)} == {"change_backup_schedule", "delete_backup_schedule"}
    assert {action.name for action in await adapter.available(folder)} == {"create_backup_schedule"}

    with pytest.raises(ActionRefused, match="already there"):
        await create.preview(database_id(instance, database), {"name": name})  # type: ignore[attr-defined]
    with pytest.raises(ActionRefused, match="Enterprise edition"):
        await create.preview(database_id(instance, database), {"name": f"in-{tag}", "incremental": True})  # type: ignore[attr-defined]

    change = adapter.action("change_backup_schedule")
    hints = await change.field_hints(node.id)  # type: ignore[attr-defined]
    assert hints.values == {"repeat": "daily", "at": "03:00", "weekday": "sun", "day": "1", "cron": "", "keep_days": "2"}
    week = {"repeat": "weekly", "at": "04:30", "weekday": "mon", "keep_days": 3}
    await change.perform(node.id, week)  # type: ignore[attr-defined]
    changed = await adapter.path_to(node.id)
    assert isinstance(changed[-1], BackupScheduleNode) and changed[-1].cron == "30 4 * * 1"
    assert changed[-1].retention_seconds == 3 * 86400
    # Spanner's own rule, said in its own words.
    with pytest.raises(ActionRefused, match="12h"):
        await change.perform(node.id, {"repeat": "crontab", "at": "03:00", "cron": "*/5 * * * *", "keep_days": 3})  # type: ignore[attr-defined]

    delete = adapter.action("delete_backup_schedule")
    gone = await delete.preview(node.id, {})  # type: ignore[attr-defined]
    assert not gone.blocked and name in gone.items[0]
    await delete.perform(node.id, {})  # type: ignore[attr-defined]
    with pytest.raises(NodeNotFound):
        await adapter.path_to(node.id)


# --- here, against the fake ----------------------------------------------------------


@pytest.mark.parametrize("database", ["bk_google", "bk_pg"])
async def test_a_schedule_is_made_viewed_changed_and_deleted(database: str) -> None:
    fake = FakeSchedules()
    await scenario_schedules_round_trip(_adapter(fake), PAID, database, "t1")
    made_one = next(payload for method, path, payload in fake.sent if method == "POST" and path.endswith("backupSchedules"))
    assert made_one == {"spec": {"cronSpec": {"text": "0 3 * * *"}}, "retentionDuration": "172800s", "fullBackupSpec": {}}
    patched = next(path for method, path, _ in fake.sent if method == "PATCH")
    assert patched.endswith("backupSchedules/sc-t1")


async def test_spanners_own_daily_schedule_is_listed_with_its_database() -> None:
    adapter = _adapter(FakeSchedules())
    listed = await adapter.list_children(schedules_id(PAID))
    assert [node.id for node in listed] == [schedule_id(PAID, "bk_google", DEFAULT), schedule_id(PAID, "bk_pg", DEFAULT)]
    assert isinstance(listed[0], BackupScheduleNode) and listed[0].retention_seconds == 604800


async def test_a_ticked_folder_of_backups_admits_only_what_its_offers_say() -> None:
    # The menu judges a tick by the node rather than asking per tick, so the
    # folders must say what they admit or they admit a database's actions.
    adapter = _adapter(FakeSchedules())
    backups = next(node for node in await adapter.list_children(PAID) if node.id == backups_id(PAID))
    schedules = (await adapter.list_children(backups_id(PAID)))[0]
    for folder in (backups, schedules):
        assert isinstance(folder, DirectoryNode) and folder.actions is not None
        offered = {action.name for action in (await adapter.action_offers(folder.id)).actions}
        assert set(folder.actions) == offered
    assert schedules.actions == ["create_backup_schedule"]


async def test_a_schedule_asked_on_a_database_takes_that_database() -> None:
    fake = FakeSchedules()
    adapter = _adapter(fake)
    create = adapter.action("create_backup_schedule")
    hints = await create.field_hints(database_id(PAID, "bk_pg"))  # type: ignore[attr-defined]
    assert hints.values == {"database": "bk_pg"}
    with pytest.raises(ActionRefused, match="Choose a database"):
        await create.preview(database_id(PAID, "bk_pg"), {"name": "sc", "database": "bk_google"})  # type: ignore[attr-defined]
    with pytest.raises(ActionRefused, match="Choose a database"):
        await create.preview(schedules_id(PAID), {"name": "sc"})  # type: ignore[attr-defined]
    folder_hints = await create.field_hints(schedules_id(PAID))  # type: ignore[attr-defined]
    assert [choice.value for choice in folder_hints.choices["database"]] == ["bk_google", "bk_pg"]
    with pytest.raises(ValueError):
        await create.preview(database_id(PAID, "bk_pg"), {"name": "sc", "repeat": "crontab", "cron": "every day"})  # type: ignore[attr-defined]
    with pytest.raises(ValueError):
        await create.preview(database_id(PAID, "bk_pg"), {"name": "sc", "at": "25:00"})  # type: ignore[attr-defined]
    await create.perform(database_id(PAID, "bk_pg"), {"name": "sc"})  # type: ignore[attr-defined]
    assert (PAID, "bk_pg", "sc") in fake.schedules


async def test_a_free_instance_offers_no_schedule_and_says_why() -> None:
    adapter = _adapter(FakeSchedules())
    offers = await adapter.action_offers(database_id(FREE, "dp_google"))
    assert "create_backup_schedule" not in {action.name for action in offers.actions}
    assert offers.reason_for("create_backup_schedule") == (
        "A free Spanner instance keeps no backups; upgrade it in Google Cloud to make them"
    )
    with pytest.raises(NodeNotFound):
        await adapter.list_children(schedules_id(FREE))


def test_a_schedule_id_names_its_database_and_is_no_other_kind_of_id() -> None:
    assert in_schedules("inst/schedules") is not None and in_schedules("inst/schedules/db/sc") is not None
    found = in_schedules(schedule_id("inst", "db", "sc"))
    assert found is not None and (found.instance, found.database, found.schedule) == ("inst", "db", "sc")
    assert in_schedules("inst/schedules/db") is None and in_schedules("inst/backups/sc") is None
    assert in_backups(schedule_id("inst", "db", "sc")) is None
    with pytest.raises(ValueError):
        named(schedules_id("inst"))


def test_a_schedule_is_read_as_spanner_answers_it() -> None:
    body = FakeSchedules().schedules[(PAID, "bk_google", DEFAULT)]
    node = schedule_node(PAID, "bk_google", body)
    assert node.cron == "52 14 * * *" and node.summary == "bk_google · Every day at 14:52 UTC"
    view = schedule_view(PAID, "bk_google", body, database_here=True)
    assert isinstance(view.blocks[0].blocks[0].fields[0].value, LinkValue)  # type: ignore[union-attr]
    assert seconds("604800s") == 604800 and seconds("1.5s") == 1 and seconds(None) is None


# --- against the emulator ---------------------------------------------------------------


async def test_the_emulator_shows_no_schedules(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = SpannerAdapter(SpannerEmulator(endpoint=spanner_stand.url, project=spanner_stand.project, instance=spanner_stand.instance))
    with pytest.raises(NodeNotFound):
        await adapter.list_children(schedules_id(spanner_stand.instance))
    database = database_id(spanner_stand.instance, spanner_stand.google)
    offers = await adapter.action_offers(database)
    assert offers.reason_for("create_backup_schedule") == "The Spanner emulator keeps no backups"
    # Asked anyway, the emulator's own answer to schedules is said in words (checked).
    with pytest.raises(AdapterError, match="emulator keeps no backups"):
        await adapter._session.schedules(spanner_stand.instance, spanner_stand.google)  # noqa: SLF001 - the emulator's raw answer
