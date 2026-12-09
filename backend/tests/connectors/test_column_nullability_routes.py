import uuid
from collections.abc import AsyncGenerator
from pathlib import Path

import pyarrow as pa
import pyarrow.parquet as pq
import pytest
from httpx import AsyncClient
from pydantic import BaseModel
from sqlmodel.ext.asyncio.session import AsyncSession

from app.adapters import registry
from app.adapters.protocol import ConnectionCheckResult
from app.core.config import settings
from app.users import crud, storage
from tests.utils.database import working_postgres_options
from tests.utils.relation_fixture import make_schema, run

BASE = f"{settings.API_V1_STR}/connectors"


@pytest.fixture
async def schema() -> AsyncGenerator[str]:
    async for name in make_schema():
        yield name


async def _postgres_connector(client: AsyncClient, headers: dict[str, str]) -> str:
    response = await client.post(
        f"{BASE}/",
        headers=headers,
        json={
            "name": f"nullability {uuid.uuid4()}",
            "adapter_type": "postgres",
            "options": working_postgres_options(),
        },
    )
    assert response.status_code == 200
    return str(response.json()["id"])


async def _file_connector(client: AsyncClient, headers: dict[str, str]) -> str:
    response = await client.post(
        f"{BASE}/",
        headers=headers,
        json={
            "name": f"nullability files {uuid.uuid4()}",
            "adapter_type": "file",
            "options": {"path": "/"},
        },
    )
    assert response.status_code == 200
    return str(response.json()["id"])


@pytest.fixture
async def home(db: AsyncSession) -> Path:
    """The personal directory of the user the route tests sign in as."""
    user = await crud.get_user_by_email(session=db, email=settings.EMAIL_TEST_USER)
    assert user is not None
    home = storage.create_home(user.id)
    (home / "notes.csv").write_text("note\nx\n")
    return home


async def _ping_connector(client: AsyncClient, headers: dict[str, str]) -> str:
    """A source with no capability beyond being reachable.

    The file source changes nullability of a Parquet file since D551, so it
    cannot stand for a source that cannot change it at all.
    """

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
        headers=headers,
        json={
            "name": f"ping {uuid.uuid4()}",
            "adapter_type": "ping",
            "options": {"url": "https://example.com"},
        },
    )
    assert created.status_code == 200
    return str(created.json()["id"])


async def test_a_column_stops_requiring_a_value(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    schema: str,
) -> None:
    connector_id = await _postgres_connector(client, normal_user_token_headers)

    response = await client.patch(
        f"{BASE}/{connector_id}/columns/nullability",
        headers=normal_user_token_headers,
        json={"node_id": f"{schema}.customers", "name": "name", "nullable": True},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"kind": "changed", "name": "name", "nullable": True}


async def test_rows_in_the_way_are_answered_with_their_count(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    schema: str,
) -> None:
    """A well-formed request about data that is not ready is not an error."""
    connector_id = await _postgres_connector(client, normal_user_token_headers)
    await run(
        f"INSERT INTO {schema}.regions VALUES (1, 'EU')"  # noqa: S608 -- fixture-owned schema.
    )
    await run(
        f"INSERT INTO {schema}.customers (region_id, region_code, name) "  # noqa: S608 -- fixture-owned schema.
        "VALUES (1, 'EU', 'ann'), (1, 'EU', 'bob'), (1, 'EU', 'cai')"
    )

    response = await client.patch(
        f"{BASE}/{connector_id}/columns/nullability",
        headers=normal_user_token_headers,
        json={"node_id": f"{schema}.customers", "name": "tags", "nullable": False},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {
        "kind": "blocked",
        "name": "tags",
        "rows_without_value": 3,
        "exact": True,
    }


async def test_an_unknown_column_is_a_bad_request(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    schema: str,
) -> None:
    connector_id = await _postgres_connector(client, normal_user_token_headers)

    response = await client.patch(
        f"{BASE}/{connector_id}/columns/nullability",
        headers=normal_user_token_headers,
        json={"node_id": f"{schema}.customers", "name": "missing", "nullable": True},
    )

    assert response.status_code == 422


async def test_a_relation_that_is_gone_is_not_a_failure(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _postgres_connector(client, normal_user_token_headers)

    response = await client.patch(
        f"{BASE}/{connector_id}/columns/nullability",
        headers=normal_user_token_headers,
        json={"node_id": "public.no_such_table", "name": "x", "nullable": True},
    )

    assert response.status_code == 404


@pytest.mark.usefixtures("isolated_registry")
async def test_a_source_that_cannot_change_nullability_says_so(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    connector_id = await _ping_connector(client, normal_user_token_headers)

    response = await client.patch(
        f"{BASE}/{connector_id}/columns/nullability",
        headers=normal_user_token_headers,
        json={"node_id": "anything", "name": "note", "nullable": True},
    )

    assert response.status_code == 501


@pytest.mark.usefixtures("home")
async def test_a_delimited_file_has_no_nullability_to_change(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    """The file source has the capability (D551), but a delimited file's
    columns are all text and all may be empty: the refusal names that."""
    connector_id = await _file_connector(client, normal_user_token_headers)

    response = await client.patch(
        f"{BASE}/{connector_id}/columns/nullability",
        headers=normal_user_token_headers,
        json={"node_id": "notes.csv", "name": "note", "nullable": False},
    )

    assert response.status_code == 422
    assert "has no column nullability" in response.text


async def test_a_parquet_file_changes_nullability_through_the_route(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    home: Path,
) -> None:
    name = f"notes-{uuid.uuid4().hex}.parquet"
    pq.write_table(
        pa.table({"note": pa.array(["x", "y"], type=pa.string())}),
        home / name,
    )
    connector_id = await _file_connector(client, normal_user_token_headers)

    response = await client.patch(
        f"{BASE}/{connector_id}/columns/nullability",
        headers=normal_user_token_headers,
        json={"node_id": name, "name": "note", "nullable": False},
    )

    assert response.status_code == 200, response.text
    assert response.json() == {"kind": "changed", "name": "note", "nullable": False}
    model = await client.get(
        f"{BASE}/{connector_id}/relation-model",
        headers=normal_user_token_headers,
        params={"node_id": name},
    )
    assert model.status_code == 200, model.text
    assert model.json()["columns"][0]["nullable"] is False


async def test_requires_authentication(client: AsyncClient) -> None:
    response = await client.patch(
        f"{BASE}/{uuid.uuid4()}/columns/nullability",
        json={"node_id": "public.x", "name": "y", "nullable": True},
    )
    assert response.status_code == 401
