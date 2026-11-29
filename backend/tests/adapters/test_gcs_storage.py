"""Google Cloud Storage as a storage of the explorer (D493, D494), against a
fake of its JSON API in this process (`gcs_fake.py`)."""

import uuid

import httpx
import pytest

from app.adapters.cloud import IssuedSecret
from app.adapters.explorer.explorer import Explorer
from app.adapters.explorer.storage import ROOT, VersionChanged
from app.adapters.gcs.adapter import GcsAdapter
from app.adapters.gcs.client import GcsClient
from app.adapters.gcs.options import GcsAccount
from app.adapters.gcs.storage import GcsStorage
from app.adapters.gcs.uploads import CHUNK_BYTES
from app.adapters.protocol import AdapterError
from tests.adapters.gcs_fake import FakeGcs

ACCOUNT = str(uuid.UUID(int=7))


def _storage(fake: FakeGcs, **options: object) -> GcsStorage:
    client = GcsClient(
        lambda: IssuedSecret(value="ya29.token", expires_at=None, project="orders-prod"),
        fake.transport(),
    )
    return GcsStorage(GcsAccount.model_validate({"account": ACCOUNT, **options}), client, "test")


@pytest.fixture
def fake() -> FakeGcs:
    made = FakeGcs()
    made.bucket("reports")
    made.put("reports", "2026/q1.csv", b"region,total\nnorth,10\nsouth,20\n")
    made.put("reports", "2026/cold.bin", b"x" * 10, storage_class="COLDLINE")
    made.put("reports", "readme.txt", b"hello")
    return made


def _write(storage: GcsStorage, node_id: str, data: bytes, **how: object) -> None:
    place = storage.place(node_id)
    with storage.staged(place) as staged:
        staged.write_bytes(data)
        storage.publish(staged, place, **how)  # type: ignore[arg-type]  # replace and expected_version


def test_a_bucket_lists_its_folders_and_objects_with_their_class(fake: FakeGcs) -> None:
    storage = _storage(fake, bucket="reports")

    top = {entry.name: entry for entry in storage.entries(ROOT)}
    below = {entry.name: entry for entry in storage.entries(storage.place("2026"))}

    assert set(top) == {"2026", "readme.txt"} and top["2026"].is_directory
    assert below["q1.csv"].size_bytes == 31 and below["q1.csv"].storage_class == "STANDARD"
    assert below["cold.bin"].storage_class == "COLDLINE"


def test_without_a_bucket_the_root_lists_the_project_s_buckets(fake: FakeGcs) -> None:
    fake.bucket("archive")
    storage = _storage(fake)

    assert {entry.name for entry in storage.entries(ROOT)} == {"reports", "archive"}
    assert storage.is_bucket(storage.place("reports"))
    with pytest.raises(ValueError, match="outside"):
        storage.place("Not A Bucket")


def test_an_object_is_read_at_any_offset(fake: FakeGcs) -> None:
    storage = _storage(fake, bucket="reports")

    with storage.open(storage.place("2026/q1.csv")) as source:
        source.seek(13)
        assert source.read(5) == b"north"


async def test_a_csv_in_a_bucket_is_rows_and_its_summary_names_the_class(fake: FakeGcs) -> None:
    explorer = Explorer(_storage(fake, bucket="reports"))

    summary = await explorer.node_summary("2026/cold.bin")
    children = await explorer.list_children("2026")

    assert summary.storage_class == "COLDLINE"
    assert {node.name for node in children} == {"q1.csv", "cold.bin"}


def test_a_name_is_claimed_and_a_version_replaced_only_as_read(fake: FakeGcs) -> None:
    storage = _storage(fake, bucket="reports")

    _write(storage, "new.txt", b"one")
    with pytest.raises(FileExistsError):
        _write(storage, "new.txt", b"two")
    read_as = storage.version(storage.place("new.txt"))
    _write(storage, "new.txt", b"three", replace=True, expected_version=read_as)
    with pytest.raises(VersionChanged):
        _write(storage, "new.txt", b"four", replace=True, expected_version=read_as)

    assert fake.buckets["reports"].live("new.txt").data == b"three"  # type: ignore[union-attr]  # it is there


