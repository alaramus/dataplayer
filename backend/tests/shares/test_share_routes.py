import uuid
from typing import Any

import pytest
from httpx import AsyncClient
from sqlmodel.ext.asyncio.session import AsyncSession

from app.adapters.fetch import FetchColumn, FetchRequest, FetchResult, PageCost
from app.adapters.relation import ColumnType
from app.connectors.access import ResolvedSource
from app.core.config import settings
from app.users import crud
from app.users.models import User
from tests.utils.user import authentication_token_from_email
from tests.utils.utils import random_email

BASE = f"{settings.API_V1_STR}/shares"
CONNECTORS = f"{settings.API_V1_STR}/connectors"

VIEW: dict[str, Any] = {
    "kind": "rows",
    "filters": [{"column": "name", "op": "contains", "value": "report"}],
    "sort": [{"column": "name", "descending": True}],
    "page_size": 50,
    "column_order": ["name", "size"],
    "pinned_left": ["name"],
    "column_visibility": {"size": False},
    "column_sizing": {"name": 240.0},
}


@pytest.fixture
async def colleague(
    client: AsyncClient, db: AsyncSession
) -> tuple[User, dict[str, str]]:
    """Somebody other than the owner, with a token of their own."""
    email = random_email()
    headers = await authentication_token_from_email(client=client, email=email, db=db)
    user = await crud.get_user_by_email(session=db, email=email)
    assert user is not None
    return user, headers


@pytest.fixture
async def stranger(
    client: AsyncClient, db: AsyncSession
) -> tuple[User, dict[str, str]]:
    email = random_email()
    headers = await authentication_token_from_email(client=client, email=email, db=db)
    user = await crud.get_user_by_email(session=db, email=email)
    assert user is not None
    return user, headers


async def _connector(client: AsyncClient, headers: dict[str, str]) -> str:
    """A file connection: sharing never reaches the source, so this is enough."""
    response = await client.post(
        f"{CONNECTORS}/",
        headers=headers,
        json={
            "name": f"files {uuid.uuid4()}",
            "adapter_type": "file",
            "options": {"path": "/"},
        },
    )
    assert response.status_code == 200
    return str(response.json()["id"])


async def _grant(
    client: AsyncClient,
    headers: dict[str, str],
    connector_id: str,
    user_id: uuid.UUID,
    access: str = "read",
) -> None:
    response = await client.put(
        f"{CONNECTORS}/{connector_id}/grants",
        headers=headers,
        json={"user_id": str(user_id), "access": access},
    )
    assert response.status_code == 200


async def _share(
    client: AsyncClient,
    headers: dict[str, str],
    connector_id: str,
    *,
    node_id: str = "reports",
    node_label: str = "reports",
    view: dict[str, Any] | None = None,
) -> dict[str, Any]:
    response = await client.post(
        f"{BASE}/",
        headers=headers,
        json={
            "connector_id": connector_id,
            "node_id": node_id,
            "node_label": node_label,
            "view": VIEW if view is None else view,
        },
    )
    assert response.status_code == 200, response.text
    body: dict[str, Any] = response.json()
    return body


class _FakeFetch:
    """One relation behind `SupportsFetch`, paging the rows it was given."""

    def __init__(
        self,
        columns: list[FetchColumn],
        rows: list[list[str | None]],
        calls: list[FetchRequest],
        *,
        asks_cost: bool = False,
    ) -> None:
        self._columns = columns
        self._rows = rows
        self._calls = calls
        self._asks_cost = asks_cost

    async def fetch(self, request: FetchRequest) -> FetchResult:
        self._calls.append(request)
        if self._asks_cost and request.spend_bytes is None:
            return FetchResult(
                columns=self._columns,
                rows=[],
                has_more=False,
                cost=PageCost(bytes=123, question="Reading this page would cost 123 bytes."),
            )
        page = self._rows[request.offset : request.offset + request.limit]
        return FetchResult(
            columns=self._columns,
            rows=page,
            has_more=request.offset + request.limit < len(self._rows),
        )


def _install_fetch(
    monkeypatch: pytest.MonkeyPatch,
    rows: list[list[str | None]],
    *,
    asks_cost: bool = False,
) -> list[FetchRequest]:
    """Stand in for the live source at the one door every read goes through."""
    text = ColumnType(sql="text", category="string")
    columns = [
        FetchColumn(name=name, type=text, sortable=True, filter_operators=["contains"])
        for name in ("name", "size", "secret")
    ]
    calls: list[FetchRequest] = []
    adapter = _FakeFetch(columns, rows, calls, asks_cost=asks_cost)

    async def resolve_source_fake(*_args: Any, **_kwargs: Any) -> ResolvedSource:
        return ResolvedSource(adapter=adapter, access="read", cache_ttl_seconds=None)  # type: ignore[arg-type]

    monkeypatch.setattr("app.shares.routes.resolve_source", resolve_source_fake)
    return calls


