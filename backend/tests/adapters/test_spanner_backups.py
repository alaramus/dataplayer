"""An instance's backups: the folder, the view, the actions and their refusals (D540, D541).

The scenarios take an adapter and the names of an instance that keeps
backups, so the same ones run here against a fake of Google's API and, by
hand, against a paid instance. The emulator keeps no backups and answers 501;
what that means to a person is tested against it.
"""

from collections.abc import Mapping
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest

from app.adapters.actions import ActionRefused
from app.adapters.catalog import BackupNode, DirectoryNode
from app.adapters.content import ContentRequest, JsonContent
from app.adapters.fetch import FetchRequest
from app.adapters.operations import OperationTarget, ProducesJob
from app.adapters.protocol import AdapterError, NodeNotFound
from app.adapters.spanner.adapter import SpannerAdapter
from app.adapters.spanner.backup_actions import Settling
from app.adapters.spanner.backups import backup_node, backup_view
from app.adapters.spanner.ids import (
    backup_id,
    backups_id,
    database_id,
    in_backups,
    instance_id,
    named,
)
from app.adapters.spanner.options import SpannerAccount, SpannerEmulator
from app.adapters.spanner.reports import operation_rows
from app.adapters.spanner.session import refusal
from app.adapters.views import DocumentView, LinkValue
from tests.adapters.spanner_stand import Stand, spanner_stand  # noqa: F401 - the fixture
from tests.adapters.test_spanner import ACCOUNT, Cloud

PROJECT = "project-59ae1631-2b75-4a79-9d1"
PAID = "dp-spanner-paid"
OTHER = "dp-spanner-paid-2"
FREE = "dp-spanner"
REGIONAL = f"projects/{PROJECT}/instanceConfigs/regional-europe-west1"


# --- a fake of Google's admin API -------------------------------------------------


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%S.%fZ")