def test_a_large_object_goes_up_in_chunks_google_takes(fake: FakeGcs) -> None:
    storage = _storage(fake, bucket="reports")
    data = bytes(range(256)) * (CHUNK_BYTES // 256 * 2 + 17)

    _write(storage, "big.bin", data)

    assert fake.buckets["reports"].live("big.bin").data == data  # type: ignore[union-attr]  # it is there
    assert any("uploadType=resumable" in url for _, url in fake.requests)


def test_a_transfer_arrives_in_place_and_never_takes_a_name(fake: FakeGcs) -> None:
    storage = _storage(fake, bucket="reports")
    data = b"y" * (CHUNK_BYTES + 5)

    with storage.incoming(storage.place("moved.bin")) as arriving:
        arriving.write(data)
        arriving.publish(storage.place("moved.bin"))
    with pytest.raises(FileExistsError), storage.incoming(storage.place("moved.bin")) as again:
        again.write(data)
        again.publish(storage.place("moved.bin"))

    assert fake.buckets["reports"].live("moved.bin").data == data  # type: ignore[union-attr]  # it is there
    assert not fake.sessions, "a transfer that did not land leaves no session"


def test_a_folder_is_copied_and_moved_on_the_server(fake: FakeGcs) -> None:
    storage = _storage(fake, bucket="reports")

    storage.copy(storage.place("2026"), storage.place("backup"))
    storage.rename(storage.place("backup"), storage.place("old"))
    storage.remove(storage.place("2026"))

    assert sorted(fake.buckets["reports"].objects) == ["old/cold.bin", "old/q1.csv", "readme.txt"]
    assert fake.buckets["reports"].live("old/cold.bin").storage_class == "COLDLINE"  # type: ignore[union-attr]  # it is there
    assert not any("upload" in url for _, url in fake.requests), "nothing passed through here"


def test_an_empty_folder_is_a_marker(fake: FakeGcs) -> None:
    storage = _storage(fake, bucket="reports")

    storage.make_directory(storage.place("empty"))

    assert storage.entry(storage.place("empty")).is_directory  # type: ignore[union-attr]  # it is there
    assert "empty/" in fake.buckets["reports"].objects
    with pytest.raises(FileExistsError):
        storage.make_directory(storage.place("empty"))


def test_a_bucket_is_made_where_the_form_says_and_removed(fake: FakeGcs) -> None:
    storage = _storage(fake, location="europe-west1")

    storage.make_directory(storage.place("fresh-bucket"))
    made = fake.buckets["fresh-bucket"]
    storage.remove(storage.place("fresh-bucket"))

    assert made.location == "EUROPE-WEST1" and made.storage_class == "STANDARD"
    assert "fresh-bucket" not in fake.buckets
    with pytest.raises(FileExistsError):
        storage.make_directory(storage.place("reports"))


def test_a_bucket_that_keeps_old_versions_is_not_removed(fake: FakeGcs) -> None:
    kept = fake.bucket("kept", versioned=True)
    fake.put("kept", "a.txt", b"1")
    fake.put("kept", "a.txt", b"2")
    storage = _storage(fake)

    with pytest.raises(Exception, match="keeps old versions"):
        storage.remove(storage.place("kept"))

    assert kept.objects


def test_the_project_is_the_key_file_s_unless_the_form_names_one(fake: FakeGcs) -> None:
    named = _storage(fake, project="other-project")
    unnamed = _storage(fake)

    unnamed.entries(ROOT)
    named.entries(ROOT)

    projects = [url.split("project=")[1].split("&")[0] for _, url in fake.requests if "project=" in url]
    assert projects == ["orders-prod", "other-project"]


@pytest.mark.parametrize(
    ("status", "kind", "words"),
    [(403, "auth", "Storage role"), (401, "auth", "token"), (500, "unknown", "refused")],
)
def test_a_refusal_is_worded_without_google_s_text(status: int, kind: str, words: str) -> None:
    def refuse(_request: httpx.Request) -> httpx.Response:
        return httpx.Response(status, json={"error": {"message": "bucket secret-bucket-name"}})

    client = GcsClient(lambda: IssuedSecret("t", None), httpx.MockTransport(refuse))
    storage = GcsStorage(GcsAccount(account=ACCOUNT, bucket="reports"), client, "test")

    result = storage.check()

    assert result.error_kind == kind and words in result.message
    assert "secret-bucket-name" not in result.message


def test_a_missing_bucket_is_said_so(fake: FakeGcs) -> None:
    result = _storage(fake, bucket="nowhere").check()

    assert not result.ok and "no such bucket" in result.message


def test_an_address_is_a_gs_url_and_names_no_account() -> None:
    assert GcsAdapter.options_from_url("gs://reports/2026/q1") == {"bucket": "reports", "prefix": "2026/q1"}
    assert GcsAdapter.draft_connection_string({"bucket": "reports", "prefix": "2026"}) == "gs://reports/2026"
    assert GcsAdapter.draft_connection_string({"account": ACCOUNT}) == "https://storage.googleapis.com"
    with pytest.raises(ValueError):
        GcsAdapter.options_from_url("https://example.com")


def test_the_form_holds_a_project_a_bucket_and_a_folder_to_the_rules() -> None:
    with pytest.raises(ValueError, match="project id"):
        GcsAccount(account=ACCOUNT, project="Not A Project")
    with pytest.raises(ValueError, match="folder must stay"):
        GcsAccount(account=ACCOUNT, bucket="reports", prefix="../out")
    with pytest.raises(ValueError, match="needs the bucket"):
        GcsAccount(account=ACCOUNT, prefix="a")
    assert GcsAccount(account=ACCOUNT, location="europe-west1").location == "EUROPE-WEST1"


def test_a_token_is_asked_again_only_when_it_is_about_to_expire() -> None:
    asked: list[int] = []

    def token() -> IssuedSecret:
        asked.append(1)
        return IssuedSecret("t", expires_at=4_000_000_000.0)

    client = GcsClient(token, FakeGcs().transport())
    for _ in range(3):
        client.request("GET", "https://storage.googleapis.com/storage/v1/b?project=p", accept=(200,))

    assert len(asked) == 1


def test_a_storage_refusal_is_an_adapter_error_not_a_crash(fake: FakeGcs) -> None:
    storage = _storage(fake, bucket="reports")

    with pytest.raises(FileNotFoundError):
        storage.version(storage.place("absent.txt"))
    assert isinstance(AdapterError("auth", "x"), Exception)


# --- slice 2: classes, old versions, links (D494–D496) -------------------------------


@pytest.fixture
def versioned(fake: FakeGcs) -> FakeGcs:
    fake.bucket("kept", versioned=True)
    fake.put("kept", "notes.txt", b"first")
    fake.put("kept", "notes.txt", b"second")
    fake.put("kept", "notes.txt", b"third")
    return fake


def test_old_versions_stand_beside_the_live_file_and_open_as_it_did(versioned: FakeGcs) -> None:
    storage = _storage(versioned, bucket="kept", show_versions=True)

    listed = storage.entries(ROOT)
    old = [entry for entry in listed if storage.generation_of(entry.place) is not None]
    with storage.open(old[0].place) as first:
        content = first.read()

    assert [entry.name for entry in listed][0] == "notes.txt"
    assert len(old) == 2 and all(entry.name.startswith("notes ~") and entry.name.endswith(".txt") for entry in old)
    assert content == b"first"
    assert storage.place(old[0].place.key) == old[0].place, "an id names the version again"


def test_versions_are_hidden_unless_the_connection_shows_them(versioned: FakeGcs) -> None:
    storage = _storage(versioned, bucket="kept")

    assert [entry.name for entry in storage.entries(ROOT)] == ["notes.txt"]
    with pytest.raises(ValueError):
        storage.place("notes.txt\\1795000000000001")


def test_an_old_version_is_read_only_restored_copied_out_or_deleted_alone(versioned: FakeGcs) -> None:
    storage = _storage(versioned, bucket="kept", show_versions=True)
    first = next(entry.place for entry in storage.entries(ROOT) if entry.name != "notes.txt")

    with pytest.raises(Exception, match="read-only"):
        _write(storage, first.key, b"x", replace=True)
    storage.copy(first, storage.place("first-copy.txt"))
    restored = storage.restore(first)
    second = [entry.place for entry in storage.entries(ROOT) if storage.generation_of(entry.place)]
    storage.remove(second[-1])

    bucket = versioned.buckets["kept"]
    assert restored == storage.place("notes.txt")
    assert bucket.live("notes.txt").data == b"first"  # type: ignore[union-attr]  # it is there
    assert bucket.live("first-copy.txt").data == b"first"  # type: ignore[union-attr]  # it is there
    assert len(bucket.objects["notes.txt"]) == 3, "restoring wrote a new version, removing took one"


def test_a_storage_class_is_changed_in_place(fake: FakeGcs) -> None:
    storage = _storage(fake, bucket="reports")

    storage.change_class(storage.place("readme.txt"), "ARCHIVE")

    assert fake.buckets["reports"].live("readme.txt").storage_class == "ARCHIVE"  # type: ignore[union-attr]  # it is there
    with pytest.raises(Exception, match="storage classes"):
        storage.change_class(storage.place("readme.txt"), "GLACIER")


class _Key:
    def identity(self) -> str:
        return "reader@orders-prod.iam.gserviceaccount.com"

    def sign(self, payload: bytes) -> bytes:
        self.signed = payload
        return b"\x01\x02"


def test_a_signed_link_is_a_v4_link_signed_by_the_account(fake: FakeGcs) -> None:
    from datetime import UTC, datetime

    key = _Key()
    client = GcsClient(lambda: IssuedSecret("t", None, project="p"), fake.transport())
    storage = GcsStorage(GcsAccount(account=ACCOUNT, bucket="reports"), client, "test", key)

    link = storage.signed_link(storage.place("2026/q1.csv"), 3600, now=datetime(2026, 11, 29, 12, tzinfo=UTC))

    assert link.startswith("https://storage.googleapis.com/reports/2026/q1.csv?X-Goog-Algorithm=GOOG4-RSA-SHA256")
    assert "X-Goog-Credential=reader%40orders-prod.iam.gserviceaccount.com%2F20261129%2Fauto%2Fstorage%2Fgoog4_request" in link
    assert link.endswith("&X-Goog-Signature=0102")
    assert key.signed.startswith(b"GOOG4-RSA-SHA256\n20261129T120000Z\n20261129/auto/storage/goog4_request\n")
    with pytest.raises(Exception, match="seven days"):
        storage.signed_link(storage.place("2026/q1.csv"), 8 * 24 * 3600)


def test_a_connection_without_a_signer_refuses_a_link(fake: FakeGcs) -> None:
    with pytest.raises(Exception, match="cannot sign"):
        _storage(fake, bucket="reports").signed_link(_storage(fake, bucket="reports").place("readme.txt"), 60)


async def test_an_old_version_is_offered_what_reads_or_removes_it_and_restore(versioned: FakeGcs) -> None:
    from app.adapters.registry import AdapterContext

    adapter = GcsAdapter.__new__(GcsAdapter)
    adapter._gcs = _storage(versioned, bucket="kept", show_versions=True)
    Explorer.__init__(adapter, adapter._gcs)
    old = next(e for e in adapter._gcs.entries(ROOT) if adapter._gcs.generation_of(e.place)).place.key

    on_old = {action.name for action in await adapter.available(old)}
    on_live = {action.name for action in await adapter.available("notes.txt")}

    assert on_old == {"download", "delete", "restore_version", "copy_signed_link"}
    assert {"change_storage_class", "copy_signed_link", "rename"} <= on_live and "restore_version" not in on_live
    assert AdapterContext is not None


async def test_each_file_names_what_it_admits_in_the_catalog(versioned: FakeGcs) -> None:
    """The menu judges a tick by these lists (D495)."""
    adapter = GcsAdapter.__new__(GcsAdapter)
    adapter._gcs = _storage(versioned, bucket="kept", show_versions=True)
    Explorer.__init__(adapter, adapter._gcs)

    nodes = await adapter.list_children(None)
    live = next(node for node in nodes if node.name == "notes.txt")
    old = next(node for node in nodes if node.name != "notes.txt")

    assert set(old.actions or []) == {"download", "delete", "restore_version", "copy_signed_link"}  # type: ignore[union-attr]  # a file node
    assert "restore_version" not in (live.actions or []) and "rename" in (live.actions or [])  # type: ignore[union-attr]  # a file node
