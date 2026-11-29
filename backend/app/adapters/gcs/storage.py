"""A Google Cloud Storage bucket's objects as a storage for the explorer (D493).

As S3's (D379): a node id is a path below the root, judged by the one
containment rule; a name no such id could name again is left out of a
listing. A folder is a common prefix, or the `name/` marker Google's console
makes for an empty one. Unlike S3's, every write carries a generation
precondition, which Google applies, so claiming a name and replacing a
version race with nothing.

Synchronous, as a storage is (D151): every request is made from the worker
thread that asked.
"""

import hashlib
import io
import posixpath
import uuid
from collections.abc import Iterator
from contextlib import contextmanager
from datetime import UTC, datetime
from pathlib import Path, PurePosixPath
from typing import Any, BinaryIO, Protocol
from urllib.parse import quote

from app.adapters.actions import ActionRefused
from app.adapters.explorer.copies import TooLargeToCopy, copies
from app.adapters.explorer.storage import (
    REMOTE_SEARCH,
    ROOT,
    Entry,
    Incoming,
    PathPlaces,
    Place,
    VersionChanged,
    is_plain_name,
)
from app.adapters.gcs.client import (
    GcsClient,
    PreconditionFailed,
    bucket_url,
    object_url,
)
from app.adapters.gcs.options import BUCKET, GcsOptions
from app.adapters.gcs.uploads import CHUNK_BYTES, Upload
from app.adapters.protocol import AdapterError, ConnectionCheckResult
from app.core.translation import say

# A ranged GET costs a round trip, as on S3.
READ_BUFFER = 256 * 1024
# What one action may touch, object by object (D380's ceiling).
MAX_OBJECTS = 10_000
# What a listing asks for of each object, and nothing else.
_OBJECT_FIELDS = "name,size,updated,timeCreated,storageClass,generation"
_LIST_FIELDS = f"items({_OBJECT_FIELDS},timeDeleted),prefixes,nextPageToken"
# A storage class as Google spells it, and the four it offers.
STORAGE_CLASSES = ("STANDARD", "NEARLINE", "COLDLINE", "ARCHIVE")
# What separates an object's path from a generation in the id of an old
# version (D495): no name segment may hold it, so `a~1.txt` stays a name.
VERSION_MARK = "\\"
# The longest a signed link lives: Google's own ceiling for V4 (D496).
LONGEST_LINK_SECONDS = 7 * 24 * 3600
ADDRESS_HOST = "storage.googleapis.com"



class Signer(Protocol):
    """The account's key as far as a link needs it, kept in the Google
    provider: whose it is, and a signature of a payload (D496)."""

    def identity(self) -> str: ...

    def sign(self, payload: bytes) -> bytes: ...


