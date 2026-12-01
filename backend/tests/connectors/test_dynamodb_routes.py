"""A DynamoDB connection through the routes a screen calls (D511–D513).

The adapter is tested on its own in tests/adapters/test_dynamodb_*.py; this is
DynamoDB Local reached the way the catalog, the grid and the details panel
reach it.
"""

import uuid
from typing import Any

from httpx import AsyncClient

from app.core.config import settings
from tests.adapters.dynamodb_stand import Stand

BASE = f"{settings.API_V1_STR}/connectors"


async def test_a_local_connection_is_checked_browsed_read_and_described(
    client: AsyncClient, normal_user_token_headers: dict[str, str], stand: Stand
) -> None:
    orders = stand.orders()
    headers = normal_user_token_headers
    made = await client.post(
        f"{BASE}/",
        headers=headers,
        json={
            "name": f"dynamodb {uuid.uuid4()}",
            "adapter_type": "dynamodb",
            "options": {"auth_method": "local", "endpoint": stand.url},
        },
    )
    assert made.status_code == 200, made.text
    connector = made.json()["id"]

    async def get(path: str, **params: Any) -> Any:
        response = await client.get(f"{BASE}/{connector}/{path}", headers=headers, params=params)
        assert response.status_code == 200, response.text
        return response.json()

    async def post(path: str, body: dict[str, Any]) -> Any:
        response = await client.post(f"{BASE}/{connector}/{path}", headers=headers, json=body)
        assert response.status_code == 200, response.text
        return response.json()

    assert (await post("check", {}))["ok"]
    assert orders in [node["name"] for node in await get("catalog")]

    page = await post(
        "fetch",
        {"node_id": orders, "limit": 3, "filters": [{"column": "customer", "op": "eq", "value": "c2"}]},
    )
    assert [row[1] for row in page["rows"]] == ["2", "5", "8"]
    assert page["has_more"] is True
    assert page["cost"]["note"].startswith("Queried by the key")

    refused = await client.post(
        f"{BASE}/{connector}/fetch", headers=headers, json={"node_id": orders, "sort": [{"column": "total"}]}
    )
    assert refused.status_code == 422, refused.text

    model = await post("relation-models", {"node_ids": [orders]})
    assert model["models"][0]["row_estimate"] == 25
    tree = await post("content", {"node_id": orders, "representation": "tree"})
    assert tree["kind"] == "json"

    # Cards only when asked for, built by rules from DynamoDB's JSON (D525).
    plain = await post("documents", {"node_id": orders, "limit": 2})
    assert all(item["view"] is None for item in plain["items"])
    drawn = await post("documents", {"node_id": orders, "limit": 2, "cards": True})
    for item in drawn["items"]:
        assert item["view"]["kind"] == "view"
        assert item["view"]["header"]["title"] == item["title"]
        assert item["text"] and item["value"] is not None


async def test_a_local_endpoint_must_be_an_address(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    made = await client.post(
        f"{BASE}/",
        headers=normal_user_token_headers,
        json={
            "name": f"dynamodb {uuid.uuid4()}",
            "adapter_type": "dynamodb",
            "options": {"auth_method": "local", "endpoint": "http://user:secret@host:8000/path"},
        },
    )
    assert made.status_code == 422, made.text
    assert "secret" not in made.text
