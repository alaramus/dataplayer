"""What the newest version of DataPlayer is, and whether it is newer (D553).

Asked of the GitHub release the release workflow already publishes to
(D544), on the administrator's button — never in the background, and never
from a version a client named.
"""

import re

import httpx

RELEASE_REPOSITORY = "alaramus/dataplayer"
# The release image, and the copy of it under the repository's Packages
# (D544). A differently named image is not checked: its newest version
# cannot be asked this way, and offering an update it could not pull would
# be a screen lying about what a press would do.
SUPPORTED_IMAGES = frozenset({RELEASE_REPOSITORY, f"ghcr.io/{RELEASE_REPOSITORY}"})
LATEST_RELEASE_URL = f"https://api.github.com/repos/{RELEASE_REPOSITORY}/releases/latest"
CHECK_TIMEOUT_SECONDS = 10.0

_VERSION = re.compile(r"\d+(?:\.\d+)*")


class CheckUnavailable(Exception):
    """The newest version could not be asked, or this image is not checked."""


def parse_version(text: str) -> tuple[int, ...] | None:
    """A dotted number, `v`-prefixed or not; anything else is not a version."""
    stripped = text.strip().removeprefix("v")
    if _VERSION.fullmatch(stripped) is None:
        return None
    return tuple(int(part) for part in stripped.split("."))


def is_newer(latest: str, current: str) -> bool:
    """Whether `latest` is past `current`, missing segments counting as 0.

    A current version that is no dotted number at all (`dev`, from a build
    without a tag) is older than any release.
    """
    newest = parse_version(latest)
    if newest is None:
        return False
    running = parse_version(current)
    if running is None:
        return True
    width = max(len(newest), len(running))
    return newest + (0,) * (width - len(newest)) > running + (0,) * (width - len(running))


async def latest_version(
    image: str, *, transport: httpx.AsyncBaseTransport | None = None
) -> str:
    """The newest released version, as the tag the image is published under."""
    if image not in SUPPORTED_IMAGES:
        raise CheckUnavailable(image)
    try:
        async with httpx.AsyncClient(
            transport=transport, timeout=CHECK_TIMEOUT_SECONDS
        ) as client:
            response = await client.get(
                LATEST_RELEASE_URL,
                headers={
                    "Accept": "application/vnd.github+json",
                    "User-Agent": "DataPlayer update check",
                },
            )
            response.raise_for_status()
            tag = response.json().get("tag_name")
    except (httpx.HTTPError, ValueError) as failure:
        raise CheckUnavailable(str(failure)) from None
    if not isinstance(tag, str) or parse_version(tag) is None:
        raise CheckUnavailable(tag if isinstance(tag, str) else "no tag")
    return tag.removeprefix("v")