class GcsStorage(PathPlaces):
    search_limits = REMOTE_SEARCH

    def __init__(
        self, options: GcsOptions, client: GcsClient, owner: str, signer: Signer | None = None
    ) -> None:
        self._options = options
        self._client = client
        self._signer = signer
        # Whose copies these are: the account and where it stands (D152).
        self._owner = f"gcs:{owner}"

    # --- where a node is ---------------------------------------------------------

    def place(self, node_id: str | None) -> Place:
        if node_id is not None and VERSION_MARK in node_id:
            base, _, generation = node_id.rpartition(VERSION_MARK)
            if not (self._options.show_versions and generation.isdigit()):
                raise ValueError(say("Path outside the connector root: {node_id}", node_id=node_id))
            found = self.place(base)
            if found == ROOT or self.is_bucket(found):
                raise ValueError(say("Path outside the connector root: {node_id}", node_id=node_id))
            return _version_place(found, generation)
        path = self.relative_path(node_id)
        if self._options.bucket == "" and path.parts and BUCKET.fullmatch(path.parts[0]) is None:
            raise ValueError(say("Path outside the connector root: {node_id}", node_id=node_id))
        return self.place_at(path)

    def unlinked_place(self, node_id: str) -> Place:
        return self.place(node_id)

    def _address(self, place: Place) -> tuple[str | None, str]:
        parts = PurePosixPath(place.key.partition(VERSION_MARK)[0]).parts
        if self._options.bucket == "":
            if not parts:
                return None, ""
            return parts[0], "/".join(parts[1:])
        prefix = tuple(part for part in self._options.prefix.split("/") if part)
        return self._options.bucket, "/".join((*prefix, *parts))

    def holds_buckets(self, place: Place) -> bool:
        return self._options.bucket == "" and place == ROOT

    def is_bucket(self, place: Place) -> bool:
        return self._options.bucket == "" and len(self.path_at(place).parts) == 1

    @staticmethod
    def generation_of(place: Place) -> str | None:
        """The generation an old version's place names, or None for the live object."""
        _, mark, generation = place.key.partition(VERSION_MARK)
        return generation if mark else None

    def _project(self) -> str:
        project = self._options.project or self._client.project or ""
        if project == "":
            raise AdapterError(
                "config", say("Name the project: this account's key names none")
            )
        return project

    # --- asking the store ---------------------------------------------------------

    def check(self) -> ConnectionCheckResult:
        try:
            if self._options.bucket == "":
                self._client.request(
                    "GET", bucket_url(), params={"project": self._project(), "maxResults": "1"}
                )
            else:
                self._client.request("GET", bucket_url(self._options.bucket), params={"fields": "name"})
        except FileNotFoundError:
            return ConnectionCheckResult(
                ok=False, message=say("There is no such bucket in this store"), error_kind="config"
            )
        except AdapterError as failure:
            return ConnectionCheckResult(ok=False, message=failure.message, error_kind=failure.error_kind)
        return ConnectionCheckResult(ok=True, message=say("Connection successful"))

    def _object(self, bucket: str, name: str, generation: str | None = None) -> dict[str, Any] | None:
        params = {"fields": _OBJECT_FIELDS}
        if generation is not None:
            params["generation"] = generation
        try:
            answer = self._client.request("GET", object_url(bucket, name), params=params)
        except FileNotFoundError:
            return None
        found: dict[str, Any] = answer.json()
        return found

    def _bucket(self, name: str) -> dict[str, Any] | None:
        try:
            answer = self._client.request(
                "GET", bucket_url(name), params={"fields": "name,timeCreated,storageClass,versioning"}
            )
        except FileNotFoundError:
            return None
        found: dict[str, Any] = answer.json()
        return found

    # --- what is there -------------------------------------------------------------

    def entry(self, place: Place) -> Entry | None:
        if place == ROOT:
            return _folder(ROOT)
        bucket, name = self._address(place)
        assert bucket is not None
        if self.is_bucket(place):
            found = self._bucket(bucket)
            return None if found is None else _bucket_entry(place, found)
        generation = self.generation_of(place)
        item = self._object(bucket, name, generation)
        if item is not None:
            return _file(place, item)
        if generation is not None:
            return None
        page = self._page(bucket, f"{name}/", delimiter="", max_results="1")
        if page.get("items") or page.get("prefixes"):
            return _folder(place)
        return None

    def entries(self, place: Place) -> list[Entry]:
        bucket, name = self._address(place)
        if bucket is None:
            return [
                _bucket_entry(self.child(ROOT, found["name"]), found)
                for found in self._buckets()
                if BUCKET.fullmatch(str(found.get("name", ""))) and is_plain_name(found["name"])
            ]
        prefix = f"{name}/" if name else ""
        files: dict[str, Entry] = {}
        folders: dict[str, Entry] = {}
        old: list[Entry] = []
        versions = self._options.show_versions
        for page in self._pages(bucket, prefix, delimiter="/", versions=versions):
            for common in page.get("prefixes", []):
                child = str(common)[len(prefix) : -1]
                if is_plain_name(child):
                    folders[child] = _folder(self.child(place, child))
            for item in page.get("items", []):
                child = str(item.get("name", ""))[len(prefix) :]
                if child == "" or not is_plain_name(child):
                    continue
                if "timeDeleted" in item:
                    generation = str(item.get("generation", ""))
                    old.append(_file(_version_place(self.child(place, child), generation), item))
                    continue
                files[child] = _file(self.child(place, child), item)
        if not files and not folders and place != ROOT and not self.is_bucket(place):
            if self.entry(place) is None:
                raise FileNotFoundError(place.key)
        folders = {child: found for child, found in folders.items() if child not in files}
        return [*folders.values(), *files.values(), *old]

    def _buckets(self) -> Iterator[dict[str, Any]]:
        token = ""
        while True:
            params = {"project": self._project(), "fields": "items(name,timeCreated,storageClass),nextPageToken"}
            if token:
                params["pageToken"] = token
            answer = self._client.request("GET", bucket_url(), params=params).json()
            yield from answer.get("items", [])
            token = str(answer.get("nextPageToken") or "")
            if not token:
                return

    def _page(
        self,
        bucket: str,
        prefix: str,
        *,
        delimiter: str,
        max_results: str = "",
        token: str = "",
        versions: bool = False,
    ) -> dict[str, Any]:
        params = {"prefix": prefix, "fields": _LIST_FIELDS}
        if versions:
            params["versions"] = "true"
        if delimiter:
            params["delimiter"] = delimiter
        if max_results:
            params["maxResults"] = max_results
        if token:
            params["pageToken"] = token
        answer: dict[str, Any] = self._client.request(
            "GET", object_url(bucket, ""), params=params
        ).json()
        return answer

    def _pages(
        self, bucket: str, prefix: str, *, delimiter: str = "", versions: bool = False
    ) -> Iterator[dict[str, Any]]:
        token = ""
        while True:
            page = self._page(bucket, prefix, delimiter=delimiter, token=token, versions=versions)
            yield page
            token = str(page.get("nextPageToken") or "")
            if not token:
                return

    def has_entries(self, place: Place) -> bool:
        # Claimed rather than asked, as S3's: asking is a request per folder.
        return True

    def version(self, place: Place) -> str:
        bucket, name = self._address(place)
        if bucket is None or name == "":
            raise FileNotFoundError(place.key)
        item = self._object(bucket, name, self.generation_of(place))
        if item is None:
            raise FileNotFoundError(place.key)
        return str(item.get("generation", ""))

    # --- reading -------------------------------------------------------------------

    def open(self, place: Place) -> BinaryIO:
        bucket, name = self._address(place)
        if bucket is None or name == "":
            raise FileNotFoundError(place.key)
        item = self._object(bucket, name, self.generation_of(place))
        if item is None:
            raise FileNotFoundError(place.key)
        raw = _ObjectReader(self, bucket, name, str(item.get("generation", "")), int(item.get("size", 0)))
        return io.BufferedReader(raw, buffer_size=READ_BUFFER)

    def _range(self, bucket: str, name: str, generation: str, start: int, end: int) -> bytes:
        params = {"alt": "media"}
        if generation:
            # The version opened, so a reader never mixes two of them.
            params["generation"] = generation
        answer = self._client.request(
            "GET",
            object_url(bucket, name),
            params=params,
            headers={"Range": f"bytes={start}-{end}"},
            accept=(200, 206),
        )
        return answer.content

    @contextmanager
    def local_file(self, place: Place) -> Iterator[Path]:
        found = self.entry(place)
        if found is None or found.is_directory:
            with copies().scratch(self._owner) as folder:
                stand_in = folder / (place.name or "root")
                if found is not None:
                    stand_in.mkdir()
                yield stand_in
            return
        bucket, name = self._address(place)
        assert bucket is not None
        version = self.version(place)

        def fetch(target: Path) -> None:
            self._fetched(place, target)

        with copies().held(self._owner, place.key, place.name, version, found.size_bytes, fetch) as path:
            yield path

    def local_root(self) -> Path:
        return copies().folder_of(self._owner)

    @contextmanager
    def local_tree(self, place: Place) -> Iterator[Path]:
        found = self.entry(place)
        with copies().scratch(self._owner) as folder:
            target = folder / (place.name or "root")
            if found is not None and not found.is_directory:
                if found.size_bytes > copies().largest_bytes:
                    raise TooLargeToCopy(place.name)
                bucket, name = self._address(place)
                assert bucket is not None
                self._download(bucket, name, target)
            elif found is not None:
                target.mkdir()
                for bucket, name, relative in self._below(place):
                    destination = target.joinpath(*relative.parts)
                    destination.parent.mkdir(parents=True, exist_ok=True)
                    if name.endswith("/"):
                        destination.mkdir(exist_ok=True)
                        continue
                    self._download(bucket, name, destination)
            yield target

    def _download(self, bucket: str, name: str, target: Path) -> None:
        self._fetched(self._place_of(bucket, name), target)

    def _fetched(self, place: Place, target: Path) -> None:
        with self.open(place) as source, target.open("wb") as sink:
            while chunk := source.read(CHUNK_BYTES):
                sink.write(chunk)

    def _place_of(self, bucket: str, name: str) -> Place:
        """The place an object of this storage is at, for reading it."""
        if self._options.bucket == "":
            return self.place_at(PurePosixPath(bucket, *name.split("/")))
        prefix = self._options.prefix
        relative = name[len(prefix) + 1 :] if prefix else name
        return self.place_at(PurePosixPath(*relative.split("/")))

    def _below(self, place: Place) -> Iterator[tuple[str, str, PurePosixPath]]:
        bucket, name = self._address(place)
        buckets = [entry.name for entry in self.entries(ROOT)] if bucket is None else [bucket]
        total = 0
        for each in buckets:
            prefix = f"{name}/" if bucket is not None and name else ""
            for page in self._pages(each, prefix):
                for item in page.get("items", []):
                    found = str(item.get("name", ""))
                    rest = found[len(prefix) :]
                    parts = rest.removesuffix("/").split("/")
                    if rest == "" or not all(is_plain_name(part) for part in parts):
                        continue
                    total += int(item.get("size", 0))
                    if total > copies().largest_bytes:
                        raise TooLargeToCopy(place.name or say("What came out"))
                    relative = PurePosixPath(*parts)
                    if bucket is None:
                        relative = PurePosixPath(each, relative)
                    yield each, found, relative

    # --- writing (D493) ------------------------------------------------------------

    @contextmanager
    def staged(self, near: Place, *, prefix: str = ".dataplayer-") -> Iterator[Path]:
        with copies().scratch(self._owner) as folder:
            staged = folder / f"{prefix}{uuid.uuid4().hex}"
            staged.touch()
            yield staged

    def publish(
        self,
        staged: Path,
        place: Place,
        *,
        replace: bool = False,
        expected_version: str | None = None,
    ) -> None:
        bucket, name = self._writable(place)
        upload = Upload(self._client, bucket, name)
        try:
            upload.condition(self._condition(place, replace, expected_version))
            with staged.open("rb") as source:
                while chunk := source.read(CHUNK_BYTES):
                    upload.write(chunk)
            self._finished(upload, place, replace=replace)
        except BaseException:
            upload.abort()
            raise
        self._forget(place)

    @contextmanager
    def incoming(self, near: Place, *, prefix: str = ".dataplayer-") -> Iterator[Incoming]:
        """Sent to the object it is going to as it arrives (D168), claiming
        the name from the first chunk."""
        bucket, name = self._writable(near)
        arriving = _Arriving(self, near, Upload(self._client, bucket, name))
        try:
            yield arriving
        finally:
            arriving.discard()

    @contextmanager
    def filled(self, place: Place) -> Iterator[Path]:
        with copies().scratch(self._owner) as folder:
            yield folder
            files = [path for path in folder.rglob("*") if path.is_file()]
            if sum(path.stat().st_size for path in files) > copies().largest_bytes:
                raise TooLargeToCopy(place.name or say("What came out"))
            for path in sorted(folder.rglob("*")):
                target = place
                for part in path.relative_to(folder).parts:
                    target = self.child(target, part)
                if path.is_dir():
                    if not any(path.iterdir()):
                        self._marker(target)
                    continue
                with self.staged(target) as staged:
                    staged.write_bytes(path.read_bytes())
                    self.publish(staged, target, replace=True)

    def make_directory(self, place: Place) -> None:
        if self.is_bucket(place):
            self._make_bucket(place.name)
            return
        if self.entry(place) is not None:
            raise FileExistsError(place.key)
        self._marker(place, claim=True)

    def make_file(self, place: Place) -> None:
        bucket, name = self._writable(place)
        if self._is_folder(place):
            raise FileExistsError(place.key)
        upload = Upload(self._client, bucket, name)
        upload.condition(_CLAIM)
        try:
            upload.finish()
        except PreconditionFailed:
            raise FileExistsError(place.key) from None
        self._forget(place)

    def rename(self, place: Place, to: Place) -> None:
        """A rewrite on the server and the original removed: not atomic, as
        on S3 (D380). A bucket moved into a folder is emptied into it and
        deleted (D381)."""
        self._refuse_into_bucket(to)
        if self.entry(to) is not None:
            raise FileExistsError(to.key)
        bucket = self.is_bucket(place)
        if bucket:
            self._refuse_kept_versions(place.name)
        if self.generation_of(place) is not None:
            raise ActionRefused(
                "not_applicable",
                say("An old version is read-only; restore it or copy it elsewhere"),
            )
        moved = self._copied(place, to)
        self._deleted(moved)
        if bucket:
            self._client.request("DELETE", bucket_url(place.name), accept=(204,))
        self._forget(place)

    def copy(self, place: Place, to: Place) -> None:
        self._refuse_into_bucket(to)
        if self.entry(to) is not None:
            raise FileExistsError(to.key)
        self._copied(place, to)

    def remove(self, place: Place) -> None:
        if place == ROOT:
            raise PermissionError(place.key)
        if self.is_bucket(place):
            self._remove_bucket(place)
            return
        found = self.entry(place)
        if found is None:
            raise FileNotFoundError(place.key)
        generation = self.generation_of(place)
        if generation is not None:
            bucket, name = self._address(place)
            assert bucket is not None
            self._client.request(
                "DELETE", object_url(bucket, name), params={"generation": generation}, accept=(204,)
            )
            return
        bucket, name = self._writable(place)
        if found.is_directory:
            self._deleted([(bucket, item) for item in self._names(bucket, f"{name}/", place)])
        else:
            self._deleted([(bucket, name)])
        self._forget(place)

    def remove_empty(self, place: Place) -> None:
        bucket, name = self._address(place)
        if bucket is None:
            raise PermissionError(place.key)
        if self.is_bucket(place):
            try:
                self._client.request("DELETE", bucket_url(bucket), accept=(204,))
            except (AdapterError, FileExistsError):
                raise OSError(place.key) from None
            return
        marker = f"{name}/"
        page = self._page(bucket, marker, delimiter="", max_results="2")
        if any(str(item.get("name", "")) != marker for item in page.get("items", [])):
            raise OSError(place.key)
        self._deleted([(bucket, marker)])
        self._forget(place)

    # --- what writing is made of ---------------------------------------------------

    def _writable(self, place: Place) -> tuple[str, str]:
        if self.generation_of(place) is not None:
            raise ActionRefused(
                "not_applicable",
                say("An old version is read-only; restore it or copy it elsewhere"),
            )
        bucket, name = self._address(place)
        if bucket is None or name == "" or self.is_bucket(place):
            raise ActionRefused("not_applicable", say("Only buckets are kept at the root of the store"))
        return bucket, name

    def _condition(self, place: Place, replace: bool, expected: str | None) -> dict[str, str]:
        if not replace:
            if self._is_folder(place):
                raise FileExistsError(place.key)
            return dict(_CLAIM)
        if expected is not None:
            return {"ifGenerationMatch": expected}
        return {}

    def _finished(self, upload: Upload, place: Place, *, replace: bool) -> None:
        try:
            upload.finish()
        except PreconditionFailed:
            if replace:
                raise VersionChanged from None
            raise FileExistsError(place.key) from None

    def _is_folder(self, place: Place) -> bool:
        found = self.entry(place)
        return found is not None and found.is_directory

    def _marker(self, place: Place, *, claim: bool = False) -> None:
        bucket, name = self._writable(place)
        upload = Upload(self._client, bucket, f"{name}/")
        upload.condition(_CLAIM if claim else {})
        try:
            upload.finish()
        except PreconditionFailed:
            raise FileExistsError(place.key) from None

    def _names(self, bucket: str, prefix: str, place: Place) -> list[str]:
        found: list[str] = []
        for page in self._pages(bucket, prefix):
            for item in page.get("items", []):
                found.append(str(item.get("name", "")))
                if len(found) > MAX_OBJECTS:
                    raise ActionRefused(
                        "too_large",
                        say(
                            "{name} holds more than {count} objects; this store "
                            "changes them one by one, so it is refused",
                            name=place.name,
                            count=MAX_OBJECTS,
                        ),
                    )
        return found

    def _copied(self, place: Place, to: Place) -> list[tuple[str, str]]:
        found = self.entry(place)
        if found is None:
            raise FileNotFoundError(place.key)
        generation = self.generation_of(place)
        if generation is not None:
            # An old version copied out is a new object of that content.
            source_bucket, source_name = self._address(place)
            assert source_bucket is not None
            target_bucket, target_name = self._writable(to)
            self._rewrite(
                source_bucket, source_name, target_bucket, target_name,
                claim=True, source_generation=generation,
            )
            return []
        bucket, name = (place.name, "") if self.is_bucket(place) else self._writable(place)
        target_bucket, target_name = self._writable(to)
        if not found.is_directory:
            self._rewrite(bucket, name, target_bucket, target_name, claim=True)
            return [(bucket, name)]
        below = f"{name}/" if name else ""
        names = self._names(bucket, below, place)
        for source in names:
            self._rewrite(bucket, source, target_bucket, f"{target_name}/{source[len(below):]}", claim=True)
        if not names:
            self._marker(to)
        return [(bucket, source) for source in names]

    def _rewrite(
        self,
        bucket: str,
        name: str,
        to_bucket: str,
        to_name: str,
        *,
        claim: bool,
        body: dict[str, Any] | None = None,
        conditions: dict[str, str] | None = None,
        source_generation: str | None = None,
    ) -> None:
        """A copy on the server, repeated while Google hands back a token:
        a large object or one moving between locations takes several calls."""
        params = dict(_CLAIM if claim else (conditions or {}))
        if source_generation is not None:
            params["sourceGeneration"] = source_generation
        url = f"{object_url(bucket, name)}/rewriteTo/b/{object_url(to_bucket, to_name).split('/b/', 1)[1]}"
        while True:
            try:
                answer = self._client.request("POST", url, params=params, json=body or {}).json()
            except PreconditionFailed:
                if claim:
                    raise FileExistsError(to_name) from None
                raise VersionChanged from None
            if answer.get("done"):
                return
            params["rewriteToken"] = str(answer.get("rewriteToken", ""))

    def _deleted(self, names: list[tuple[str, str]]) -> None:
        for bucket, name in names:
            try:
                self._client.request("DELETE", object_url(bucket, name), accept=(204,))
            except FileNotFoundError:
                continue

    def _refuse_into_bucket(self, to: Place) -> None:
        if self.is_bucket(to):
            raise ActionRefused(
                "not_applicable", say("A bucket cannot be renamed, nor made by a copy or a move")
            )

    # --- versions, classes and links (D494–D496) --------------------------------------

    def restore(self, place: Place) -> Place:
        """An old version put back as the live object, under the live
        generation it found, so a write in between is not overwritten."""
        generation = self.generation_of(place)
        bucket, name = self._address(place)
        if generation is None or bucket is None:
            raise ActionRefused("not_applicable", say("Only an old version can be restored"))
        live = self._object(bucket, name)
        expected = "0" if live is None else str(live.get("generation", ""))
        self._rewrite(
            bucket, name, bucket, name,
            claim=False, conditions={"ifGenerationMatch": expected}, source_generation=generation,
        )
        restored = self.place(place.key.partition(VERSION_MARK)[0])
        self._forget(restored)
        return restored

    def change_class(self, place: Place, storage_class: str) -> None:
        """Rewritten in place with another class, under its own generation."""
        if storage_class not in STORAGE_CLASSES:
            raise ActionRefused("not_applicable", say("Choose one of the storage classes"))
        bucket, name = self._writable(place)
        live = self._object(bucket, name)
        if live is None:
            raise FileNotFoundError(place.key)
        if live.get("storageClass") == storage_class:
            return
        self._rewrite(
            bucket, name, bucket, name,
            claim=False,
            body={"storageClass": storage_class},
            conditions={"ifGenerationMatch": str(live.get("generation", ""))},
        )

    def signed_link(self, place: Place, seconds: int, now: datetime | None = None) -> str:
        """A V4 link that reads this object without signing in, signed by the
        account's key through the Google provider (D496)."""
        if self._signer is None:
            raise ActionRefused("not_applicable", say("This connection cannot sign links"))
        if not 1 <= seconds <= LONGEST_LINK_SECONDS:
            raise ActionRefused("not_applicable", say("A signed link lives at most seven days"))
        bucket, name = self._address(place)
        generation = self.generation_of(place)
        if bucket is None or name == "" or self.entry(place) is None:
            raise FileNotFoundError(place.key)
        moment = now or datetime.now(UTC)
        stamp, day = moment.strftime("%Y%m%dT%H%M%SZ"), moment.strftime("%Y%m%d")
        scope = f"{day}/auto/storage/goog4_request"
        path = f"/{bucket}/{quote(name, safe='/~')}"
        email = self._signer.identity()
        query = {
            "X-Goog-Algorithm": "GOOG4-RSA-SHA256",
            "X-Goog-Credential": f"{email}/{scope}",
            "X-Goog-Date": stamp,
            "X-Goog-Expires": str(seconds),
            "X-Goog-SignedHeaders": "host",
        }
        if generation is not None:
            query["generation"] = generation
        canonical_query = "&".join(
            f"{quote(key, safe='~')}={quote(value, safe='~')}" for key, value in sorted(query.items())
        )
        canonical = "\n".join(
            ["GET", path, canonical_query, f"host:{ADDRESS_HOST}", "", "host", "UNSIGNED-PAYLOAD"]
        )
        to_sign = "\n".join(
            ["GOOG4-RSA-SHA256", stamp, scope, hashlib.sha256(canonical.encode()).hexdigest()]
        )
        signature = self._signer.sign(to_sign.encode())
        return f"https://{ADDRESS_HOST}{path}?{canonical_query}&X-Goog-Signature={signature.hex()}"

    # --- buckets (D381) ---------------------------------------------------------------

    def _make_bucket(self, name: str) -> None:
        if not _new_bucket_name(name):
            raise ActionRefused(
                "not_applicable",
                say(
                    "A bucket's name is 3 to 63 lowercase letters, digits, dots "
                    "and hyphens, beginning and ending with a letter or a digit"
                ),
            )
        self._client.request(
            "POST",
            bucket_url(),
            params={"project": self._project()},
            json={"name": name, "location": self._options.location, "storageClass": "STANDARD"},
        )

    def _remove_bucket(self, place: Place) -> None:
        bucket = place.name
        self._refuse_kept_versions(bucket)
        self._deleted([(bucket, name) for name in self._names(bucket, "", place)])
        self._client.request("DELETE", bucket_url(bucket), accept=(204,))
        self._forget(place)

    def _refuse_kept_versions(self, bucket: str) -> None:
        found = self._bucket(bucket) or {}
        if not (found.get("versioning") or {}).get("enabled"):
            return
        page = self._client.request(
            "GET",
            object_url(bucket, ""),
            params={"versions": "true", "maxResults": "1", "fields": "items(name)"},
        ).json()
        if page.get("items"):
            raise ActionRefused(
                "not_applicable",
                say(
                    "{name} keeps old versions of its objects; empty it with "
                    "a lifecycle rule, then delete it",
                    name=bucket,
                ),
            )

    def _forget(self, place: Place) -> None:
        copies().forget(
            self._owner,
            lambda key: self.contains(place, Place(key=key, name=posixpath.basename(key))),
        )


