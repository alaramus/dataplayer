"""Pages of an API that pages only by tokens (D498, D506).

The token of the page after each one read is kept per question (its filter,
order and size), so a deeper page walks from the nearest one kept. An API may
answer short pages, so where a page begins is counted in items read, not in
pages. Shared by Cloud Logging, CloudWatch Logs and CloudTrail.
"""

from collections import OrderedDict
from collections.abc import Awaitable, Callable, Hashable

# One page of the API: asked for `size` items after `token` (empty for the
# first), it answers the items and the token of the page after, empty at the end.
type Page[T] = Callable[[int, str], Awaitable[tuple[list[T], str]]]


class Tokens:
    """The token of the page after each one read, per question."""

    def __init__(self, kept: int = 256) -> None:
        self._kept: OrderedDict[tuple[Hashable, int, int], str] = OrderedDict()
        self._at_most = kept

    def nearest(self, question: Hashable, size: int, offset: int) -> tuple[int, str]:
        best = (0, "")
        for (asked, step, at), token in self._kept.items():
            if (asked, step) == (question, size) and best[0] < at <= offset:
                best = (at, token)
        return best

    def keep(self, question: Hashable, size: int, at: int, token: str) -> None:
        key = (question, size, at)
        self._kept[key] = token
        self._kept.move_to_end(key)
        while len(self._kept) > self._at_most:
            self._kept.popitem(last=False)


async def walk[T](
    tokens: Tokens, question: Hashable, offset: int, size: int, page: Page[T]
) -> tuple[list[T], bool]:
    """The items of the page at `offset`, and whether more follow."""
    at, token = tokens.nearest(question, size, offset)
    rows: list[T] = []
    ended = False
    # Walk to the page asked.
    while at < offset and not ended:
        found, token = await page(size, token)
        if at + len(found) > offset:
            rows = found[offset - at :]
        at += len(found)
        ended = not token
        if token and at <= offset:
            tokens.keep(question, size, at, token)
    # Then fill it.
    first = at == offset and not rows and not ended
    while (first or (token and not ended)) and len(rows) < size:
        found, token = await page(size - len(rows), token)
        rows += found
        first = False
        ended = not token
    if token:
        tokens.keep(question, size, offset + min(len(rows), size), token)
    return rows[:size], bool(token) or len(rows) > size
