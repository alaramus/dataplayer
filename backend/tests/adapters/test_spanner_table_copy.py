"""Spanner tables copied between databases of either dialect (D182, D534)."""

import uuid
from collections.abc import AsyncIterator

import pytest

from app.adapters.fetch import FetchRequest
from app.adapters.resources import Pooling, ResourceStore
from app.adapters.spanner.adapter import SpannerAdapter
from app.adapters.spanner.ids import database_id, schema_id, table_id
from app.adapters.spanner.options import SpannerEmulator
from app.adapters.table_copy import CopyLoad, TableCopyRequest, TableCopyTarget
from tests.adapters.spanner_stand import Stand, spanner_stand  # noqa: F401 - the fixture


def _adapter(stand: Stand, database: str = "") -> SpannerAdapter:
    return SpannerAdapter(
        SpannerEmulator(endpoint=stand.url, project=stand.project, instance=stand.instance, database=database),
        pooling=Pooling(store=ResourceStore(max_entries=4, max_idle_seconds=600), connector_id=uuid.uuid4()),
    )


async def _carry(source: SpannerAdapter, destination: SpannerAdapter, request: TableCopyRequest, broken: bool = False) -> dict[str, int]:
    arrived: dict[str, int] = {}

    async def note(load: CopyLoad, rows: int, size: int) -> None:
        del size
        arrived[load.name] = rows

    async with source.reading_tables() as reading:

        async def rows_of(load: CopyLoad) -> AsyncIterator[bytes]:
            async for chunk in reading.rows(load.node_id, load.columns):
                yield chunk
            if broken:
                yield b'{"not": "a row"}\n'

        await destination.carry_table_copy(request, rows_of, note)
    return arrived


async def _count(adapter: SpannerAdapter, node_id: str) -> int:
    return len((await adapter.fetch(FetchRequest(node_id=node_id, limit=1000))).rows)


def _suffix() -> str:
    return uuid.uuid4().hex[:6]


async def test_google_tables_arrive_in_postgres_with_their_rows_keys_and_indexes(spanner_stand: Stand) -> None:  # noqa: F811
    source = _adapter(spanner_stand, spanner_stand.google)
    destination = _adapter(spanner_stand, spanner_stand.postgres)
    ids = [table_id(spanner_stand.instance, spanner_stand.google, "", name) for name in ("Singers", "Albums", "Concerts")]
    singers, albums, concerts = await source.describe_for_copy(ids)
    assert "the computed column FullName" in singers.left_behind and "interleaving in Singers" in albums.left_behind
    assert [link.name for link in concerts.links] == ["FK_ConcertSinger"]
    suffix = _suffix()
    place = database_id(spanner_stand.instance, spanner_stand.postgres)
    names = await destination.free_table_names(place, ["singers", f"albums{suffix}"])
    assert names == ["singers_copy", f"albums{suffix}"]
    request = TableCopyRequest(
        dialect=source.table_copy_dialect,
        place_node_id=place,
        same_database=False,
        tables=[
            TableCopyTarget(table=singers, name=f"singers{suffix}"),
            TableCopyTarget(table=albums, name=f"albums{suffix}"),
            TableCopyTarget(table=concerts, name=f"concerts{suffix}", links={"FK_ConcertSinger": "copy"}),
        ],
    )
    plan = await destination.plan_table_copy(request)
    assert not plan.problems
    created = plan.statements[0].sql
    assert '"Price" numeric' in created and '"Tags" character varying(64)[]' in created and "PRIMARY KEY (\"SingerId\")" in created
    assert any(one.stage == "after" and "REFERENCES" in one.sql and f'"singers{suffix}"' in one.sql for one in plan.statements)
    expected = {f"{stem}{suffix}": await _count(source, node) for stem, node in zip(("singers", "albums", "concerts"), ids, strict=True)}
    assert await _carry(source, destination, request) == expected
    original = await source.fetch(FetchRequest(node_id=ids[0], limit=10))
    copied = await destination.fetch(
        FetchRequest(node_id=table_id(spanner_stand.instance, spanner_stand.postgres, "public", f"singers{suffix}"), limit=10)
    )
    keep = [column.name for column in copied.columns]
    by_name = [column.name for column in original.columns]
    assert [[row[by_name.index(name)] for name in keep] for row in original.rows] == copied.rows
    model = await destination.relation_model(table_id(spanner_stand.instance, spanner_stand.postgres, "public", f"albums{suffix}"))
    assert [index.name for index in model.indexes if not index.primary] == [f"AlbumsByTitle_albums{suffix}"]
    concerts_model = await destination.relation_model(
        table_id(spanner_stand.instance, spanner_stand.postgres, "public", f"concerts{suffix}")
    )
    assert [constraint.kind for constraint in concerts_model.constraints if constraint.kind == "foreign_key"] == ["foreign_key"]


