"""An object written in pieces: one upload when it is small, a resumable
upload in chunks when it is not (D493).

A chunk is held in memory until it is sent, so a transfer of gigabytes holds
one chunk on this machine (D168). The precondition goes with the first
request of a resumable upload, and Google judges it when the last chunk
lands; an upload not finished is cancelled, so nothing is left half-written.
"""

from collections.abc import Mapping

from app.adapters.gcs.client import GcsClient, object_url

# Google takes a chunk that is a multiple of 256 KiB, the last excepted.
CHUNK_BYTES = 8 * 1024 * 1024


class Upload:
    """Bytes on their way to one object, sent as they arrive."""

    def __init__(self, client: GcsClient, bucket: str, name: str) -> None:
        self._client = client
        self._bucket = bucket
        self._name = name
        self._buffer = bytearray()
        self._session: str | None = None
        self._sent = 0
        self._conditions: Mapping[str, str] = {}

    @property
    def started(self) -> bool:
        """Whether a resumable session is open, its precondition fixed."""
        return self._session is not None

    def condition(self, conditions: Mapping[str, str]) -> None:
        """The precondition the object is written under, named before the
        first chunk leaves: `ifGenerationMatch` of 0 claims the name."""
        self._conditions = conditions

    def write(self, data: bytes) -> None:
        self._buffer += data
        while len(self._buffer) > CHUNK_BYTES:
            self._send(bytes(self._buffer[:CHUNK_BYTES]), last=False)
            del self._buffer[:CHUNK_BYTES]

    def finish(self) -> None:
        """Put it in place; a precondition that does not hold is
        PreconditionFailed, raised by the client."""
        if self._session is None:
            self._client.request(
                "POST",
                object_url(self._bucket, "", upload=True),
                params={"uploadType": "media", "name": self._name, **self._conditions},
                content=bytes(self._buffer),
                headers={"Content-Type": "application/octet-stream"},
            )
            self._buffer.clear()
            return
        self._send(bytes(self._buffer), last=True)
        self._buffer.clear()
        self._session = None

    def abort(self) -> None:
        session = self._session
        self._session = None
        self._buffer.clear()
        if session is None:
            return
        try:
            # Google answers a cancelled session with 499.
            self._client.request("DELETE", session, accept=(204, 499))
        except Exception:  # noqa: BLE001, S110 - a session left behind expires in a week, unbilled
            pass

    def _send(self, chunk: bytes, *, last: bool) -> None:
        if self._session is None:
            started = self._client.request(
                "POST",
                object_url(self._bucket, "", upload=True),
                params={"uploadType": "resumable", "name": self._name, **self._conditions},
                json={"name": self._name},
            )
            self._session = started.headers["Location"]
        start = self._sent
        end = start + len(chunk) - 1
        total = str(start + len(chunk)) if last else "*"
        span = f"bytes {start}-{end}/{total}" if chunk else f"bytes */{total}"
        self._client.request(
            "PUT",
            self._session,
            content=chunk,
            headers={"Content-Range": span},
            accept=(200, 201) if last else (308,),
        )
        self._sent += len(chunk)