# What claims a name: a generation of 0 is "no live object of this name".
_CLAIM = {"ifGenerationMatch": "0"}


class _Arriving:
    """A file on its way into the store, sent as it arrives."""

    def __init__(self, storage: GcsStorage, near: Place, upload: Upload) -> None:
        self._storage = storage
        self._near = near
        self._upload = upload
        self._published = False

    def write(self, data: bytes) -> None:
        self._upload.write(data)

    def publish(self, place: Place, *, replace: bool = False) -> None:
        storage = self._storage
        if self._upload.started:
            # A resumable session took its precondition when it opened, before
            # anyone said whether this may replace: asked first instead.
            if not replace and storage.entry(place) is not None:
                raise FileExistsError(place.key)
        else:
            self._upload.condition({} if replace else _CLAIM)
        if place == self._near:
            storage._finished(self._upload, place, replace=replace)
        else:
            storage._finished(self._upload, self._near, replace=True)
            bucket, name = storage._writable(self._near)
            to_bucket, to_name = storage._writable(place)
            try:
                storage._rewrite(bucket, name, to_bucket, to_name, claim=not replace)
            finally:
                storage._deleted([(bucket, name)])
        self._published = True
        storage._forget(place)

    def discard(self) -> None:
        if not self._published:
            self._upload.abort()


