"""A BigQuery connection through the routes a screen calls (D480–D484).

The adapter is tested on its own in tests/adapters/test_bigquery.py; this is
the emulator reached the way the catalog, the grid and the details panel
reach it.
"""

import uuid
from typing import Any

from httpx import AsyncClient

from app.adapters.bigquery.ids import dataset_id, project_id, table_id
from app.core.config import settings
from tests.utils.services import BIGQUERY

BASE = f"{settings.API_V1_STR}/connectors"


async def test_a_connection_is_checked_browsed_read_and_described(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    endpoint = BIGQUERY.require()
    headers = normal_user_token_headers
    made = await client.post(
        f"{BASE}/",
        headers=headers,
        json={
            "name": f"bigquery {uuid.uuid4()}",
            "adapter_type": "bigquery",
            "options": {"auth": "emulator", "endpoint": endpoint, "project": "test"},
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

    check = await post("check", {})
    assert check["ok"], check

    assert [node["name"] for node in await get("catalog")] == ["test"]
    datasets = await get("catalog", node_id=project_id("test"))
    assert {(node["name"], node["term"]) for node in datasets} == {("shop", "dataset"), ("empty", "dataset")}
    tables = await get("catalog", node_id=dataset_id("test", "shop"))
    assert [node["name"] for node in tables] == ["customers", "orders"]

    orders = table_id("test", "shop", "orders")
    page = await post("fetch", {"node_id": orders, "limit": 2})
    assert [row[1] for row in page["rows"]] == ["Ada", "Brendan"]
    assert page["has_more"] is True and page["update_supported"] is False
    assert page["cost"] is None

    filtered = await post(
        "fetch", {"node_id": orders, "filters": [{"column": "paid", "op": "eq", "value": "true"}]}
    )
    assert sorted(row[1] for row in filtered["rows"]) == ["Ada", "Chiara"]
    assert filtered["cost"]["question"] is None

    refused = await client.post(
        f"{BASE}/{connector}/fetch",
        headers=headers,
        json={"node_id": orders, "sort": [{"column": "address"}]},
    )
    assert refused.status_code == 422, refused.text

    model = await post("relation-models", {"node_ids": [orders]})
    assert model["models"][0]["row_estimate"] == 3
    ddl = await post("content", {"node_id": orders, "representation": "sql"})
    assert ddl["text"].startswith("CREATE TABLE `test`.`shop`.`orders`")
