"""Telling the administrator an ask arrived, and the asker that it was declined.

The topic lives here rather than in ``app/realtime`` for the reason the health
one lives with connectors: the transport carries it without knowing what it is
(D18). Registration at the bottom of this file is all the socket learns.

Nothing is remembered between deliveries. An ask is a durable row and the
screens read it; this only saves somebody from having to look. What is missed
while offline is still in the table.

A fulfilled ask is not announced: the store being there is visible to the
asker the next time the dashboards are read, and announcing it from the two
ways the setting is written — a request and a job — would need a second path
for the same fact (D554).
"""

import asyncio
import uuid
from typing import Literal

from pydantic import BaseModel

from app.realtime.topics import Subscriber, TopicSet, UnknownTopic, register

NAME = "metrics.store_requests"


class StoreRequestEvent(BaseModel):
    """One thing that happened to an ask to set the store up.

    `asked` goes to the administrator, `answered` to the person who asked. The
    person is named in both, because a notification that cannot say who it is
    about is not worth showing.
    """

    kind: Literal["asked", "answered"]
    request_id: uuid.UUID
    # Who asked, for the administrator; who declined, for the asker.
    person: str
    outcome: Literal["declined"] | None = None


class StoreRequestsTopic:
    """Fan-out to the sockets of one user.

    Per user rather than per socket, like every topic here: somebody with two
    tabs open is one person and hears once in each of them.
    """

    def __init__(self) -> None:
        self._subscribers: dict[uuid.UUID, set[Subscriber]] = {}
        self._lock = asyncio.Lock()

    async def subscribe(self, subscriber: Subscriber) -> None:
        async with self._lock:
            self._subscribers.setdefault(subscriber.user_id, set()).add(subscriber)

    async def unsubscribe(self, subscriber: Subscriber) -> None:
        async with self._lock:
            watching = self._subscribers.get(subscriber.user_id)
            if watching is None:
                return
            watching.discard(subscriber)
            if not watching:
                del self._subscribers[subscriber.user_id]

    async def aclose(self) -> None:
        async with self._lock:
            self._subscribers.clear()

    async def publish(self, user_id: uuid.UUID, event: StoreRequestEvent) -> None:
        async with self._lock:
            watching = list(self._subscribers.get(user_id, ()))
        for subscriber in watching:
            await subscriber.deliver(NAME, event)


async def announce(topics: TopicSet, user_id: uuid.UUID, event: StoreRequestEvent) -> None:
    """Tell one person, if they are listening.

    Nothing happens if they are not, and nothing is queued: the row in the
    database is the record, and this is only the tap on the shoulder.
    """
    try:
        topic = topics.get(NAME)
    except UnknownTopic:
        return
    if not isinstance(topic, StoreRequestsTopic):
        return
    await topic.publish(user_id, event)


register(NAME, StoreRequestsTopic)
