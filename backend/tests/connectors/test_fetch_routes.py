import uuid
from typing import Any

import pytest
from httpx import AsyncClient

from app.core.config import settings
from tests.utils.database import working_postgres_options

BASE = f"{settings.API_V1_STR}/connectors"


async def _create_connector(client: AsyncClient, headers: dict[str, str]) -> str:
    response = await client.post(
        f"{BASE}/",
        headers=headers,
        json={
            "name": f"fetch {uuid.uuid4()}",
            "adapter_type": "postgres",
            "options": working_postgres_options(),
        },
    )
    assert response.status_code == 200
    return str(response.json()["id"])


async def _fetch(
    client: AsyncClient, headers: dict[str, str], connector_id: str, **body: Any
) -> Any:
    return await client.post(
        f"{BASE}/{connector_id}/fetch", headers=headers, json=body
    )


async def test_returns_columns_and_rows(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="pg_catalog.pg_class",
        limit=5,
    )

    assert response.status_code == 200
    body = response.json()
    assert [column["name"] for column in body["columns"]]
    assert all("data_type" not in column for column in body["columns"])
    assert len(body["rows"]) == 5
    assert body["has_more"] is True
    assert body["export_supported"] is True
    assert body["export_reason"] is None
    assert "data_type" not in body
    assert "sortable" not in body
    assert "filterable" not in body


async def test_fetch_reuses_the_exact_page_and_refresh_bypasses_it(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)
    body = {"node_id": "pg_catalog.pg_class", "limit": 3}

    first = await client.post(
        f"{BASE}/{connector_id}/fetch",
        headers=normal_user_token_headers,
        json=body,
    )
    second = await client.post(
        f"{BASE}/{connector_id}/fetch",
        headers=normal_user_token_headers,
        json=body,
    )
    refreshed = await client.post(
        f"{BASE}/{connector_id}/fetch",
        headers=normal_user_token_headers,
        params={"refresh": True},
        json=body,
    )

    assert first.headers["x-data-cache"] == "miss"
    assert second.headers["x-data-cache"] == "hit"
    assert refreshed.headers["x-data-cache"] == "refreshed"
    assert first.json() == second.json() == refreshed.json()


async def test_sorting_and_paging_are_applied(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)
    sort = [{"column": "oid", "descending": False}]

    first = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="pg_catalog.pg_class",
        limit=3,
        sort=sort,
    )
    second = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="pg_catalog.pg_class",
        limit=3,
        offset=3,
        sort=sort,
    )

    assert first.json()["rows"] != second.json()["rows"]


async def test_unknown_column_is_rejected_with_422(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="public.connector",
        sort=[{"column": "no_such_column"}],
    )

    assert response.status_code == 422


async def test_injection_through_a_column_name_is_rejected(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="public.connector",
        filters=[
            {"column": 'id"; DROP TABLE connector; --', "op": "eq", "value": 1}
        ],
    )

    assert response.status_code == 422


async def test_unknown_operator_is_rejected(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="public.connector",
        filters=[{"column": "id", "op": "; DROP TABLE connector --", "value": 1}],
    )

    assert response.status_code == 422


@pytest.mark.parametrize(
    ("node_id", "filters"),
    [
        (
            "pg_catalog.pg_class",
            [{"column": "oid", "op": "eq", "value": "not-a-number"}],
        ),
        (
            "public.connector",
            [{"column": "enabled", "op": "eq", "value": "yes"}],
        ),
        (
            "public.connector",
            [{"column": "updated_at", "op": "eq", "value": "not-a-datetime"}],
        ),
        (
            "pg_catalog.pg_class",
            [{"column": "oid", "op": "contains", "value": "1"}],
        ),
    ],
)
async def test_invalid_filter_is_a_safe_422(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    node_id: str,
    filters: list[dict[str, str]],
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id=node_id,
        filters=filters,
    )

    assert response.status_code == 422
    assert "psycopg" not in response.text
    assert "password" not in response.text


async def test_limit_above_the_maximum_is_rejected(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="public.connector",
        limit=5000,
    )

    assert response.status_code == 422


async def test_unknown_relation_returns_502(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="public.no_such_table",
    )

    assert response.status_code == 502
    assert response.json()["detail"]["error_kind"] == "config"