async def _snapshot(
    client: AsyncClient,
    headers: dict[str, str],
    connector_id: str,
    *,
    page: int = 1,
    columns: list[str] | None = None,
    spend_bytes: int | None = None,
) -> Any:
    body: dict[str, Any] = {
        "connector_id": connector_id,
        "node_id": "reports",
        "node_label": "reports",
        "view": {**VIEW, "page_size": 2},
        "page": page,
        "columns": ["size", "name"] if columns is None else columns,
    }
    if spend_bytes is not None:
        body["spend_bytes"] = spend_bytes
    return await client.post(f"{BASE}/snapshot", headers=headers, json=body)


async def test_a_link_leads_back_to_the_view_it_was_made_from(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _connector(client, normal_user_token_headers)
    link = await _share(client, normal_user_token_headers, connector_id)

    response = await client.get(
        f"{BASE}/{link['token']}", headers=normal_user_token_headers
    )

    assert response.status_code == 200
    resolved = response.json()
    assert resolved["state"] == "open"
    assert resolved["connector_id"] == connector_id
    assert resolved["node_id"] == "reports"
    assert resolved["view"] == VIEW


async def test_the_same_view_shared_twice_is_one_link(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    """D59: the button is idempotent, so one view does not grow addresses."""
    connector_id = await _connector(client, normal_user_token_headers)
    first = await _share(client, normal_user_token_headers, connector_id)
    again = await _share(client, normal_user_token_headers, connector_id)

    assert again["token"] == first["token"]
    assert again["id"] == first["id"]


async def test_another_query_over_the_same_node_is_another_link(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _connector(client, normal_user_token_headers)
    first = await _share(client, normal_user_token_headers, connector_id)
    other = await _share(
        client,
        normal_user_token_headers,
        connector_id,
        view={**VIEW, "page_size": 25},
    )

    assert other["token"] != first["token"]


async def test_a_stranger_cannot_make_a_link_to_a_connection_they_cannot_see(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    stranger: tuple[User, dict[str, str]],
) -> None:
    connector_id = await _connector(client, normal_user_token_headers)
    _, headers = stranger

    response = await client.post(
        f"{BASE}/",
        headers=headers,
        json={
            "connector_id": connector_id,
            "node_id": "reports",
            "node_label": "reports",
            "view": VIEW,
        },
    )

    assert response.status_code == 404


async def test_a_reader_with_read_may_make_a_link(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    colleague: tuple[User, dict[str, str]],
) -> None:
    """D58: making an address hands nothing over, so `read` is enough."""
    connector_id = await _connector(client, normal_user_token_headers)
    user, headers = colleague
    await _grant(client, normal_user_token_headers, connector_id, user.id)

    link = await _share(client, headers, connector_id)

    assert link["token"]


async def test_a_reader_without_a_grant_is_told_what_it_is_and_who_shared_it(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    stranger: tuple[User, dict[str, str]],
) -> None:
    """D60: a state, not an error, and it names enough to ask about."""
    connector_id = await _connector(client, normal_user_token_headers)
    link = await _share(client, normal_user_token_headers, connector_id)
    _, headers = stranger

    response = await client.get(f"{BASE}/{link['token']}", headers=headers)

    assert response.status_code == 200
    resolved = response.json()
    assert resolved["state"] == "no_access"
    assert resolved["node_label"] == "reports"
    assert resolved["connector_label"]
    assert resolved["shared_by"]
    # Nothing that would let them read anything, and nothing to fetch with.
    assert "view" not in resolved
    assert "connector_id" not in resolved
    assert "node_id" not in resolved


async def test_a_grant_turns_the_same_link_into_the_view(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    colleague: tuple[User, dict[str, str]],
) -> None:
    connector_id = await _connector(client, normal_user_token_headers)
    link = await _share(client, normal_user_token_headers, connector_id)
    user, headers = colleague

    barred = await client.get(f"{BASE}/{link['token']}", headers=headers)
    assert barred.json()["state"] == "no_access"

    await _grant(client, normal_user_token_headers, connector_id, user.id)

    opened = await client.get(f"{BASE}/{link['token']}", headers=headers)
    assert opened.json()["state"] == "open"


async def test_an_unknown_token_and_a_deleted_link_answer_the_same(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    """A token cannot be probed for whether it ever existed."""
    connector_id = await _connector(client, normal_user_token_headers)
    link = await _share(client, normal_user_token_headers, connector_id)
    unknown = await client.get(
        f"{BASE}/nosuchtokenatall", headers=normal_user_token_headers
    )

    deleted = await client.delete(
        f"{BASE}/{link['id']}", headers=normal_user_token_headers
    )
    assert deleted.status_code == 200
    gone = await client.get(f"{BASE}/{link['token']}", headers=normal_user_token_headers)

    assert unknown.status_code == 404
    assert gone.status_code == 404
    assert gone.json()["detail"] == unknown.json()["detail"]


async def test_the_log_counts_the_reader_and_not_the_author(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    colleague: tuple[User, dict[str, str]],
) -> None:
    """D59: the question is "did it reach them"."""
    connector_id = await _connector(client, normal_user_token_headers)
    link = await _share(client, normal_user_token_headers, connector_id)
    user, headers = colleague
    await _grant(client, normal_user_token_headers, connector_id, user.id)

    await client.get(f"{BASE}/{link['token']}", headers=headers)
    await client.get(f"{BASE}/{link['token']}", headers=headers)
    await client.get(f"{BASE}/{link['token']}", headers=normal_user_token_headers)

    listed = await client.get(
        f"{BASE}/",
        headers=normal_user_token_headers,
        params={"connector_id": connector_id},
    )
    assert listed.status_code == 200
    openers = listed.json()["data"][0]["openers"]
    assert [(opener["email"], opener["opens"]) for opener in openers] == [
        (user.email, 2)
    ]


async def test_the_owner_sees_every_link_and_a_reader_only_their_own(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    colleague: tuple[User, dict[str, str]],
) -> None:
    connector_id = await _connector(client, normal_user_token_headers)
    user, headers = colleague
    await _grant(client, normal_user_token_headers, connector_id, user.id)
    mine = await _share(client, normal_user_token_headers, connector_id)
    theirs = await _share(client, headers, connector_id, node_id="other")

    owners_view = await client.get(
        f"{BASE}/",
        headers=normal_user_token_headers,
        params={"connector_id": connector_id},
    )
    readers_view = await client.get(
        f"{BASE}/", headers=headers, params={"connector_id": connector_id}
    )

    assert {link["id"] for link in owners_view.json()["data"]} == {
        mine["id"],
        theirs["id"],
    }
    assert [link["id"] for link in readers_view.json()["data"]] == [theirs["id"]]
    assert all(link["can_delete"] for link in owners_view.json()["data"])


async def test_a_revoked_grant_takes_the_log_but_not_the_link(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    colleague: tuple[User, dict[str, str]],
) -> None:
    """D59: the address goes on working for the people it was sent to."""
    connector_id = await _connector(client, normal_user_token_headers)
    user, headers = colleague
    await _grant(client, normal_user_token_headers, connector_id, user.id)
    theirs = await _share(client, headers, connector_id)

    revoked = await client.delete(
        f"{CONNECTORS}/{connector_id}/grants/{user.id}",
        headers=normal_user_token_headers,
    )
    assert revoked.status_code == 200

    listed = await client.get(
        f"{BASE}/", headers=headers, params={"connector_id": connector_id}
    )
    still_open = await client.get(
        f"{BASE}/{theirs['token']}", headers=normal_user_token_headers
    )

    assert listed.status_code == 404
    assert still_open.json()["state"] == "open"


async def test_who_may_take_a_link_back(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    colleague: tuple[User, dict[str, str]],
    stranger: tuple[User, dict[str, str]],
) -> None:
    connector_id = await _connector(client, normal_user_token_headers)
    reader, reader_headers = colleague
    other, other_headers = stranger
    await _grant(client, normal_user_token_headers, connector_id, reader.id)
    await _grant(client, normal_user_token_headers, connector_id, other.id)
    theirs = await _share(client, reader_headers, connector_id)

    # Somebody who can read the connection but does not own it, and did not
    # make this link: they hold a level, so they are told what is missing.
    refused = await client.delete(f"{BASE}/{theirs['id']}", headers=other_headers)
    assert refused.status_code == 403

    by_author = await client.delete(f"{BASE}/{theirs['id']}", headers=reader_headers)
    assert by_author.status_code == 200

    mine = await _share(client, reader_headers, connector_id, node_id="second")
    by_owner = await client.delete(
        f"{BASE}/{mine['id']}", headers=normal_user_token_headers
    )
    assert by_owner.status_code == 200


async def test_deleting_the_connection_takes_its_links(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _connector(client, normal_user_token_headers)
    link = await _share(client, normal_user_token_headers, connector_id)

    dropped = await client.delete(
        f"{CONNECTORS}/{connector_id}", headers=normal_user_token_headers
    )
    assert dropped.status_code == 200

    gone = await client.get(f"{BASE}/{link['token']}", headers=normal_user_token_headers)
    assert gone.status_code == 404


async def test_a_body_that_is_not_a_view_is_refused(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _connector(client, normal_user_token_headers)

    response = await client.post(
        f"{BASE}/",
        headers=normal_user_token_headers,
        json={
            "connector_id": connector_id,
            "node_id": "reports",
            "node_label": "reports",
            "view": {
                "kind": "rows",
                "filters": [{"column": "id", "op": "or 1=1", "value": "x"}],
            },
        },
    )

    assert response.status_code == 422


async def test_a_snapshot_captures_only_the_page_and_columns_on_screen(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D552: the sender's current page, its visible columns, re-read server-side."""
    connector_id = await _connector(client, normal_user_token_headers)
    calls = _install_fetch(
        monkeypatch,
        [["a", "1", "x"], ["b", "2", "y"], ["c", "3", "z"], ["d", "4", "w"]],
    )

    made = await _snapshot(client, normal_user_token_headers, connector_id)

    assert made.status_code == 200, made.text
    link = made.json()
    assert link["snapshot"] is True
    assert link["captured_at"]
    assert len(calls) == 1
    assert calls[0].offset == 2
    assert calls[0].limit == 2
    assert calls[0].filters[0].column == "name"
    assert calls[0].sort[0].column == "name"

    resolved = await client.get(
        f"{BASE}/{link['token']}", headers=normal_user_token_headers
    )
    assert resolved.status_code == 200
    body = resolved.json()
    assert body["state"] == "snapshot"
    assert [column["name"] for column in body["snapshot"]["columns"]] == ["size", "name"]
    assert body["snapshot"]["rows"] == [["3", "c"], ["4", "d"]]
    assert "connector_id" not in body
    assert "node_id" not in body


async def test_a_snapshot_opens_without_a_grant_and_delete_closes_it(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    stranger: tuple[User, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """D552: the capture travels with the link; deleting the link takes it away."""
    connector_id = await _connector(client, normal_user_token_headers)
    _install_fetch(monkeypatch, [["a", "1", "x"]])
    made = await _snapshot(
        client, normal_user_token_headers, connector_id, page=0, columns=["name"]
    )
    assert made.status_code == 200, made.text
    link = made.json()
    _, headers = stranger

    opened = await client.get(f"{BASE}/{link['token']}", headers=headers)
    assert opened.json()["state"] == "snapshot"
    assert opened.json()["snapshot"]["rows"] == [["a"]]

    # The opener is in the log, as for a live link.
    listed = await client.get(
        f"{BASE}/", headers=normal_user_token_headers, params={"connector_id": connector_id}
    )
    assert listed.json()["data"][0]["openers"][0]["opens"] == 1

    deleted = await client.delete(
        f"{BASE}/{link['id']}", headers=normal_user_token_headers
    )
    assert deleted.status_code == 200
    gone = await client.get(f"{BASE}/{link['token']}", headers=headers)
    assert gone.status_code == 404


async def test_a_snapshot_needs_read_to_make_and_a_known_column_to_capture(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    stranger: tuple[User, dict[str, str]],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    connector_id = await _connector(client, normal_user_token_headers)
    _install_fetch(monkeypatch, [["a", "1", "x"]])
    _, headers = stranger

    refused = await _snapshot(client, headers, connector_id)
    assert refused.status_code == 404

    unknown = await _snapshot(
        client, normal_user_token_headers, connector_id, columns=["name", "nope"]
    )
    assert unknown.status_code == 422


async def test_a_snapshot_asks_about_the_price_before_reading(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """A source that charges by the byte is asked first, as a download is (D490)."""
    connector_id = await _connector(client, normal_user_token_headers)
    calls = _install_fetch(monkeypatch, [["a", "1", "x"]], asks_cost=True)

    asked = await _snapshot(client, normal_user_token_headers, connector_id, page=0)
    assert asked.status_code == 409
    assert asked.json()["detail"]["error_kind"] == "cost"
    assert asked.json()["detail"]["spend_bytes"] == 123

    accepted = await _snapshot(
        client, normal_user_token_headers, connector_id, page=0, spend_bytes=123
    )
    assert accepted.status_code == 200, accepted.text
    assert [call.spend_bytes for call in calls] == [None, 123]
