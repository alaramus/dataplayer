"""Which hosts a connection check may dial, when the installation says (D2).

`POST /connectors/check-draft` opens a TCP connection to an address the
client sent, which an authenticated user could use to map the internal
network by timing and error kind. The setting
`CONNECTOR_CHECK_ALLOWED_HOSTS` is the opt-in answer: a comma-separated
list of host names, IP addresses and CIDR networks. Empty allows every
address, which is what checking a connection ordinarily means — the point
of the feature is connecting to arbitrary addresses. Listed, a check to
any other host is refused before anything dials, on the draft route and
on the saved connector's check alike.

Only checks are guarded: the health monitor's rounds and every data path
dial what a saved connection says, as they must. A host name is resolved
here and every address it answers with must be listed; the driver then
resolves again for itself, so a name that changes its answer between the
two (DNS rebinding) is not held — the same limit the MCP client's
address check has (D360).

The hosts are the ones the validated options name: a `host` (or any
`*_host`), a `hosts` list, Kafka's `bootstrap_servers`, a Kubernetes
`server` URL and an `endpoint` that is written as an address rather than
a choice of one. A source whose options name no address — a file, a cloud
account's API — has nothing to refuse.
"""

import ipaddress
import socket
from collections.abc import Mapping
from typing import Any
from urllib.parse import urlsplit

from anyio import to_thread

from app.adapters import options as options_schema
from app.adapters.registry import AdapterType
from app.core.config import settings

Address = ipaddress.IPv4Address | ipaddress.IPv6Address
Network = ipaddress.IPv4Network | ipaddress.IPv6Network


def configured() -> bool:
    """Whether an allow-list is set at all; unset, every check proceeds."""
    return bool(_entries())


def _entries() -> list[str]:
    return [
        entry.strip().lower().rstrip(".")
        for entry in settings.CONNECTOR_CHECK_ALLOWED_HOSTS.split(",")
        if entry.strip()
    ]


def _bare_host(value: str) -> str:
    """The host in a bare host, host:port, [ipv6]:port or URL spelling."""
    text = value.strip()
    if "://" in text:
        host = urlsplit(text).hostname or ""
    elif text.startswith("["):
        end = text.find("]")
        host = (text[1:end] if end != -1 else text[1:]).split("%", 1)[0]
    else:
        host = urlsplit(f"//{text}").hostname or ""
    return host.lower().rstrip(".")


def _names_an_address(value: str) -> bool:
    """Whether an `endpoint` value is written as an address, not a choice.

    Exchange endpoints are picked by name (`binance`, `testnet`), a cloud
    endpoint is a URL or a bare host:port. Only the second kind names
    somewhere a check would dial.
    """
    return any(mark in value for mark in ("://", "/", ":", "."))


def hosts_of(options: Mapping[str, Any]) -> list[str]:
    """Every host the options name, in the order they are named in."""
    found: list[str] = []

    def add(value: Any) -> None:
        if not isinstance(value, str):
            return
        for part in value.split(","):
            host = _bare_host(part)
            if host and host not in found:
                found.append(host)

    def walk(node: Any) -> None:
        if isinstance(node, Mapping):
            for key, value in node.items():
                name = str(key).lower()
                if name == "hosts" and isinstance(value, list):
                    for item in value:
                        add(item.get("host") if isinstance(item, Mapping) else item)
                elif name == "bootstrap_servers":
                    add(value)
                elif name == "endpoint":
                    if isinstance(value, str) and _names_an_address(value):
                        add(value)
                elif name == "server" or name == "host" or name.endswith("_host"):
                    add(value)
                walk(value)
        elif isinstance(node, list):
            for item in node:
                walk(item)

    walk(options)
    return found


def _address(value: str) -> Address | None:
    try:
        ip = ipaddress.ip_address(value.split("%", 1)[0])
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def _listed() -> tuple[set[str], list[Address], list[Network]]:
    names: set[str] = set()
    addresses: list[Address] = []
    networks: list[Network] = []
    for entry in _entries():
        if "/" in entry:
            try:
                networks.append(ipaddress.ip_network(entry, strict=False))
                continue
            except ValueError:
                pass
        address = _address(entry)
        if address is not None:
            addresses.append(address)
        else:
            names.add(entry)
    return names, addresses, networks


def _listed_ip(
    ip: Address, addresses: list[Address], networks: list[Network]
) -> bool:
    return ip in addresses or any(
        ip.version == network.version and ip in network for network in networks
    )


async def _resolve(host: str) -> list[str]:
    found = await to_thread.run_sync(
        lambda: socket.getaddrinfo(host, 0, type=socket.SOCK_STREAM)
    )
    return sorted({str(entry[4][0]).split("%", 1)[0] for entry in found})


async def refused_host(
    adapter_type: AdapterType, options: Mapping[str, Any]
) -> str | None:
    """The first host in the options the allow-list does not name, if any."""
    if not configured():
        return None
    model = options_schema.validate(adapter_type.options_schema, options)
    names, addresses, networks = _listed()
    for host in hosts_of(model.model_dump(mode="json")):
        if host in names:
            continue
        direct = _address(host)
        if direct is not None:
            if not _listed_ip(direct, addresses, networks):
                return host
            continue
        try:
            resolved = await _resolve(host)
        except OSError:
            return host
        found = [ip for ip in (_address(item) for item in resolved) if ip is not None]
        if not found or not all(
            _listed_ip(ip, addresses, networks) for ip in found
        ):
            return host
    return None