class _ObjectReader(io.RawIOBase):
    """One generation of an object read by ranged GETs, at any offset."""

    def __init__(self, storage: GcsStorage, bucket: str, name: str, generation: str, size: int) -> None:
        super().__init__()
        self._storage = storage
        self._bucket = bucket
        self._name = name
        self._generation = generation
        self._size = size
        self._position = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def readinto(self, buffer: memoryview) -> int:  # type: ignore[override]  # io's own signature takes a writable buffer
        if self._position >= self._size or len(buffer) == 0:
            return 0
        end = min(self._position + len(buffer), self._size) - 1
        data = self._storage._range(self._bucket, self._name, self._generation, self._position, end)
        buffer[: len(data)] = data
        self._position += len(data)
        return len(data)

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        base = {io.SEEK_SET: 0, io.SEEK_CUR: self._position, io.SEEK_END: self._size}[whence]
        self._position = max(0, base + offset)
        return self._position

    def tell(self) -> int:
        return self._position


def _moment(value: object) -> datetime | None:
    if not isinstance(value, str) or value == "":
        return None
    return datetime.fromisoformat(value.replace("Z", "+00:00"))


def _file(place: Place, item: dict[str, Any]) -> Entry:
    return Entry(
        place=place,
        is_directory=False,
        size_bytes=int(item.get("size", 0)),
        modified_at=_moment(item.get("updated")),
        created_at=_moment(item.get("timeCreated")),
        storage_class=_class_or_none(item.get("storageClass")),
    )


