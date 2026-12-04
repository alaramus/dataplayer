"""Starting pipelines when their schedules come (D179).

In the pipeline runner (D538), every half minute: a schedule whose time has
come queues the Run of D177 as the pipeline's owner, and a run Run would
refuse is noted as skipped. A time that passed while the runner was off is
noted as missed when it starts again, and nothing is caught up; of the times
that passed while it could not reach the database, the newest runs late and
the others are noted as missed. The notes are rows of the pipeline's history
(D180).
"""

import logging
import uuid
from collections.abc import Callable
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from pydantic import ValidationError
from sqlmodel import col, delete, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core.config import settings as app_settings
from app.core.db import async_session_maker
from app.pipelines.models import Pipeline, PipelineContent, PipelineSwitch, content_of
from app.pipelines.runs import start_run
from app.pipelines.schedule import (
    KEPT_NOTES,
    NoteKind,
    PipelineSchedule,
    ScheduleNote,
    SchedulePublic,
    ScheduleSettings,
)
from app.pipelines.timing import next_time
from app.users.models import User

logger = logging.getLogger(__name__)

# How late a time may be when the runner comes back and still run: a restart
# takes seconds, and a night's run lost to one would be a surprise.
MISSED_AFTER = timedelta(minutes=2)
# The times between one that came late and now, noted one by one at most.
NOTED_AT_MOST = 100

# Why a time was noted as missed; no request writes them, so English (D226).
RUNNER_OFF = "the pipeline runner was off"
DATABASE_LOST = "the database could not be reached"
LATE = "a later time came before it could start"


def _utc_now() -> datetime:
    return datetime.now(UTC)


def _settings_of(row: PipelineSchedule) -> ScheduleSettings | None:
    try:
        return ScheduleSettings.model_validate(row.settings)
    except ValidationError:
        return None


def public(row: PipelineSchedule | None) -> SchedulePublic:
    if row is None:
        return SchedulePublic()
    return SchedulePublic(settings=_settings_of(row), next_at=row.next_at)


async def save(
    session: AsyncSession, pipeline_id: uuid.UUID, chosen: ScheduleSettings, now: datetime
) -> SchedulePublic:
    """Keep the owner's choice, and when it comes next from now while the
    pipeline is on (D362)."""
    row = await session.get(PipelineSchedule, pipeline_id)
    before = None if row is None else _settings_of(row)
    if row is None:
        row = PipelineSchedule(pipeline_id=pipeline_id, settings={}, counted_from=now)
    if before != chosen:
        # Changed: an interval counts from now.
        row.counted_from = now
    row.settings = chosen.model_dump(mode="json")
    switch = await session.get(PipelineSwitch, pipeline_id)
    on = switch is not None and switch.on
    row.next_at = next_time(chosen, now, row.counted_from) if on else None
    session.add(row)
    await session.commit()
    return public(row)


async def _noted(
    session: AsyncSession, pipeline_id: uuid.UUID, kind: NoteKind, at: datetime, reason: str
) -> None:
    """A time that came and started nothing, kept among the last hundred; the
    caller commits."""
    session.add(ScheduleNote(pipeline_id=pipeline_id, kind=kind, at=at, reason=reason[:512]))
    await session.flush()
    about = col(ScheduleNote.pipeline_id) == pipeline_id
    newest = (
        select(ScheduleNote.id)
        .where(about)
        .order_by(col(ScheduleNote.at).desc(), col(ScheduleNote.id).desc())
        .limit(KEPT_NOTES)
    )
    stale = list((await session.exec(
        select(ScheduleNote.id).where(about, col(ScheduleNote.id).not_in(newest.scalar_subquery()))
    )).all())
    if stale:
        await session.exec(delete(ScheduleNote).where(col(ScheduleNote.id).in_(stale)))
    logger.info(
        "Pipeline %s: the time %s was %s, because %s",
        pipeline_id, at.isoformat(timespec="minutes"), kind, reason,
    )