async def test_postgres_tables_arrive_in_a_google_schema(spanner_stand: Stand) -> None:  # noqa: F811
    source = _adapter(spanner_stand, spanner_stand.postgres)
    destination = _adapter(spanner_stand, spanner_stand.google)
    [singers] = await source.describe_for_copy([table_id(spanner_stand.instance, spanner_stand.postgres, "public", "singers")])
    name = f"Back{_suffix()}"
    request = TableCopyRequest(
        dialect=source.table_copy_dialect,
        place_node_id=schema_id(spanner_stand.instance, spanner_stand.google, "shop"),
        same_database=False,
        tables=[TableCopyTarget(table=singers, name=name)],
    )
    plan = await destination.plan_table_copy(request)
    assert not plan.problems and plan.statements[0].sql.startswith(f"CREATE TABLE `shop`.`{name}`")
    assert "`price` NUMERIC" in plan.statements[0].sql and "`info` JSON" in plan.statements[0].sql
    original = await source.fetch(FetchRequest(node_id=singers.node_id, limit=1000))
    assert await _carry(source, destination, request) == {name: len(original.rows)}
    page = await destination.fetch(FetchRequest(node_id=table_id(spanner_stand.instance, spanner_stand.google, "shop", name), limit=1000))
    assert [row[0] for row in page.rows] == [row[0] for row in original.rows]
    # A database for a place stands for its default schema, which is part of
    # the id the catalog lists a table under (D536).
    google = database_id(spanner_stand.instance, spanner_stand.google)
    assert await destination.copied_node_id(google, name) == table_id(spanner_stand.instance, spanner_stand.google, "", name)


async def test_a_failed_copy_leaves_nothing_behind(spanner_stand: Stand) -> None:  # noqa: F811
    source = _adapter(spanner_stand, spanner_stand.google)
    destination = _adapter(spanner_stand, spanner_stand.google)
    [items] = await source.describe_for_copy([table_id(spanner_stand.instance, spanner_stand.google, "shop", "Items")])
    name = f"Broken{_suffix()}"
    place = database_id(spanner_stand.instance, spanner_stand.google)
    request = TableCopyRequest(
        dialect=source.table_copy_dialect, place_node_id=place, same_database=True, tables=[TableCopyTarget(table=items, name=name)]
    )
    with pytest.raises(ValueError, match="Spanner's JSON"):
        await _carry(source, destination, request, broken=True)
    assert name not in {node.name for node in await destination.list_children(place)}


async def test_a_plan_says_what_cannot_be_made(spanner_stand: Stand) -> None:  # noqa: F811
    source = _adapter(spanner_stand, spanner_stand.google)
    view, singers = await source.describe_for_copy(
        [
            table_id(spanner_stand.instance, spanner_stand.google, "", "SingerNames"),
            table_id(spanner_stand.instance, spanner_stand.google, "", "Singers"),
        ]
    )
    assert view.refusal == "A view is not copied"
    plan = await source.plan_table_copy(
        TableCopyRequest(
            dialect=source.table_copy_dialect,
            place_node_id=database_id(spanner_stand.instance, spanner_stand.google),
            same_database=True,
            tables=[TableCopyTarget(table=view, name="V2"), TableCopyTarget(table=singers, name="singers")],
        )
    )
    assert [problem.kind for problem in plan.problems] == ["invalid", "conflict"]
