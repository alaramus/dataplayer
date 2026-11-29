"""What a query costs, said before it runs (D484).

Every query is first a dry run, which is free. Above the connection's ceiling
it is refused here; above the question threshold the person is asked with
the bytes and the price; below both it runs, and the real run carries the
ceiling as `maximumBytesBilled`. Google bills at least 10 MiB per table a
query reads and rounds up to a MiB (checked), so the estimate does too.
"""

from dataclasses import dataclass

from app.adapters.bigquery.options import BigqueryAccount, BigqueryConnection
from app.adapters.protocol import AdapterError
from app.core.translation import N_, say

MIB = 1024**2
TIB = 1024**4
LEAST_PER_TABLE = 10 * MIB


def billed(bytes_processed: int, tables: int) -> int:
    """What Google would bill for this many bytes over this many tables."""
    if bytes_processed <= 0:
        return 0
    rounded = -(-bytes_processed // MIB) * MIB
    return max(rounded, LEAST_PER_TABLE * max(tables, 1))


def size_text(size: int) -> str:
    """Bytes in decimal units, as Google's console says them."""
    amount = float(size)
    for unit in ("B", "KB", "MB", "GB", "TB"):
        if amount < 1000 or unit == "TB":
            return f"{amount:.0f} {unit}" if unit == "B" else f"{amount:.1f} {unit}"
        amount /= 1000
    return f"{size} B"


def cost_text(options: BigqueryConnection, size: int) -> str:
    """"about 3.2 GB, ≈ 0.02 USD at 6.25 USD per TiB", or bytes alone."""
    if size == 0:
        return say("nothing")
    price = options.price_per_tib if isinstance(options, BigqueryAccount) else 0.0
    if price <= 0:
        return say("about {size}", size=size_text(size))
    money = size / TIB * price
    return say(
        "about {size}, {money} USD at {price} USD per TiB",
        size=size_text(size),
        money=f"≈ {money:.2f}" if money >= 0.01 else "< 0.01",
        price=f"{price:g}",
    )


@dataclass(frozen=True)
class Judgement:
    """What the guard decided for one estimate."""

    bytes_billed: int
    # The question to ask, when the estimate is above the threshold and the
    # person has not accepted as much.
    question: str | None


PAGE_QUESTION = N_("This page is a query that would read {cost}.")
RUN_QUESTION = N_("This run would read {cost}.")
EXPORT_ASK = N_("Downloading every row would read {cost}.")
# A download cannot stop to ask, so above the threshold it is refused.
EXPORT_QUESTION = N_("Downloading every row is a query that would read {cost}; filter it more or run it in the console")


def judge(
    options: BigqueryConnection, bytes_billed: int, accepted: int | None, asking: str = PAGE_QUESTION
) -> Judgement:
    """Refuse above the ceiling; ask above the threshold unless accepted (D484)."""
    if not isinstance(options, BigqueryAccount):
        return Judgement(bytes_billed=bytes_billed, question=None)
    if bytes_billed > options.ceiling_bytes:
        raise AdapterError(
            "config",
            say(
                "The query would read {cost}, above this connection's ceiling of {ceiling}",
                cost=cost_text(options, bytes_billed),
                ceiling=size_text(options.ceiling_bytes),
            ),
        )
    if bytes_billed > options.question_bytes and (accepted is None or bytes_billed > accepted):
        return Judgement(
            bytes_billed=bytes_billed,
            question=say(asking, cost=cost_text(options, bytes_billed)),
        )
    return Judgement(bytes_billed=bytes_billed, question=None)