def _bucket_entry(place: Place, found: dict[str, Any]) -> Entry:
    return Entry(
        place=place,
        is_directory=True,
        size_bytes=0,
        modified_at=None,
        created_at=_moment(found.get("timeCreated")),
        storage_class=_class_or_none(found.get("storageClass")),
    )


def _class_or_none(value: object) -> str | None:
    return value if isinstance(value, str) and value in _ALL_CLASSES else None


# Every class an object may carry, the older ones a bucket may still name.
_ALL_CLASSES = (*STORAGE_CLASSES, "MULTI_REGIONAL", "REGIONAL", "DURABLE_REDUCED_AVAILABILITY")


def _version_place(live: Place, generation: str) -> Place:
    """An old version beside the live object: its name keeps the suffix, so it
    opens as what it is, and says when it was written (D495)."""
    stem, dot, suffix = live.name.rpartition(".")
    if not dot or not stem:
        stem, suffix = live.name, ""
    # To the millisecond: two versions written within one second are two names.
    moment = datetime.fromtimestamp(int(generation) / 1_000_000, UTC)
    written = f"{moment:%Y-%m-%d %H.%M.%S},{moment.microsecond // 1000:03d}"
    name = f"{stem} ~{written}" + (f".{suffix}" if suffix else "")
    return Place(key=f"{live.key}{VERSION_MARK}{generation}", name=name)


def _folder(place: Place) -> Entry:
    return Entry(place=place, is_directory=True, size_bytes=0, modified_at=None)


def _new_bucket_name(name: str) -> bool:
    return (
        3 <= len(name) <= 63
        and all(char in "abcdefghijklmnopqrstuvwxyz0123456789.-_" for char in name)
        and name[0].isalnum()
        and name[-1].isalnum()
        and ".." not in name
        and not name.startswith("goog")
        and not all(part.isdigit() for part in name.split("."))
    )
