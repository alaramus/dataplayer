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

    assert [node["name"] for node in await get("catalog")] == ["test", "System"]
    datasets = await get("catalog", node_id=project_id("test"))
    # The emulator keeps every job's result in a dataset of its own (D489).
    assert {(node["name"], node["term"]) for node in datasets} >= {("shop", "dataset"), ("empty", "dataset")}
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
    assert model["models"][0]["column_changes_supported"] is True

    # Structure (D486): what each level offers, and the designer's plan.
    shop = dataset_id("test", "shop")
    offered = await post("actions", {"node_ids": [shop]})
    assert {item["name"] for item in offered if item["applicable"]} == {"create_table", "load_csv", "drop_dataset"}
    design = await post("table-design/options", {"node_id": shop})
    assert design["supported"] and design["engines"][0]["code"] == "plain"
    plan = await post(
        "table-design/plan",
        {
            "node_id": shop,
            "definition": {
                "name": "made",
                "columns": [{"id": "c1", "name": "id", "type": {"code": "int64"}, "not_null": True}],
            },
        },
    )
    assert plan["problems"] == [] and plan["statements"][0]["sql"].startswith("CREATE TABLE `test`.`shop`.`made`")

    queries = f"{settings.API_V1_STR}/queries/connectors/{connector}"
    profile = await client.get(f"{queries}/profile", headers=headers)
    assert profile.status_code == 200, profile.text
    assert profile.json()["parameter_syntax"] == "named_at"
    assert profile.json()["supports_cost_estimate"] is True
    assert profile.json()["supports_explain"] is True
    assert profile.json()["statement_modes"] == ["read", "auto_commit"]
    priced = await client.post(
        f"{queries}/estimate", headers=headers, json={"text": "SELECT customer FROM `test.shop.orders`"}
    )
    assert priced.status_code == 200, priced.text
    # The emulator spends nothing and is asked nothing (D489).
    assert priced.json()["question"] is None and priced.json()["refusal"] is None


async def test_a_source_that_does_not_price_queries_says_so(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    made = await client.post(
        f"{BASE}/",
        headers=normal_user_token_headers,
        json={
            "name": f"files {uuid.uuid4()}",
            "adapter_type": "file",
            "options": {},
        },
    )
    assert made.status_code == 200, made.text
    answer = await client.post(
        f"{settings.API_V1_STR}/queries/connectors/{made.json()['id']}/estimate",
        headers=normal_user_token_headers,
        json={"text": "SELECT 1"},
    )
    assert answer.status_code == 501, answer.text
