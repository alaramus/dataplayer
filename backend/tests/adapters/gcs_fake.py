"""Google Cloud Storage's JSON API in this process, as far as the storage asks.

Answers as Google did when probed on 2026-11-29: generation preconditions with
412, `ifGenerationMatch=0` for "no live object", 308 between resumable chunks,
206 for a range, noncurrent generations kept in a versioned bucket.
"""

import itertools
import json
import re
from dataclasses import dataclass, field
from datetime import UTC, datetime
from urllib.parse import parse_qs, unquote, urlsplit

import httpx

_clock = itertools.count(1_795_000_000_000_000)


@dataclass
class Version:
    data: bytes
    generation: int
    storage_class: str = "STANDARD"
    deleted: bool = False


@dataclass
class Bucket:
    name: str
    versioned: bool = False
    storage_class: str = "STANDARD"
    location: str = "US"
    objects: dict[str, list[Version]] = field(default_factory=dict)

    def live(self, name: str) -> Version | None:
        versions = self.objects.get(name, [])
        return versions[-1] if versions and not versions[-1].deleted else None


class FakeGcs:
    def __init__(self) -> None:
        self.buckets: dict[str, Bucket] = {}
        self.sessions: dict[str, dict[str, object]] = {}
        self.requests: list[tuple[str, str]] = []
        self.page_size = 1000

    def transport(self) -> httpx.MockTransport:
        return httpx.MockTransport(self.handle)

    # --- what a test sets up ---------------------------------------------------

    def bucket(self, name: str, *, versioned: bool = False) -> Bucket:
        made = Bucket(name, versioned)
        self.buckets[name] = made
        return made

    def put(self, bucket: str, name: str, data: bytes, storage_class: str = "STANDARD") -> int:
        return self._write(self.buckets[bucket], name, data, storage_class)

    def _write(self, bucket: Bucket, name: str, data: bytes, storage_class: str = "STANDARD") -> int:
        generation = next(_clock)
        versions = bucket.objects.setdefault(name, [])
        if versions and not bucket.versioned:
            versions.clear()
        elif versions and not versions[-1].deleted:
            versions[-1].deleted = True
        versions.append(Version(data, generation, storage_class))
        return generation

    # --- the API -----------------------------------------------------------------

    def handle(self, request: httpx.Request) -> httpx.Response:
        self.requests.append((request.method, str(request.url)))
        assert request.headers.get("Authorization", "").startswith("Bearer ")
        url = urlsplit(str(request.url))
        query = {key: values[-1] for key, values in parse_qs(url.query).items()}
        path = url.path
        if path.startswith("/upload/session/"):
            return self._chunk(request, path)
        if path.startswith("/upload/storage/v1/b/"):
            return self._upload(request, unquote(path.split("/")[5]), query)
        match = re.fullmatch(r"/storage/v1/b(?:/([^/]+))?(?:/o(?:/(.+))?)?", path)
        assert match is not None, path
        bucket_name = unquote(match.group(1)) if match.group(1) else None
        rest = match.group(2)
        if bucket_name is None:
            return self._buckets(request, query)
        bucket = self.buckets.get(bucket_name)
        if "/o" not in path:
            return self._bucket(request, bucket_name, bucket)
        if bucket is None:
            return _error(404)
        if rest is None:
            return self._list(bucket, query)
        if "/rewriteTo/b/" in rest:
            source, target = rest.split("/rewriteTo/b/", 1)
            target_bucket, target_name = target.split("/o/", 1)
            return self._rewrite(bucket, unquote(source), unquote(target_bucket), unquote(target_name), request, query)
        return self._object(request, bucket, unquote(rest), query)

    def _buckets(self, request: httpx.Request, query: dict[str, str]) -> httpx.Response:
        assert query.get("project"), "a project is named"
        if request.method == "POST":
            body = json.loads(request.content)
            if body["name"] in self.buckets:
                return _error(409)
            made = self.bucket(body["name"])
            made.location = body.get("location", "US")
            made.storage_class = body.get("storageClass", "STANDARD")
            return _json({"name": made.name})
        items = [_bucket_json(found) for found in self.buckets.values()]
        if query.get("maxResults"):
            items = items[: int(query["maxResults"])]
        return _json({"items": items} if items else {})

    def _bucket(self, request: httpx.Request, name: str, bucket: Bucket | None) -> httpx.Response:
        if bucket is None:
            return _error(404)
        if request.method == "DELETE":
            if any(bucket.objects.values()):
                return _error(409)
            del self.buckets[name]
            return httpx.Response(204)
        return _json(_bucket_json(bucket))

    def _list(self, bucket: Bucket, query: dict[str, str]) -> httpx.Response:
        prefix = query.get("prefix", "")
        delimiter = query.get("delimiter", "")
        versions = query.get("versions") == "true"
        listed: list[dict[str, object]] = []
        prefixes: set[str] = set()
        for name in sorted(bucket.objects):
            if not name.startswith(prefix):
                continue
            rest = name[len(prefix) :]
            if delimiter and delimiter in rest:
                prefixes.add(prefix + rest.split(delimiter, 1)[0] + delimiter)
                continue
            for version in bucket.objects[name]:
                if versions or not version.deleted:
                    listed.append(_object_json(name, version))
        start = int(query.get("pageToken") or 0)
        size = int(query.get("maxResults") or self.page_size)
        page = listed[start : start + size]
        answer: dict[str, object] = {}
        if page:
            answer["items"] = page
        if prefixes and start == 0:
            answer["prefixes"] = sorted(prefixes)
        if start + size < len(listed):
            answer["nextPageToken"] = str(start + size)
        return _json(answer)

    def _object(self, request: httpx.Request, bucket: Bucket, name: str, query: dict[str, str]) -> httpx.Response:
        versions = bucket.objects.get(name, [])
        if "generation" in query:
            found = next((v for v in versions if str(v.generation) == query["generation"]), None)
        else:
            found = bucket.live(name)
        if request.method == "DELETE":
            if found is None:
                return _error(404)
            if bucket.versioned and "generation" not in query:
                found.deleted = True
            else:
                versions.remove(found)
                if not versions:
                    del bucket.objects[name]
            return httpx.Response(204)
        if found is None:
            return _error(404)
        if query.get("alt") == "media":
            spoken = request.headers.get("Range")
            if spoken:
                start, end = (int(part) for part in spoken.removeprefix("bytes=").split("-"))
                return httpx.Response(206, content=found.data[start : end + 1])
            return httpx.Response(200, content=found.data)
        return _json(_object_json(name, found))

    def _holds(self, bucket: Bucket, name: str, query: dict[str, str]) -> bool:
        wanted = query.get("ifGenerationMatch")
        if wanted is None:
            return True
        live = bucket.live(name)
        return (live is None and wanted == "0") or (live is not None and str(live.generation) == wanted)

    def _upload(self, request: httpx.Request, bucket_name: str, query: dict[str, str]) -> httpx.Response:
        bucket = self.buckets.get(bucket_name)
        if bucket is None:
            return _error(404)
        name = query["name"]
        if query["uploadType"] == "media":
            if not self._holds(bucket, name, query):
                return _error(412)
            self._write(bucket, name, request.content)
            return _json(_object_json(name, bucket.objects[name][-1]))
        session = f"https://storage.googleapis.com/upload/session/{len(self.sessions)}"
        self.sessions[session] = {"bucket": bucket_name, "name": name, "query": query, "data": b""}
        return httpx.Response(200, headers={"Location": session})

    def _chunk(self, request: httpx.Request, path: str) -> httpx.Response:
        session = self.sessions.get(f"https://storage.googleapis.com{path}")
        if session is None:
            return _error(404)
        if request.method == "DELETE":
            del self.sessions[f"https://storage.googleapis.com{path}"]
            return httpx.Response(499)
        spans = re.fullmatch(r"bytes (\d+)-(\d+)/(\d+|\*)", request.headers["Content-Range"])
        assert spans is not None
        assert int(spans.group(1)) == len(session["data"])  # type: ignore[arg-type]  # bytes held
        if spans.group(3) == "*":
            assert len(request.content) % (256 * 1024) == 0, "a chunk is a multiple of 256 KiB"
        session["data"] = session["data"] + request.content  # type: ignore[operator]  # bytes held
        if spans.group(3) == "*":
            return httpx.Response(308, headers={"Range": f"bytes=0-{len(session['data']) - 1}"})  # type: ignore[arg-type]  # bytes held
        del self.sessions[f"https://storage.googleapis.com{path}"]
        bucket = self.buckets[str(session["bucket"])]
        name = str(session["name"])
        if not self._holds(bucket, name, session["query"]):  # type: ignore[arg-type]  # the query kept
            return _error(412)
        self._write(bucket, name, session["data"])  # type: ignore[arg-type]  # bytes held
        return _json(_object_json(name, bucket.objects[name][-1]))

    def _rewrite(
        self,
        bucket: Bucket,
        source: str,
        target_bucket: str,
        target_name: str,
        request: httpx.Request,
        query: dict[str, str],
    ) -> httpx.Response:
        found = bucket.live(source)
        if "sourceGeneration" in query:
            found = next((v for v in bucket.objects.get(source, []) if str(v.generation) == query["sourceGeneration"]), None)
        to = self.buckets.get(target_bucket)
        if found is None or to is None:
            return _error(404)
        if not self._holds(to, target_name, query):
            return _error(412)
        body = json.loads(request.content or b"{}")
        self._write(to, target_name, found.data, body.get("storageClass", found.storage_class))
        return _json({"done": True, "resource": _object_json(target_name, to.objects[target_name][-1])})


def _bucket_json(bucket: Bucket) -> dict[str, object]:
    return {
        "name": bucket.name,
        "timeCreated": "2026-11-29T10:00:00.000Z",
        "storageClass": bucket.storage_class,
        "location": bucket.location,
        "versioning": {"enabled": bucket.versioned},
    }


def _object_json(name: str, version: Version) -> dict[str, object]:
    moment = datetime.fromtimestamp(version.generation / 1_000_000, UTC).isoformat().replace("+00:00", "Z")
    found: dict[str, object] = {
        "name": name,
        "size": str(len(version.data)),
        "generation": str(version.generation),
        "updated": moment,
        "timeCreated": moment,
        "storageClass": version.storage_class,
    }
    if version.deleted:
        found["timeDeleted"] = moment
    return found


def _json(body: object) -> httpx.Response:
    return httpx.Response(200, json=body)


def _error(status: int) -> httpx.Response:
    return httpx.Response(status, json={"error": {"code": status, "message": "secret bucket name inside"}})