async def test_foreign_connector_returns_404(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
) -> None:
    connector_id = await _create_connector(client, superuser_token_headers)

    response = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="public.connector",
    )

    assert response.status_code == 404


async def test_unauthenticated_request_is_rejected(client: AsyncClient) -> None:
    response = await client.post(
        f"{BASE}/{uuid.uuid4()}/fetch", json={"node_id": "public.connector"}
    )

    assert response.status_code == 401


@pytest.mark.usefixtures("isolated_registry")
async def test_adapter_without_fetch_support_returns_501(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    from pydantic import BaseModel

    from app.adapters import registry
    from app.adapters.protocol import ConnectionCheckResult

    class PingOptions(BaseModel):
        url: str

    class PingAdapter:
        def __init__(
            self, options: PingOptions, _context: registry.AdapterContext
        ) -> None:
            self.options = options

        async def check_connection(self) -> ConnectionCheckResult:
            return ConnectionCheckResult(ok=True, message="pong", latency_ms=1)

    registry.register(
        name="ping",
        title="Ping",
        category="sql",
        description="A source that can only be reached.",
        options_schema=PingOptions,
        adapter_class=PingAdapter,
    )(PingAdapter)

    created = await client.post(
        f"{BASE}/",
        headers=normal_user_token_headers,
        json={
            "name": f"ping fetch {uuid.uuid4()}",
            "adapter_type": "ping",
            "options": {"url": "https://example.com"},
        },
    )
    assert created.status_code == 200

    response = await _fetch(
        client,
        normal_user_token_headers,
        created.json()["id"],
        node_id="anything",
    )

    assert response.status_code == 501


# --- what a relation offers to do to its rows (D70) --------------------------


async def _run_row_command(
    client: AsyncClient,
    headers: dict[str, str],
    connector_id: str,
    node_id: str,
    name: str,
    keys: list[str],
) -> Any:
    return await client.post(
        f"{BASE}/{connector_id}/rows/command",
        headers=headers,
        json={"node_id": node_id, "name": name, "keys": keys},
    )


async def test_a_report_says_how_often_it_is_worth_reading_again(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    processes = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="pg_dataplayer.processes",
        limit=5,
    )
    table = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="pg_catalog.pg_class",
        limit=5,
    )

    assert processes.json()["refresh_seconds"] == 5
    assert table.json()["refresh_seconds"] is None


async def test_a_report_carries_the_commands_over_its_rows(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    processes = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="pg_dataplayer.processes",
        limit=5,
    )
    table = await _fetch(
        client,
        normal_user_token_headers,
        connector_id,
        node_id="pg_catalog.pg_class",
        limit=5,
    )

    offered = processes.json()["row_commands"]
    assert [command["name"] for command in offered] == [
        "cancel_query",
        "terminate_backend",
    ]
    assert all(command["identified_by"] == "pid" for command in offered)
    assert table.json()["row_commands"] == []


