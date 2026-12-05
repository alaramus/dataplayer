"""The parts of a declared reference that need no database (D106)."""

import uuid
from collections.abc import Callable

from app.connectors.declared import (
    DeclaredReference,
    ReferenceEnd,
    _DrawnNodes,
    end_of,
    fingerprint,
    issued_name,
    other,
    parse_name,
)


def _end(connector: uuid.UUID, node: str, column: str) -> ReferenceEnd:
    return ReferenceEnd(connector_id=connector, node_id=node, column=column)


def test_a_name_issued_here_parses_back_to_its_reference_and_end() -> None:
    reference_id = uuid.uuid4()

    assert parse_name(issued_name(reference_id, "a")) == (reference_id, "a")
    assert parse_name(issued_name(reference_id, "b")) == (reference_id, "b")


def test_a_name_a_source_could_have_issued_is_not_one_of_ours() -> None:
    """The prefix is what makes recognising one a lookup and not a guess."""
    assert parse_name("customers_region_fkey") is None
    assert parse_name(f"declared_{uuid.uuid4()}:a") is None


def test_a_name_that_is_not_a_reference_of_ours_parses_to_nothing() -> None:
    assert parse_name("declared:not-a-uuid:a") is None
    assert parse_name(f"declared:{uuid.uuid4()}") is None
    assert parse_name(f"declared:{uuid.uuid4()}:c") is None


def test_the_pair_is_the_same_whichever_way_round_it_was_drawn() -> None:
    first = _end(uuid.UUID(int=1), "public.regions", "code")
    second = _end(uuid.UUID(int=2), "regions.csv", "code")

    assert fingerprint(first, second) == fingerprint(second, first)


def test_a_different_column_is_a_different_pair() -> None:
    connector = uuid.UUID(int=1)
    other_connector = uuid.UUID(int=2)
    first = _end(connector, "public.regions", "code")

    assert fingerprint(first, _end(other_connector, "regions.csv", "code")) != (
        fingerprint(first, _end(other_connector, "regions.csv", "label"))
    )


def test_the_two_ends_are_read_off_the_row_by_letter() -> None:
    reference = DeclaredReference(
        author_id=uuid.UUID(int=9),
        a_connector_id=uuid.UUID(int=1),
        a_node_id="public.regions",
        a_column="code",
        a_label="regions",
        b_connector_id=uuid.UUID(int=2),
        b_node_id="regions.csv",
        b_column="code",
        b_label="regions.csv",
        fingerprint="x",
    )

    assert end_of(reference, "a").node_id == "public.regions"
    assert end_of(reference, other("a")).node_id == "regions.csv"
    assert end_of(reference, "b").label == "regions.csv"


class _Rows:
    def __init__(self, rows: list[tuple[uuid.UUID, str, uuid.UUID, str]]) -> None:
        self._rows = rows

    def all(self) -> list[tuple[uuid.UUID, str, uuid.UUID, str]]:
        return self._rows


class _Session:
    """Answers the one query `_DrawnNodes` asks and counts it."""

    def __init__(
        self,
        rows: list[tuple[uuid.UUID, str, uuid.UUID, str]],
        during: Callable[[], None] = lambda: None,
    ) -> None:
        self.rows = rows
        self.asked = 0
        self._during = during

    async def exec(self, _: object) -> _Rows:
        self.asked += 1
        self._during()
        return _Rows(self.rows)


AUTHOR = uuid.UUID(int=9)
NEAR = (uuid.UUID(int=1), "public.regions")
FAR = (uuid.UUID(int=2), "regions.csv")


async def test_a_node_nobody_drew_from_is_answered_without_asking_again() -> None:
    drawn = _DrawnNodes()
    session = _Session([(*NEAR, *FAR)])

    assert await drawn.any_at(session, AUTHOR, NEAR)  # type: ignore[arg-type]  # a stand-in session
    assert await drawn.any_at(session, AUTHOR, FAR)  # type: ignore[arg-type]
    assert not await drawn.any_at(session, AUTHOR, (uuid.UUID(int=1), "public.orders"))  # type: ignore[arg-type]
    assert session.asked == 1


async def test_a_new_reference_is_seen_on_the_next_page() -> None:
    drawn = _DrawnNodes()
    session = _Session([])
    assert not await drawn.any_at(session, AUTHOR, NEAR)  # type: ignore[arg-type]

    session.rows = [(*NEAR, *FAR)]
    drawn.forget(AUTHOR)

    assert await drawn.any_at(session, AUTHOR, NEAR)  # type: ignore[arg-type]


async def test_a_set_read_while_a_reference_was_drawn_is_not_kept() -> None:
    drawn = _DrawnNodes()
    # The read sees the table before the commit; the writer forgets meanwhile.
    session = _Session([], during=lambda: drawn.forget(AUTHOR))

    assert not await drawn.any_at(session, AUTHOR, NEAR)  # type: ignore[arg-type]
    session.rows = [(*NEAR, *FAR)]
    session._during = lambda: None

    assert await drawn.any_at(session, AUTHOR, NEAR)  # type: ignore[arg-type]
    assert session.asked == 2
