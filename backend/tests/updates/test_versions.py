"""What the newest version is, and whether it is newer (D553)."""

import httpx
import pytest

from app.updates.versions import (
    CheckUnavailable,
    is_newer,
    latest_version,
    parse_version,
)


@pytest.mark.parametrize(
    ("text", "parsed"),
    [
        ("1.2.3", (1, 2, 3)),
        ("v1.2.3", (1, 2, 3)),
        (" 1.2 ", (1, 2)),
        ("1", (1,)),
        ("latest", None),
        ("dev", None),
        ("1.2.x", None),
        ("", None),
    ],
)
def test_a_version_is_a_dotted_number(text: str, parsed: tuple[int, ...] | None) -> None:
    assert parse_version(text) == parsed


@pytest.mark.parametrize(
    ("latest", "current", "newer"),
    [
        ("1.2.4", "1.2.3", True),
        ("1.2.3", "1.2.3", False),
        ("1.2.3", "1.2.4", False),
        ("1.10.0", "1.9.9", True),
        ("v2.0.0", "1.9.9", True),
        ("1.2", "1.2.0", False),
        ("1.2.1", "1.2", True),
        ("1.0.0", "dev", True),
        ("latest", "1.0.0", False),
    ],
)
def test_newer_than_the_running_one(latest: str, current: str, newer: bool) -> None:
    assert is_newer(latest, current) is newer


def _transport(payload: object, status: int = 200) -> httpx.MockTransport:
    def handler(request: httpx.Request) -> httpx.Response:
        assert request.url.path.endswith("/releases/latest")
        return httpx.Response(status, json=payload)  # type: ignore[arg-type]

    return httpx.MockTransport(handler)


async def test_the_newest_version_is_the_latest_release() -> None:
    latest = await latest_version(
        "alaramus/dataplayer", transport=_transport({"tag_name": "v1.4.2"})
    )
    assert latest == "1.4.2"


async def test_the_ghcr_copy_is_checked_the_same_way() -> None:
    latest = await latest_version(
        "ghcr.io/alaramus/dataplayer", transport=_transport({"tag_name": "1.4.2"})
    )
    assert latest == "1.4.2"


async def test_another_image_is_not_checked() -> None:
    with pytest.raises(CheckUnavailable):
        await latest_version("example.com/dataplayer", transport=_transport({"tag_name": "v1"}))


async def test_a_failed_check_is_unavailable_not_a_version() -> None:
    with pytest.raises(CheckUnavailable):
        await latest_version("alaramus/dataplayer", transport=_transport({}, status=503))
    with pytest.raises(CheckUnavailable):
        await latest_version(
            "alaramus/dataplayer", transport=_transport({"tag_name": "next"})
        )
