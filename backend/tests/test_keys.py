"""The keys a release makes on its first start (D545)."""

import os
import stat
from pathlib import Path
from urllib.parse import urlsplit

import pytest

from app.core.config import Settings
from app.keys import KEYS, make_keys

NAMES = [name for name, _, _ in KEYS]


def test_every_key_is_made_once(tmp_path: Path) -> None:
    assert make_keys(tmp_path) == NAMES
    before = {name: (tmp_path / name).read_text() for name in NAMES}

    assert make_keys(tmp_path) == []
    assert {name: (tmp_path / name).read_text() for name in NAMES} == before
    assert not list(tmp_path.glob(".*.new"))


def test_a_missing_key_is_added_without_touching_the_others(tmp_path: Path) -> None:
    make_keys(tmp_path)
    kept = (tmp_path / "CONNECTOR_SECRET_KEY").read_text()
    (tmp_path / "AI_CONTENT_KEY").unlink()

    assert make_keys(tmp_path) == ["AI_CONTENT_KEY"]
    assert (tmp_path / "CONNECTOR_SECRET_KEY").read_text() == kept


@pytest.mark.skipif(os.name != "posix", reason="Windows has no file modes to check")
def test_only_the_database_password_is_readable_by_others(tmp_path: Path) -> None:
    make_keys(tmp_path)

    for name, _, shared in KEYS:
        mode = stat.S_IMODE((tmp_path / name).stat().st_mode)
        assert mode == (0o644 if shared else 0o600), name


def test_settings_read_the_keys_and_fill_the_database_password(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """The release's compose file names no key and no password; the volume has them."""
    make_keys(tmp_path)
    for name in [*NAMES, "FIRST_SUPERUSER", "FIRST_SUPERUSER_PASSWORD"]:
        monkeypatch.delenv(name, raising=False)

    read = Settings(
        _env_file=None,  # type: ignore[call-arg]  # pydantic-settings' init options are not typed as fields
        _secrets_dir=str(tmp_path),  # type: ignore[call-arg]  # likewise
        PROJECT_NAME="DataPlayer",
        DATABASE_URL="postgresql://postgres@db:5432/app",
    )

    password = (tmp_path / "POSTGRES_PASSWORD").read_text()
    assert read.SECRET_KEY == (tmp_path / "SECRET_KEY").read_text()
    assert read.CONNECTOR_SECRET_KEY == (tmp_path / "CONNECTOR_SECRET_KEY").read_text()
    assert read.DATABASE_URL.hosts()[0]["password"] == password
    assert read.DATABASE_URL.hosts()[0]["host"] == "db"
    assert read.FIRST_SUPERUSER is None


def test_the_cache_address_gets_its_password_from_the_keys(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_keys(tmp_path)
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)

    read = Settings(
        _env_file=None,  # type: ignore[call-arg]  # pydantic-settings' init options are not typed as fields
        _secrets_dir=str(tmp_path),  # type: ignore[call-arg]  # likewise
        PROJECT_NAME="DataPlayer",
        DATABASE_URL="postgresql://postgres@db:5432/app",
        DATA_CACHE_BACKEND="redis",
        DATA_CACHE_REDIS_URL="redis://redis-cache:6379/0",
    )

    assert read.DATA_CACHE_REDIS_URL is not None
    url = urlsplit(read.DATA_CACHE_REDIS_URL.get_secret_value())
    assert url.password == (tmp_path / "DATA_CACHE_REDIS_PASSWORD").read_text()
    assert url.hostname == "redis-cache"
    assert read.DATA_CACHE_SECRET_KEY == (tmp_path / "DATA_CACHE_SECRET_KEY").read_text()


def test_an_address_with_its_own_password_keeps_it(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    make_keys(tmp_path)
    for name in NAMES:
        monkeypatch.delenv(name, raising=False)

    read = Settings(
        _env_file=None,  # type: ignore[call-arg]  # pydantic-settings' init options are not typed as fields
        _secrets_dir=str(tmp_path),  # type: ignore[call-arg]  # likewise
        PROJECT_NAME="DataPlayer",
        DATABASE_URL="postgresql://postgres:mine@db:5432/app",
    )

    assert read.DATABASE_URL.hosts()[0]["password"] == "mine"


def test_a_superuser_without_a_password_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.delenv("FIRST_SUPERUSER_PASSWORD", raising=False)

    with pytest.raises(ValueError, match="set together"):
        Settings(
            _env_file=None,  # type: ignore[call-arg]  # pydantic-settings' init options are not typed as fields
            PROJECT_NAME="DataPlayer",
            DATABASE_URL="postgresql://postgres:mine@db:5432/app",
            SECRET_KEY="a-secret-of-some-length",
            CONNECTOR_SECRET_KEY="A" * 43 + "=",
            QUERY_CONTENT_KEY="A" * 43 + "=",
            AI_CONTENT_KEY="A" * 43 + "=",
            FIRST_SUPERUSER="admin@example.com",
        )