def _why(refused: HTTPException) -> str:
    """Why Run refused, as the schedule says it skipped. No request starts a
    scheduled run, so this and what the run writes are English (D226)."""
    if refused.status_code == 409:
        return "the previous run was still going"
    if refused.status_code == 429:
        return f"{app_settings.PIPELINE_MAX_ACTIVE} pipelines were already running"
    detail = refused.detail
    said = str(detail["message"]) if isinstance(detail, dict) and "message" in detail else "it could not start"
    said = said.removeprefix("Nothing ran: ")
    return said[:1].lower() + said[1:]


def _passed(
    chosen: ScheduleSettings, came: datetime, now: datetime, counted_from: datetime
) -> list[datetime]:
    """The schedule's times after `came` up to now, oldest first."""
    times: list[datetime] = []
    at = came
    while len(times) <= NOTED_AT_MOST * 10:
        at = next_time(chosen, at, counted_from)
        if at > now:
            break
        times.append(at)
    return times


class Scheduler:
    """What comes due, found and queued. The clock is given, so a test can
    say what time it is."""

    def __init__(self, now: Callable[[], datetime] = _utc_now) -> None:
        self._now = now

    async def settle_missed(self) -> int:
        """Note every time that passed while the runner was off, and move on."""
        now = self._now()
        async with async_session_maker() as session:
            found = await session.exec(
                select(PipelineSchedule).where(col(PipelineSchedule.next_at) < now - MISSED_AFTER)
            )
            missed = list(found.all())
            for row in missed:
                chosen = _settings_of(row)
                if chosen is None or row.next_at is None:
                    row.next_at = None
                else:
                    await _noted(session, row.pipeline_id, "missed", row.next_at, RUNNER_OFF)
                    row.next_at = next_time(chosen, now, row.counted_from)
                session.add(row)
            await session.commit()
        return len(missed)

    async def tick(self, missed_because: str = LATE) -> int:
        """Queue every run whose time has come; how many came. Where several
        times passed since the last look, the newest runs and the others are
        noted as missed `missed_because`."""
        now = self._now()
        async with async_session_maker() as session:
            found = await session.exec(
                select(PipelineSchedule.pipeline_id).where(col(PipelineSchedule.next_at) <= now)
            )
            due = list(found.all())
        for pipeline_id in due:
            await self._due(pipeline_id, now, missed_because)
        return len(due)

    async def _due(self, pipeline_id: uuid.UUID, now: datetime, missed_because: str) -> None:
        async with async_session_maker() as session:
            row = await session.get(PipelineSchedule, pipeline_id)
            pipeline = await session.get(Pipeline, pipeline_id)
            if row is None or row.next_at is None or row.next_at > now or pipeline is None:
                return
            chosen = _settings_of(row)
            owner = await session.get(User, pipeline.owner_id)
            came, counted_from = row.next_at, row.counted_from
            passed = [] if chosen is None else _passed(chosen, came, now, counted_from)
            if passed:
                for at in [came, *passed[:-1]][-NOTED_AT_MOST:]:
                    await _noted(session, pipeline_id, "missed", at, missed_because)
                came = row.next_at = passed[-1]
                session.add(row)
                await session.commit()
        skipped: str | None = None
        content = content_of(pipeline) or PipelineContent()
        # Every link runs continuously: a run would only say so (D362).
        quiet = bool(content.links) and all(link.runs == "continuous" for link in content.links)
        if chosen is not None and owner is not None and not quiet:
            # A session of its own: a refused admission rolls it back.
            async with async_session_maker() as running:
                try:
                    await start_run(running, owner, pipeline, content, scheduled_for=came)
                except HTTPException as refused:
                    skipped = _why(refused)
        async with async_session_maker() as session:
            row = await session.get(PipelineSchedule, pipeline_id)
            # Changed or switched off while it was starting: that answer stands.
            if row is None or row.next_at != came:
                return
            if skipped is not None:
                await _noted(session, pipeline_id, "skipped", came, skipped)
            row.next_at = None if chosen is None else next_time(chosen, now, counted_from)
            session.add(row)
            await session.commit()
