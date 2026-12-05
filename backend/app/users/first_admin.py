"""The first administrator, claimed in the browser with a code from the log (D546).

An installation with no account yet makes a code when the backend starts and
writes it to its log. Whoever reads the log can reach the machine, so typing
the code proves what "the first person to open the page" cannot: that the
person claiming the installation is the one who started it.
"""

import asyncio
import hmac
import logging
import secrets

from fastapi import Request
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.users.models import User

logger = logging.getLogger(__name__)

# No 0, O, 1 or I: the code is read off a terminal and typed by hand.
ALPHABET = "ABCDEFGHJKLMNPQRSTUVWXYZ23456789"
# Twelve characters of thirty-two: sixty bits, beyond guessing through a form.
GROUPS = 3
GROUP_LENGTH = 4


def new_code() -> str:
    groups = (
        "".join(secrets.choice(ALPHABET) for _ in range(GROUP_LENGTH))
        for _ in range(GROUPS)
    )
    return "-".join(groups)


def _plain(code: str) -> str:
    """What was meant, whatever dashes, spaces or case it was typed with."""
    return "".join(ch for ch in code.upper() if ch.isalnum())


class FirstAdmin:
    """The code while the installation waits for its first account.

    Held in memory: the backend is one process (D124), and a restart writes a
    new code to the log rather than keeping an old one anywhere.
    """

    def __init__(self) -> None:
        self._code: str | None = None
        # One claim at a time, so two people typing the code at once do not
        # both become administrators.
        self.lock = asyncio.Lock()

    @property
    def waiting(self) -> bool:
        return self._code is not None

    def open(self) -> str:
        self._code = new_code()
        return self._code

    def close(self) -> None:
        self._code = None

    def accepts(self, typed: str) -> bool:
        if self._code is None:
            return False
        return hmac.compare_digest(_plain(typed), _plain(self._code))


async def anyone_exists(session: AsyncSession) -> bool:
    return (await session.exec(select(User.id).limit(1))).first() is not None


async def prepare(session: AsyncSession) -> FirstAdmin:
    """Open the claim when there is nobody yet, and say the code in the log."""
    first = FirstAdmin()
    if not await anyone_exists(session):
        code = first.open()
        # Its own lines, so it stands out of a scrolling log; no word the log's
        # masking reads as a secret's name (D184), or it would print ***.
        logger.warning("=" * 60)
        logger.warning("No administrator yet. Open DataPlayer in a browser and")
        logger.warning("enter this setup code to become its administrator:")
        logger.warning("    %s", code)
        logger.warning("=" * 60)
    return first


def get_first_admin(request: Request) -> FirstAdmin:
    first = request.app.state.first_admin
    if not isinstance(first, FirstAdmin):
        raise RuntimeError("The application was started without the first-admin claim")
    return first
