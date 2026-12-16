"""The two policies every cluster is made with (D340).

They subclass the driver's own bases, so this module imports the driver at
its top; `session` imports this module lazily, which is what keeps the
driver out of a process that has only registered the type.
"""

from typing import Any

from cassandra.policies import AddressTranslator, HostDistance, LoadBalancingPolicy


class OneAddress(AddressTranslator):  # type: ignore[misc]  # the driver ships no types
    """Every node is the address dialled (D340).

    The driver reads each node's own address from the server and connects
    there; behind a published port, a NAT or an SSH tunnel that address is not
    reachable from here, and the one in the form is.
    """

    def __init__(self, address: str) -> None:
        self._address = address

    def translate(self, addr: str) -> str:
        return self._address


class OneCoordinator(LoadBalancingPolicy):  # type: ignore[misc]  # the driver ships no types
    """One node to send to, since every node is the same address here.

    A pool per node would be several pools to the one address dialled. The
    first node that is up is used, and the next one when it goes down.
    """

    def __init__(self) -> None:
        super().__init__()
        self._hosts: list[Any] = []
        self._chosen: Any = None

    def populate(self, cluster: Any, hosts: Any) -> None:
        self._hosts = list(hosts)
        self._choose()

    def _choose(self) -> None:
        if (
            self._chosen is not None
            and self._chosen in self._hosts
            and self._chosen.is_up is not False
        ):
            return
        up = [host for host in self._hosts if host.is_up is not False]
        self._chosen = up[0] if up else (self._hosts[0] if self._hosts else None)

    def distance(self, host: Any) -> int:
        self._choose()
        return int(HostDistance.LOCAL if host is self._chosen else HostDistance.IGNORED)

    def make_query_plan(self, working_keyspace: Any = None, query: Any = None) -> Any:
        self._choose()
        return iter([self._chosen] if self._chosen is not None else [])

    def on_up(self, host: Any) -> None:
        if host not in self._hosts:
            self._hosts.append(host)
        self._choose()

    def on_down(self, host: Any) -> None:
        if host is self._chosen:
            self._chosen = None
        self._choose()

    def on_add(self, host: Any) -> None:
        self.on_up(host)

    def on_remove(self, host: Any) -> None:
        if host in self._hosts:
            self._hosts.remove(host)
        self.on_down(host)
