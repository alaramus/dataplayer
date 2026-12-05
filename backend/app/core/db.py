import asyncio
import selectors
import sys
from collections.abc import AsyncGenerator, AsyncIterator, Sequence
from contextlib import asynccontextmanager
from typing import Annotated, Any

from fastapi import Depends
from sqlalchemy import event, func
from sqlalchemy.exc import DBAPIError, InterfaceError, OperationalError
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.orm import ORMExecuteState, Session, SessionTransaction, UOWTransaction
from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings


def loop_factory() -> asyncio.AbstractEventLoop:
    """Event loop usable by psycopg in asynchronous mode.

    On Windows Python creates a ProactorEventLoop by default, which psycopg 3
    cannot work with: it fails with InterfaceError. Inside the container
    (Linux) the factory returns an ordinary loop, so deployment is unaffected.
    """
    if sys.platform == "win32":
        return asyncio.SelectorEventLoop(selectors.SelectSelector())
    return asyncio.new_event_loop()


# Pinged before use: after the database restarts, every pooled connection is
# dead, and without the ping each would fail one statement before going.
# Sized per process (D124 keeps the backend to one); each LISTEN below holds
# one of these connections for as long as the process runs.
engine = create_async_engine(
    str(settings.DATABASE_URL),
    pool_pre_ping=True,
    pool_size=settings.DATABASE_POOL_SIZE,
    max_overflow=settings.DATABASE_POOL_MAX_OVERFLOW,
    pool_timeout=settings.DATABASE_POOL_TIMEOUT_SECONDS,
)

# expire_on_commit=False is required: otherwise touching an attribute after
# commit() triggers a lazy load, which fails in async mode.
async_session_maker = async_sessionmaker(
    engine, class_=AsyncSession, expire_on_commit=False
)


async def get_db() -> AsyncGenerator[AsyncSession]:
    async with async_session_maker() as session:
        yield session


SessionDep = Annotated[AsyncSession, Depends(get_db)]

_WROTE = "dataplayer.wrote"


@event.listens_for(Session, "after_flush")
def _flushed(session: Session, _: UOWTransaction) -> None:
    session.info[_WROTE] = True


@event.listens_for(Session, "do_orm_execute")
def _executed(state: ORMExecuteState) -> None:
    # Anything but a SELECT counts, text() included: a statement this cannot
    # read is assumed to write, which only costs keeping the connection.
    if not state.is_select:
        state.session.info[_WROTE] = True


@event.listens_for(Session, "after_transaction_end")
def _ended(session: Session, transaction: SessionTransaction) -> None:
    if transaction.parent is None:
        session.info.pop(_WROTE, None)


async def release_connection(session: AsyncSession) -> None:
    """Give the session's connection back to the pool if its transaction only read.

    For a request about to wait on something outside this database — a source,
    the network. Without it the connection taken to check who is asking stays
    checked out for the whole wait, and fifteen slow sources were enough to
    leave every other request, /users/me included, queuing for the pool.

    Commit rather than rollback: a rollback expires every loaded object, and the
    caller still reads the user and the connector it loaded. A transaction that
    wrote, flushed or not, is left alone: ending it is its owner's decision.
    """
    if session.new or session.dirty or session.deleted:
        return
    if session.sync_session.info.get(_WROTE):
        return
    if session.in_transaction():
        await session.commit()


class ListenerLost(Exception):
    """The connection a process listens on went away."""


def database_lost(failure: BaseException) -> bool:
    """Whether a failure is this application's database going away, rather
    than a statement it refused. A source's driver errors never get here: an
    adapter reduces them to its own (D2c)."""
    if isinstance(failure, (OperationalError, InterfaceError, ListenerLost, ConnectionError)):
        return True
    return isinstance(failure, DBAPIError) and failure.connection_invalidated


async def notify(session: AsyncSession, channel: str, payload: str) -> None:
    """Said on `channel` when the session's transaction commits, and not before."""
    await session.exec(select(func.pg_notify(channel, payload)))


class Notice:
    def __init__(self, channel: str, payload: str) -> None:
        self.channel = channel
        self.payload = payload


@asynccontextmanager
async def listening(channels: Sequence[str]) -> AsyncIterator[Any]:
    """A connection of its own listening on `channels`; yields an object whose
    `notices(wait)` answers the first that arrives within `wait` seconds.

    The driver's connection is reached through SQLAlchemy, so psycopg stays in
    the adapter that owns it; its notices are read with no transaction open.
    """
    async with engine.connect() as connection:
        connection = await connection.execution_options(isolation_level="AUTOCOMMIT")
        for channel in channels:
            # Channel names are this application's constants.
            await connection.exec_driver_sql(f'LISTEN "{channel}"')
        raw = await connection.get_raw_connection()
        yield _Listener(raw.driver_connection)


class _Listener:
    def __init__(self, driver: Any) -> None:
        self._driver = driver

    async def notices(self, wait: float) -> list[Notice]:
        arrived: list[Notice] = []
        try:
            async for notice in self._driver.notifies(timeout=wait, stop_after=1):
                arrived.append(Notice(str(notice.channel), str(notice.payload)))
        except Exception as failure:
            # The driver's own error, which nothing outside its adapter names.
            raise ListenerLost(type(failure).__name__) from failure
        return arrived
