"""Make the keys a release installation needs, once, into its keys volume (D545).

Run by the `keys` service of the release's compose file before anything else
starts. A file already there is never touched: replacing CONNECTOR_SECRET_KEY,
QUERY_CONTENT_KEY or AI_CONTENT_KEY would make every value encrypted under the
old one unreadable.

    python -m app.keys /keys
"""

import base64
import logging
import os
import secrets
import sys
from collections.abc import Callable
from pathlib import Path

logger = logging.getLogger(__name__)


def _password() -> str:
    return secrets.token_urlsafe(24)


def _aes_key() -> str:
    # The shape config.py checks: urlsafe base64 of exactly 32 bytes.
    return base64.urlsafe_b64encode(secrets.token_bytes(32)).decode("ascii")


# File name, how its value is made, whether the database container reads it.
# PostgreSQL's image reads POSTGRES_PASSWORD_FILE as its own user, not root,
# so that one file alone is readable by others in the volume.
KEYS: tuple[tuple[str, Callable[[], str], bool], ...] = (
    ("SECRET_KEY", _password, False),
    ("CONNECTOR_SECRET_KEY", _aes_key, False),
    ("QUERY_CONTENT_KEY", _aes_key, False),
    ("AI_CONTENT_KEY", _aes_key, False),
    ("POSTGRES_PASSWORD", _password, True),
    # The shared cache's, made whether or not the cache is switched on, so
    # switching it on later needs no key.
    ("DATA_CACHE_SECRET_KEY", _aes_key, False),
    ("DATA_CACHE_REDIS_PASSWORD", _password, False),
)


def make_keys(folder: Path) -> list[str]:
    """Write every key missing from `folder`; return the names written."""
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o755)
    written: list[str] = []
    for name, make, shared in KEYS:
        target = folder / name
        if target.exists():
            continue
        draft = folder / f".{name}.new"
        draft.write_text(make(), encoding="ascii")
        os.chmod(draft, 0o644 if shared else 0o600)
        # Renamed into place, so a start interrupted halfway leaves no empty
        # key for the next start to keep.
        draft.replace(target)
        written.append(name)
    return written


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        logger.error("usage: python -m app.keys FOLDER")
        return 2
    written = make_keys(Path(argv[1]))
    if written:
        logger.info("Made %s; keep this volume with the database's", ", ".join(written))
    else:
        logger.info("Every key is already there")
    return 0


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main(sys.argv))