async def test_a_row_command_the_node_does_not_offer_is_not_found(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    """Resolved through what the node offers, never through the vocabulary."""
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _run_row_command(
        client,
        normal_user_token_headers,
        connector_id,
        "pg_catalog.pg_class",
        "terminate_backend",
        ["1"],
    )

    assert response.status_code == 404


async def test_a_row_command_reports_what_it_would_not_do(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _run_row_command(
        client,
        normal_user_token_headers,
        connector_id,
        "pg_dataplayer.processes",
        "cancel_query",
        ["2147483647"],
    )

    assert response.status_code == 200
    body = response.json()
    assert body["done"] == 0
    assert body["refused"] == ["2147483647 is no longer running"]


async def test_more_keys_than_the_route_takes_are_refused(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await _run_row_command(
        client,
        normal_user_token_headers,
        connector_id,
        "pg_dataplayer.processes",
        "cancel_query",
        [str(pid) for pid in range(501)],
    )

    assert response.status_code == 422


async def test_a_source_without_row_commands_answers_501(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    created = await client.post(
        f"{BASE}/",
        headers=normal_user_token_headers,
        json={
            "name": f"files {uuid.uuid4()}",
            "adapter_type": "file",
            "options": {},
        },
    )
    assert created.status_code == 200

    response = await _run_row_command(
        client,
        normal_user_token_headers,
        str(created.json()["id"]),
        "",
        "cancel_query",
        ["1"],
    )

    assert response.status_code == 501


# --- reviewed actions over picked rows (D209) --------------------------------


async def test_picked_rows_resolve_only_what_the_relation_offers(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    # An ordinary report offers nothing over its picked rows, so nothing resolves.
    processes = await _fetch(
        client, normal_user_token_headers, connector_id, node_id="pg_dataplayer.processes", limit=5,
    )
    assert processes.status_code == 200
    assert processes.json()["picked_rows_actions"] == []
    response = await client.post(
        f"{BASE}/{connector_id}/rows/picked",
        headers=normal_user_token_headers,
        json={
            "node_id": "pg_dataplayer.processes",
            "action": "timescale_drop_chunks",
            "keys": [["_timescaledb_internal", "_hyper_1_1_chunk"]],
        },
    )
    assert response.status_code == 404


async def test_the_application_connection_is_not_held_while_the_source_reads(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    # A slow source once held a connection of this application's pool for the
    # whole read, so fifteen of them stalled every other request.
    from app.adapters.postgres.adapter import PostgresAdapter
    from app.core.db import engine

    connector_id = await _create_connector(client, normal_user_token_headers)
    before = engine.pool.checkedout()  # type: ignore[attr-defined]  # QueuePool, not the Pool base
    during: list[int] = []
    original = PostgresAdapter.fetch

    async def watched(self: PostgresAdapter, request: Any) -> Any:
        during.append(engine.pool.checkedout())  # type: ignore[attr-defined]  # as above
        return await original(self, request)

    monkeypatch.setattr(PostgresAdapter, "fetch", watched)

    response = await client.post(
        f"{BASE}/{connector_id}/fetch",
        headers=normal_user_token_headers,
        params={"refresh": True},
        json={"node_id": "pg_catalog.pg_class", "limit": 3},
    )

    assert response.status_code == 200
    assert during == [before]


async def test_a_reports_rows_arrive_as_cards_laid_out_by_the_source(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    """D543: the roles report names its title and gathers its flags."""
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await client.post(
        f"{BASE}/{connector_id}/row-cards",
        headers=normal_user_token_headers,
        json={
            "node_id": "pg_dataplayer.roles",
            "limit": 3,
            "filters": [{"column": "superuser", "op": "eq", "value": "true"}],
        },
    )

    assert response.status_code == 200
    body = response.json()
    assert body["offset"] == 0
    assert body["items"]
    card = body["items"][0]
    assert card["kind"] == "view"
    labels = [field["label"] for field in card["blocks"][0]["fields"]]
    assert labels[0] == "Privileges"
    assert "Superuser" not in labels
    privileges = card["blocks"][0]["fields"][0]["value"]
    assert "superuser" in privileges["items"]


async def test_cards_and_the_table_are_one_page(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)
    body = {"node_id": "pg_dataplayer.settings", "limit": 4, "offset": 8, "sort": [{"column": "name"}]}

    table = await _fetch(client, normal_user_token_headers, connector_id, **body)
    cards = await client.post(
        f"{BASE}/{connector_id}/row-cards", headers=normal_user_token_headers, json=body
    )

    assert cards.status_code == 200
    name_at = [column["name"] for column in table.json()["columns"]].index("name")
    assert [card["header"]["title"] for card in cards.json()["items"]] == [
        row[name_at] for row in table.json()["rows"]
    ]
    assert cards.json()["offset"] == 8
    assert cards.json()["has_more"] is True


async def test_cards_of_a_column_the_node_does_not_have_are_refused(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await client.post(
        f"{BASE}/{connector_id}/row-cards",
        headers=normal_user_token_headers,
        json={"node_id": "pg_dataplayer.roles", "sort": [{"column": "nope"}]},
    )

    assert response.status_code == 422


async def test_cards_carry_the_commands_over_their_rows(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    """D543: a card offers what its row offers in the grid (D70)."""
    connector_id = await _create_connector(client, normal_user_token_headers)

    response = await client.post(
        f"{BASE}/{connector_id}/row-cards",
        headers=normal_user_token_headers,
        json={"node_id": "pg_dataplayer.processes", "limit": 5},
    )

    assert response.status_code == 200
    body = response.json()
    assert [command["name"] for command in body["row_commands"]] == [
        "cancel_query",
        "terminate_backend",
    ]
    assert len(body["row_keys"]) == len(body["items"])
    assert all(set(keys) == {"pid"} and keys["pid"] for keys in body["row_keys"])
