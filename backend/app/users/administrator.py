"""The installation's one administrator, above every superuser (D549).

Whoever claims the installation with the code from the log (D546) becomes it.
A superuser manages accounts as before, but not the administrator's and not
the server's settings; the role moves only when the administrator hands it on,
or from a shell on the machine:

    docker compose exec backend python -m app.users.administrator someone@example.com
"""

import asyncio
import logging
import sys

from sqlmodel import col, select, update
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.db import async_session_maker, loop_factory
from app.core.problems import Problem
from app.users.models import User

logger = logging.getLogger(__name__)


async def current(session: AsyncSession) -> User | None:
    found = await session.exec(select(User).where(col(User.is_admin).is_(True)))
    return found.first()


def protect(actor: User, target: User) -> None:
    """Refuse a superuser's command about the administrator's account."""
    if target.is_admin and actor.id != target.id:
        raise Problem(403, "users.administrator_protected")


def can_become(user: User) -> bool:
    # Somebody who cannot sign in would leave the installation without one.
    return user.is_active and user.password_set


async def hand_over(session: AsyncSession, to: User) -> None:
    """Make `to` the administrator; the one before stays a superuser."""
    if not can_become(to):
        raise Problem(409, "users.cannot_become_administrator")
    # Statements rather than attributes: a User the session read before the
    # role last moved still says what it said then, and setting is_admin on it
    # to what it already holds writes nothing.
    await session.exec(
        update(User)
        .where(col(User.is_admin).is_(True), col(User.id) != to.id)
        .values(is_admin=False)
        .execution_options(synchronize_session="fetch")
    )
    await session.exec(
        update(User)
        .where(col(User.id) == to.id)
        .values(is_admin=True, is_superuser=True)
        .execution_options(synchronize_session="fetch")
    )
    await session.commit()
    await session.refresh(to)


async def _main(email: str) -> int:
    async with async_session_maker() as session:
        user = (await session.exec(select(User).where(User.email == email))).first()
        if user is None:
            logger.error("No account with the email %s", email)
            return 1
        try:
            await hand_over(session, user)
        except Problem:
            logger.error(
                "%s cannot become the administrator: the account is switched off "
                "or has no password yet",
                email,
            )
            return 1
    logger.info("%s is the administrator now", email)
    return 0


def main(argv: list[str]) -> int:
    if len(argv) != 2:
        logger.error("usage: python -m app.users.administrator EMAIL")
        return 2
    return asyncio.run(_main(argv[1]), loop_factory=loop_factory)


if __name__ == "__main__":
    logging.basicConfig(level=logging.INFO)
    raise SystemExit(main(sys.argv))