class FakeGoogle:
    """Instances, databases and backups kept in memory, answering as Spanner does (checked).

    Every operation is done when it is answered, as the smallest database's
    never is on real Spanner; the waiting is the real one's.
    """

    def __init__(self) -> None:
        base = f"projects/{PROJECT}/instances"
        self.instances: dict[str, dict[str, Any]] = {
            PAID: {"name": f"{base}/{PAID}", "config": REGIONAL, "processingUnits": 100, "edition": "STANDARD", "state": "READY"},
            OTHER: {"name": f"{base}/{OTHER}", "config": REGIONAL, "processingUnits": 100, "edition": "STANDARD", "state": "READY"},
            FREE: {"name": f"{base}/{FREE}", "config": REGIONAL, "instanceType": "FREE_INSTANCE", "state": "READY"},
        }
        self.databases: dict[tuple[str, str], dict[str, Any]] = {}
        self.backups: dict[tuple[str, str], dict[str, Any]] = {}
        self.operations: dict[str, dict[str, Any]] = {}
        self.sent: list[tuple[str, str, Any]] = []
        self.denied: set[str] = set()
        for instance, database, dialect in ((PAID, "bk_google", "GOOGLE_STANDARD_SQL"), (PAID, "bk_pg", "POSTGRESQL"), (FREE, "dp_google", "GOOGLE_STANDARD_SQL")):
            self.databases[(instance, database)] = {
                "name": f"{base}/{instance}/databases/{database}",
                "state": "READY",
                "databaseDialect": dialect,
                "earliestVersionTime": (datetime.now(UTC) - timedelta(hours=1)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            }

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    def _operation(self, name: str, kind: str, metadata: dict[str, Any], response: dict[str, Any]) -> dict[str, Any]:
        operation = {
            "name": f"{name}/operations/op{len(self.operations)}",
            "metadata": {"@type": f"type.googleapis.com/google.spanner.admin.database.v1.{kind}", **metadata, "progress": {"progressPercent": 100, "startTime": _now(), "endTime": _now()}},
            "done": True,
            "response": response,
        }
        self.operations[operation["name"]] = operation
        return operation

    def _refuse(self, code: int, status: str, message: str) -> httpx.Response:
        return httpx.Response(code, json={"error": {"code": code, "message": message, "status": status}})

    def handle(self, request: httpx.Request) -> httpx.Response:
        path = request.url.path.removeprefix("/v1/")
        body = request.read()
        payload: Any = httpx.Response(200, content=body).json() if body else None
        self.sent.append((request.method, path, payload))
        parts = path.split("/")
        if parts[:2] != ["projects", PROJECT] or len(parts) < 3:
            return self._refuse(404, "NOT_FOUND", "Project not found")
        if path in self.operations:
            return httpx.Response(200, json=self.operations[path])
        if path.endswith(":testIamPermissions"):
            return httpx.Response(200, json={"permissions": [one for one in payload["permissions"] if one not in self.denied]})
        if len(parts) == 3 and parts[2] == "instances":
            return httpx.Response(200, json={"instances": list(self.instances.values())})
        instance = parts[3].split(":")[0]
        if instance not in self.instances:
            return self._refuse(404, "NOT_FOUND", f"Instance not found: {instance}")
        free = self.instances[instance].get("instanceType") == "FREE_INSTANCE"
        rest = parts[4:]
        if not rest:
            return httpx.Response(200, json=self.instances[instance])
        if rest[0] == "databases" and len(rest) == 1:
            return httpx.Response(200, json={"databases": [db for (i, _), db in self.databases.items() if i == instance]})
        if rest[0] == "databases:restore":
            return self._restore(instance, payload, free)
        if rest[0] == "databases":
            database = self.databases.get((instance, rest[1]))
            if database is None:
                return self._refuse(404, "NOT_FOUND", f"Database not found: {rest[1]}")
            return httpx.Response(200, json=database)
        if rest[0] == "backupOperations":
            return httpx.Response(200, json={"operations": [op for op in self.operations.values() if f"/instances/{instance}/backups/" in op["name"]]})
        if rest[0] in ("backups", "backups:copy"):
            if free:
                return self._refuse(400, "FAILED_PRECONDITION", "Backups are not supported for free instances.")
            return self._backups(request.method, instance, rest, request.url.params, payload)
        return self._refuse(404, "NOT_FOUND", path)

    def _backups(self, method: str, instance: str, rest: list[str], params: Mapping[str, str], payload: Any) -> httpx.Response:
        base = f"projects/{PROJECT}/instances/{instance}/backups"
        if rest == ["backups"] and method == "GET":
            return httpx.Response(200, json={"backups": [b for (i, _), b in self.backups.items() if i == instance]})
        if rest == ["backups"] and method == "POST":
            name = params["backupId"]
            if (instance, name) in self.backups:
                return self._refuse(409, "ALREADY_EXISTS", f"Backup {base}/{name} already exists.")
            database = str(payload["database"])
            source = self.databases[(database.split("/")[3], database.rsplit("/", 1)[-1])]
            backup = self._made(f"{base}/{name}", database, source["databaseDialect"], payload["expireTime"], payload.get("versionTime"))
            return httpx.Response(200, json=self._operation(backup["name"], "CreateBackupMetadata", {"name": backup["name"], "database": database}, backup))
        if rest == ["backups:copy"]:
            name = payload["backupId"]
            source = self._backup_at(str(payload["sourceBackup"]))
            if source is None:
                return self._refuse(404, "NOT_FOUND", "Backup not found")
            backup = self._made(f"{base}/{name}", source["database"], source["databaseDialect"], payload["expireTime"], source["versionTime"])
            return httpx.Response(200, json=self._operation(backup["name"], "CopyBackupMetadata", {"name": backup["name"], "sourceBackup": source["name"]}, backup))
        found = self.backups.get((instance, rest[1]))
        if found is None:
            return self._refuse(404, "NOT_FOUND", f"Backup not found: {base}/{rest[1]}")
        if method == "GET":
            return httpx.Response(200, json=found)
        if method == "PATCH":
            found["expireTime"] = payload["expireTime"]
            return httpx.Response(200, json=found)
        if method == "DELETE":
            del self.backups[(instance, rest[1])]
            return httpx.Response(200, json={})
        return self._refuse(400, "INVALID_ARGUMENT", "method")

    def _made(self, name: str, database: str, dialect: str, expire: str, version: str | None) -> dict[str, Any]:
        backup = {
            "name": name,
            "database": database,
            "expireTime": expire,
            "createTime": _now(),
            "versionTime": version or _now(),
            "state": "READY",
            "sizeBytes": "4096",
            "databaseDialect": dialect,
            "maxExpireTime": (datetime.now(UTC) + timedelta(days=366)).strftime("%Y-%m-%dT%H:%M:%SZ"),
            "encryptionInfo": {"encryptionType": "GOOGLE_DEFAULT_ENCRYPTION"},
        }
        parts = name.split("/")
        self.backups[(parts[3], parts[5])] = backup
        return backup

    def _backup_at(self, name: str) -> dict[str, Any] | None:
        parts = name.split("/")
        return self.backups.get((parts[3], parts[5])) if len(parts) == 6 else None

    def _restore(self, instance: str, payload: Any, free: bool) -> httpx.Response:
        if free:
            return self._refuse(400, "FAILED_PRECONDITION", "Restore is not supported for free instances.")
        source = self._backup_at(str(payload["backup"]))
        if source is None:
            return self._refuse(404, "NOT_FOUND", "Backup not found")
        name = f"projects/{PROJECT}/instances/{instance}/databases/{payload['databaseId']}"
        database = {"name": name, "state": "READY_OPTIMIZING", "databaseDialect": source["databaseDialect"]}
        self.databases[(instance, payload["databaseId"])] = database
        return httpx.Response(200, json=self._operation(name, "RestoreDatabaseMetadata", {"name": name, "backupInfo": {"backup": source["name"]}}, database))


def _paid_adapter(fake: FakeGoogle) -> SpannerAdapter:
    return SpannerAdapter(SpannerAccount(account=ACCOUNT, project=PROJECT), Cloud(), transport=fake.transport())


# --- the scenarios, here and against a paid instance --------------------------------


async def made(adapter: SpannerAdapter, name: str, node_id: str | None, form: dict[str, Any]) -> str:
    """An action carried out as its job would: reviewed, planned, every unit run."""
    action = adapter.action(name)
    assert isinstance(action, ProducesJob)
    preview = await action.preview(node_id, form)  # type: ignore[attr-defined] - every job action previews
    assert not preview.blocked and preview.fingerprint
    plan = await action.plan_job(node_id, form, preview.fingerprint)
    for target in plan.targets:
        assert await action.run_unit(node_id, form, plan.unit_fingerprint, target) == "completed"
    assert await action.observe(node_id, form, plan.targets) == ["as_requested"] * len(plan.targets)
    return plan.summary


async def scenario_backups_round_trip(adapter: SpannerAdapter, instance: str, other: str, database: str, tag: str) -> None:
    """Make, look at, keep longer, copy, restore and delete one database's backup."""
    name = f"bk-{tag}"
    await made(adapter, "create_backup", database_id(instance, database), {"name": name, "keep_days": 2})
    folder = await adapter.list_children(backups_id(instance))
    node = next(node for node in folder if node.id == backup_id(instance, name))
    assert isinstance(node, BackupNode) and node.database == database and node.state == "READY"
    assert node.encryption == "GOOGLE_DEFAULT_ENCRYPTION" and node.expire_time is not None
    view = await adapter.read_content(ContentRequest(node_id=node.id, representation="view"))
    assert isinstance(view, DocumentView) and view.header.title == name
    assert isinstance(await adapter.read_content(ContentRequest(node_id=node.id, representation="tree")), JsonContent)
    names = {action.name for action in await adapter.available(node.id)}
    assert names == {"restore_backup", "copy_backup", "set_backup_expiry", "delete_backup"}

    later = datetime.now(UTC) + timedelta(days=5)
    result = await adapter.action("set_backup_expiry").perform(node.id, {"expires_at": later.isoformat()})  # type: ignore[attr-defined]
    assert result.reload_node_ids == [backups_id(instance)]
    moved = await adapter.list_children(backups_id(instance))
    kept = next(one for one in moved if one.id == node.id)
    assert isinstance(kept, BackupNode) and kept.expire_time is not None and abs((kept.expire_time - later).total_seconds()) < 2

    copy = f"cp-{tag}"
    await made(adapter, "copy_backup", node.id, {"instance": other, "name": copy, "keep_days": 1})
    assert backup_id(other, copy) in {one.id for one in await adapter.list_children(backups_id(other))}

    restored = f"rs_{tag}"[:30]
    await made(adapter, "restore_backup", node.id, {"database": restored})
    assert database_id(instance, restored) in {one.id for one in await adapter.list_children(instance_id(instance))}
    with pytest.raises(ActionRefused, match="already has a database"):
        await adapter.action("restore_backup").preview(node.id, {"database": restored})  # type: ignore[attr-defined]

    for gone in (backup_id(other, copy), node.id):
        delete = adapter.action("delete_backup")
        preview = await delete.preview(gone, {})  # type: ignore[attr-defined]
        if not preview.blocked:
            await delete.perform(gone, {})  # type: ignore[attr-defined]
    with pytest.raises(NodeNotFound):
        await adapter.path_to(backup_id(other, copy))


async def scenario_refusals_before_anything_is_sent(adapter: SpannerAdapter, instance: str, database: str) -> None:
    create = adapter.action("create_backup")
    soon = (datetime.now(UTC) + timedelta(hours=1)).isoformat()
    with pytest.raises(ActionRefused, match="still to come"):
        await create.preview(database_id(instance, database), {"name": "bk-later", "version_time": soon})  # type: ignore[attr-defined]
    long_ago = (datetime.now(UTC) - timedelta(days=30)).isoformat()
    with pytest.raises(ActionRefused, match="keeps versions only from"):
        await create.preview(database_id(instance, database), {"name": "bk-old", "version_time": long_ago})  # type: ignore[attr-defined]
    with pytest.raises(ValueError):
        await create.preview(database_id(instance, database), {"name": "Bad Name"})  # type: ignore[attr-defined]


# --- here, against the fake ----------------------------------------------------------


@pytest.mark.parametrize("database", ["bk_google", "bk_pg"])
async def test_a_backup_is_made_viewed_kept_copied_restored_and_deleted(database: str) -> None:
    fake = FakeGoogle()
    await scenario_backups_round_trip(_paid_adapter(fake), PAID, OTHER, database, "t1")
    made_one = next(payload for method, path, payload in fake.sent if method == "POST" and path.endswith(f"{PAID}/backups"))
    assert made_one["database"].endswith(f"/databases/{database}") and "versionTime" not in made_one
    copied = next(payload for method, path, payload in fake.sent if path.endswith("backups:copy"))
    assert copied["sourceBackup"].endswith(f"/instances/{PAID}/backups/bk-t1") and copied["backupId"] == "cp-t1"
    restored = next(payload for method, path, payload in fake.sent if path.endswith("databases:restore"))
    assert restored == {"databaseId": "rs_t1", "backup": f"projects/{PROJECT}/instances/{PAID}/backups/bk-t1"}
    assert fake.backups == {}


async def test_the_form_is_checked_against_the_database_first() -> None:
    fake = FakeGoogle()
    await scenario_refusals_before_anything_is_sent(_paid_adapter(fake), PAID, "bk_google")
    assert not [one for one in fake.sent if one[0] != "GET"]


async def test_a_moment_inside_retention_is_sent_as_the_version_time() -> None:
    fake = FakeGoogle()
    moment = datetime.now(UTC) - timedelta(minutes=5)
    await made(_paid_adapter(fake), "create_backup", database_id(PAID, "bk_google"), {"name": "bk-then", "version_time": moment.isoformat()})
    sent = next(payload for method, path, payload in fake.sent if method == "POST")
    assert sent["versionTime"] == moment.strftime("%Y-%m-%dT%H:%M:%SZ")
    assert (await _paid_adapter(fake).read_content(ContentRequest(node_id=backup_id(PAID, "bk-then"), representation="view"))).kind == "view"


async def test_a_backup_in_use_or_taken_name_is_refused_with_words() -> None:
    fake = FakeGoogle()
    adapter = _paid_adapter(fake)
    await made(adapter, "create_backup", database_id(PAID, "bk_google"), {"name": "bk-used", "keep_days": 1})
    with pytest.raises(ActionRefused, match="already there"):
        await adapter.action("create_backup").preview(database_id(PAID, "bk_google"), {"name": "bk-used"})  # type: ignore[attr-defined]
    fake.backups[(PAID, "bk-used")]["referencingDatabases"] = [f"projects/{PROJECT}/instances/{PAID}/databases/rs"]
    preview = await adapter.action("delete_backup").preview(backup_id(PAID, "bk-used"), {})  # type: ignore[attr-defined]
    assert preview.blocked and "rs" in preview.items[0]
    with pytest.raises(ActionRefused):
        await adapter.action("delete_backup").perform(backup_id(PAID, "bk-used"), {})  # type: ignore[attr-defined]
    fake.backups[(PAID, "bk-used")]["state"] = "CREATING"
    with pytest.raises(ActionRefused, match="one at a time"):
        await adapter.action("create_backup").preview(database_id(PAID, "bk_google"), {"name": "bk-next"})  # type: ignore[attr-defined]
    with pytest.raises(ActionRefused, match="once it is ready"):
        await adapter.action("restore_backup").preview(backup_id(PAID, "bk-used"), {"database": "rs2"})  # type: ignore[attr-defined]
    # A backup still being made is neither done nor undone when read back.
    with pytest.raises(Settling):
        await adapter.action("create_backup").observe(database_id(PAID, "bk_google"), {"name": "bk-used"}, [_target(PAID, "bk-used")])  # type: ignore[attr-defined]


def _target(instance: str, name: str) -> OperationTarget:
    return OperationTarget(schema_name=instance, name=name)


async def test_a_restore_goes_only_into_an_instance_of_the_same_configuration() -> None:
    fake = FakeGoogle()
    fake.instances[OTHER]["config"] = f"projects/{PROJECT}/instanceConfigs/regional-us-east1"
    adapter = _paid_adapter(fake)
    await made(adapter, "create_backup", database_id(PAID, "bk_google"), {"name": "bk-cfg", "keep_days": 1})
    with pytest.raises(ActionRefused, match="another configuration"):
        await adapter.action("restore_backup").preview(backup_id(PAID, "bk-cfg"), {"database": "x1", "instance": OTHER})  # type: ignore[attr-defined]
    hints = await adapter.action("restore_backup").field_hints(backup_id(PAID, "bk-cfg"))  # type: ignore[attr-defined]
    assert [choice.value for choice in hints.choices["instance"]] == [PAID] and hints.values == {"instance": PAID}
    copies = await adapter.action("copy_backup").field_hints(backup_id(PAID, "bk-cfg"))  # type: ignore[attr-defined]
    assert sorted(choice.value for choice in copies.choices["instance"]) == [PAID, OTHER]


async def test_a_free_instance_shows_no_backups_and_says_why_it_makes_none() -> None:
    fake = FakeGoogle()
    adapter = _paid_adapter(fake)
    children = await adapter.list_children(instance_id(FREE))
    assert [node.id for node in children] == [database_id(FREE, "dp_google")]
    paid = await adapter.list_children(instance_id(PAID))
    assert isinstance(paid[0], DirectoryNode) and paid[0].id == backups_id(PAID) and paid[0].name == "Backups"
    offers = await adapter.action_offers(database_id(FREE, "dp_google"))
    assert "create_backup" not in {action.name for action in offers.actions}
    assert offers.reason_for("create_backup") == (
        "A free Spanner instance keeps no backups; upgrade it in Google Cloud to make them"
    )
    with pytest.raises(ActionRefused, match="free Spanner instance"):
        await adapter.action("create_backup").preview(database_id(FREE, "dp_google"), {"name": "bk-free"})  # type: ignore[attr-defined]
    with pytest.raises(NodeNotFound):
        await adapter.list_children(backups_id(FREE))


async def test_the_operations_report_carries_backup_operations() -> None:
    fake = FakeGoogle()
    adapter = _paid_adapter(fake)
    await made(adapter, "create_backup", database_id(PAID, "bk_google"), {"name": "bk-op", "keep_days": 1})
    rows = await adapter.fetch(_request("\\system/operations"))
    found = [row for row in rows.rows if row[2] == "backup"]
    assert found and found[0][:3] == [PAID, "bk_google", "backup"] and found[0][4] == "Backup bk-op of bk_google"
    assert found[0][5] == "100" and found[0][6] == "true"


def _request(node_id: str) -> FetchRequest:
    return FetchRequest(node_id=node_id)


# --- reading Spanner's answers ---------------------------------------------------------


def test_a_backup_id_has_a_slash_no_other_id_holds() -> None:
    assert in_backups(backups_id("i")) is not None and in_backups(backups_id("i")).backup is None  # type: ignore[union-attr]
    assert in_backups(backup_id("i", "b-1")) == in_backups("i/backups/b-1")
    assert in_backups("i.d") is None and in_backups("\\system/operations") is None and in_backups("i/other/b") is None
    with pytest.raises(ValueError):
        named(backup_id("i", "b"))


BODY = {
    "name": f"projects/{PROJECT}/instances/{PAID}/backups/probe-g",
    "database": f"projects/{PROJECT}/instances/{PAID}/databases/bk_google",
    "expireTime": "2026-12-07T06:41:38Z",
    "createTime": "2026-12-05T06:41:49.944847Z",
    "state": "CREATING",
    "encryptionInfo": {"encryptionType": "GOOGLE_DEFAULT_ENCRYPTION"},
    "versionTime": "2026-12-05T06:40:49Z",
    "databaseDialect": "GOOGLE_STANDARD_SQL",
    "maxExpireTime": "2027-12-06T06:41:49.944847Z",
}


def test_a_backup_is_read_as_spanner_answers_it() -> None:
    """The answer of a real backup still being made (checked): no size yet."""
    node = backup_node(PAID, BODY)
    assert node.id == backup_id(PAID, "probe-g") and node.summary == "bk_google · CREATING"
    assert node.size_bytes is None and node.version_time == datetime(2026, 12, 5, 6, 40, 49, tzinfo=UTC)
    assert node.created_at is not None and node.created_at.microsecond == 944847
    view = backup_view(PAID, {**BODY, "sizeBytes": "12345", "referencingDatabases": [f"projects/{PROJECT}/instances/{PAID}/databases/rs"]}, True)
    assert view.header.state is not None and view.header.state.tone == "busy"
    fields = {field.label: field.value for block in view.blocks for child in getattr(block, "blocks", []) for field in getattr(child, "fields", [])}
    assert fields["Database"] == LinkValue(text="bk_google", node_id=database_id(PAID, "bk_google"))
    assert fields["Size"].kind == "bytes" and fields["Being restored into"].kind == "list"
    gone = backup_view(PAID, BODY, False)
    assert gone.blocks[0].blocks[0].fields[0].value.kind == "text"  # type: ignore[union-attr]


def test_backup_and_restore_operations_are_one_row_each() -> None:
    running = operation_rows(PAID, "bk_google", {
        "name": f"{BODY['name']}/operations/o1",
        "metadata": {
            "@type": "type.googleapis.com/google.spanner.admin.database.v1.CreateBackupMetadata",
            "name": BODY["name"],
            "database": BODY["database"],
            "progress": {"startTime": "2026-12-05T06:41:49.944847Z"},
        },
    })
    assert running == [[PAID, "bk_google", "backup", None, "Backup probe-g of bk_google", None, "false", None, "o1"]]
    cancelled = operation_rows(PAID, "rs", {
        "name": "x/operations/o2",
        "done": True,
        "metadata": {
            "@type": "type.googleapis.com/google.spanner.admin.database.v1.RestoreDatabaseMetadata",
            "name": "projects/p/instances/i/databases/rs",
            "backupInfo": {"backup": BODY["name"]},
            "progress": {"progressPercent": 40, "endTime": "2026-12-05T07:00:00Z"},
            "cancelTime": "2026-12-05T07:00:00Z",
        },
    })
    assert cancelled == [[PAID, "rs", "restore", "2026-12-05T07:00:00Z", "Restore probe-g into rs", "40", "true", "Cancelled", "o2"]]


def test_what_the_emulator_lacks_is_said_rather_than_a_bare_status() -> None:
    """The emulator answers 501 with `{"code": 12}` and no message (checked)."""
    found = refusal(501, {"code": 12})
    assert isinstance(found, AdapterError) and found.error_kind == "config"
    assert "emulator keeps no backups" in found.message


def test_a_refused_permission_is_named_as_google_names_it() -> None:
    """A restore refused on the paid instance named its permission in an ErrorInfo (checked)."""
    denied = {
        "error": {
            "code": 403,
            "message": "Operation denied by [IAM permission 'spanner.backups.restoreDatabase' on resource '//spanner...'].",
            "status": "PERMISSION_DENIED",
            "details": [{"@type": "type.googleapis.com/google.rpc.ErrorInfo", "metadata": {"permission": "spanner.backups.restoreDatabase"}}],
        }
    }
    found = refusal(403, denied)
    assert isinstance(found, AdapterError) and found.error_kind == "auth"
    assert found.message.endswith("lacks the permission spanner.backups.restoreDatabase") and "//spanner" not in found.message
    plain = refusal(403, {"error": {"code": 403, "status": "PERMISSION_DENIED", "message": "denied"}})
    assert isinstance(plain, AdapterError) and "Database Admin" in plain.message


async def test_a_restore_the_account_may_not_make_is_refused_before_its_job() -> None:
    fake = FakeGoogle()
    adapter = _paid_adapter(fake)
    await made(adapter, "create_backup", database_id(PAID, "bk_google"), {"name": "bk-held", "keep_days": 1})
    fake.denied.add("spanner.backups.restoreDatabase")
    with pytest.raises(ActionRefused, match="lacks the permission spanner.backups.restoreDatabase"):
        await adapter.action("restore_backup").preview(backup_id(PAID, "bk-held"), {"database": "rs"})  # type: ignore[attr-defined]
    fake.denied = {"spanner.databases.create"}
    with pytest.raises(ActionRefused, match="lacks the permission spanner.databases.create"):
        await adapter.action("restore_backup").preview(backup_id(PAID, "bk-held"), {"database": "rs", "instance": OTHER})  # type: ignore[attr-defined]
    assert not any(path.endswith("databases:restore") for _, path, _ in fake.sent)


# --- against the emulator ---------------------------------------------------------------


async def test_the_emulator_shows_no_backups_and_refuses_to_make_one(spanner_stand: Stand) -> None:  # noqa: F811
    adapter = SpannerAdapter(SpannerEmulator(endpoint=spanner_stand.url, project=spanner_stand.project, instance=spanner_stand.instance))
    children = await adapter.list_children(instance_id(spanner_stand.instance))
    assert not [node for node in children if node.id == backups_id(spanner_stand.instance)]
    with pytest.raises(NodeNotFound):
        await adapter.list_children(backups_id(spanner_stand.instance))
    database = database_id(spanner_stand.instance, spanner_stand.google)
    offers = await adapter.action_offers(database)
    assert offers.reason_for("create_backup") == "The Spanner emulator keeps no backups"
    with pytest.raises(ActionRefused, match="emulator keeps no backups"):
        await adapter.action("create_backup").preview(database, {"name": "bk-emu"})  # type: ignore[attr-defined]
    with pytest.raises(NodeNotFound):
        await adapter.path_to(backup_id(spanner_stand.instance, "anything"))
    # Asked anyway, the emulator's own answer is said in words.
    with pytest.raises(AdapterError, match="emulator keeps no backups"):
        await adapter._session.backups(spanner_stand.instance)  # noqa: SLF001 - the emulator's raw answer
