import pytest

from app.connectors import check_hosts
from app.connectors.access import adapter_type_or_422
from app.core.config import settings

POSTGRES = adapter_type_or_422("postgres")


def _options(host: str) -> dict[str, str]:
    return {
        "auth_method": "user_password",
        "host": host,
        "database": "app",
        "user": "user",
        "password": "secret",
    }


def test_hosts_of_names_what_the_options_name() -> None:
    assert check_hosts.hosts_of({"host": "DB.Internal:5432"}) == ["db.internal"]
    assert check_hosts.hosts_of({"bootstrap_servers": "a:9092, b:9093"}) == [
        "a",
        "b",
    ]
    assert check_hosts.hosts_of(
        {"server": "https://k8s.example.com:6443/ui"}
    ) == ["k8s.example.com"]
    assert check_hosts.hosts_of({"endpoint": "https://s3.example.com"}) == [
        "s3.example.com"
    ]
    assert check_hosts.hosts_of(
        {"imap_host": "imap.example.com", "smtp_host": "smtp.example.com"}
    ) == ["imap.example.com", "smtp.example.com"]
    assert check_hosts.hosts_of(
        {"hosts": [{"host": "h1.example.com"}, {"host": "h2.example.com:123"}]}
    ) == ["h1.example.com", "h2.example.com"]


def test_hosts_of_skips_choices_and_paths() -> None:
    # An exchange endpoint is picked by name, a file path names no host:
    # neither is somewhere a check would dial.
    assert check_hosts.hosts_of({"endpoint": "binance"}) == []
    assert check_hosts.hosts_of({"endpoint": "binance_key"}) == []
    assert check_hosts.hosts_of({"path": "/data/file.csv"}) == []


async def test_no_list_allows_every_address(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(settings, "CONNECTOR_CHECK_ALLOWED_HOSTS", "")
    assert await check_hosts.refused_host(POSTGRES, _options("db.internal")) is None


async def test_a_listed_name_allows(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(
        settings, "CONNECTOR_CHECK_ALLOWED_HOSTS", "listed.invalid, db.internal"
    )
    assert await check_hosts.refused_host(POSTGRES, _options("db.internal")) is None


async def test_an_unlisted_name_is_refused(monkeypatch: pytest.MonkeyPatch) -> None:
    async def resolve(_host: str) -> list[str]:
        return ["203.0.113.9"]

    monkeypatch.setattr(check_hosts, "_resolve", resolve)
    monkeypatch.setattr(
        settings, "CONNECTOR_CHECK_ALLOWED_HOSTS", "listed.invalid"
    )
    refused = await check_hosts.refused_host(POSTGRES, _options("db.internal"))
    assert refused == "db.internal"


async def test_a_network_allows_a_resolved_address(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def resolve(_host: str) -> list[str]:
        return ["203.0.113.9"]

    monkeypatch.setattr(check_hosts, "_resolve", resolve)
    monkeypatch.setattr(
        settings, "CONNECTOR_CHECK_ALLOWED_HOSTS", "203.0.113.0/24"
    )
    assert await check_hosts.refused_host(POSTGRES, _options("db.internal")) is None


async def test_every_resolved_address_must_be_listed(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def resolve(_host: str) -> list[str]:
        return ["203.0.113.9", "198.51.100.9"]

    monkeypatch.setattr(check_hosts, "_resolve", resolve)
    monkeypatch.setattr(
        settings, "CONNECTOR_CHECK_ALLOWED_HOSTS", "203.0.113.0/24"
    )
    refused = await check_hosts.refused_host(POSTGRES, _options("db.internal"))
    assert refused == "db.internal"


async def test_an_unresolvable_name_is_refused(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    async def resolve(_host: str) -> list[str]:
        raise OSError("name or service not known")

    monkeypatch.setattr(check_hosts, "_resolve", resolve)
    monkeypatch.setattr(settings, "CONNECTOR_CHECK_ALLOWED_HOSTS", "listed.invalid")
    refused = await check_hosts.refused_host(POSTGRES, _options("db.internal"))
    assert refused == "db.internal"


async def test_an_ip_host_is_matched_without_resolving(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setattr(
        settings, "CONNECTOR_CHECK_ALLOWED_HOSTS", "203.0.113.0/24"
    )
    options = _options("203.0.113.9")
    assert await check_hosts.refused_host(POSTGRES, options) is None
