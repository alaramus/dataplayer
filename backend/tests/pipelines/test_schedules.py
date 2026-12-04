"""A pipeline that runs by itself on a schedule while it is on (D179, D362)."""

import uuid
from datetime import UTC, datetime, time, timedelta
from pathlib import Path
from typing import Any
from zoneinfo import ZoneInfo

import pytest
from httpx import AsyncClient
from sqlmodel import col, select

from app.core.config import settings
from app.core.db import async_session_maker
from app.jobs import crud as job_crud
from app.jobs.models import Job
from app.pipelines.models import PipelineSwitch
from app.pipelines.record import RunRecord
from app.pipelines.schedule import PipelineSchedule, ScheduleNote
from app.pipelines.scheduler import DATABASE_LOST, Scheduler
from app.users import crud as user_crud
from tests.pipelines.canvas import BASE, Canvas, card, connector, link
from tests.utils.pipeline_runner import runner

pytestmark = pytest.mark.usefixtures("clean")

EVERY_FIVE = {"kind": "interval", "every_minutes": 5, "time_zone": "Europe/Riga"}


def _three_next_day(came: datetime) -> datetime:
    """03:00 in Riga the day after `came`: a day later on the wall clock, which
    is not 24 hours later in UTC when the clocks change in between."""
    riga = ZoneInfo("Europe/Riga")
    day = came.astimezone(riga).date() + timedelta(days=1)
    return datetime.combine(day, time(3, 0), tzinfo=riga).astimezone(UTC)


async def _put(canvas: Canvas, chosen: dict[str, Any]) -> Any:
    return await canvas.client.put(f"{BASE}/{canvas.id}/schedule", headers=canvas.headers, json=chosen)


async def _schedule(canvas: Canvas, chosen: dict[str, Any]) -> Any:
    """The schedule set on a pipeline already on, as a canvas with nothing to
    run cannot be switched on through its route."""
    async with async_session_maker() as session:
        session.add(PipelineSwitch(pipeline_id=uuid.UUID(canvas.id), on=True))
        await session.commit()
    return await _put(canvas, chosen)


async def _switch(canvas: Canvas, on: bool) -> Any:
    return await canvas.client.put(f"{BASE}/{canvas.id}/switch", headers=canvas.headers, json={"on": on})


async def _copying(client: AsyncClient, headers: dict[str, str], home: Path) -> Canvas:
    """A pipeline whose one link copies a file, keeping both names each time."""
    name = f"scheduled-{uuid.uuid4().hex}.csv"
    (home / name).write_text("id\n1\n")
    files = await connector(client, headers, "file", {"path": "/"})
    other = await connector(client, headers, "file", {"path": "/"})
    canvas = await Canvas(client, headers).make()
    source = card(files, [(name, name, "file")])
    folder = card(other, [("reports", "reports", "directory")], x=400)
    await canvas.save([source, folder], [link(source, name, folder, "reports", "file_copy", conflict="rename")])
    return canvas


async def _row(canvas: Canvas) -> PipelineSchedule:
    async with async_session_maker() as session:
        row = await session.get(PipelineSchedule, uuid.UUID(canvas.id))
        assert row is not None
        return row


async def _notes(canvas: Canvas) -> list[tuple[str, datetime, str]]:
    """What the schedule noted of the times that started nothing, oldest first."""
    async with async_session_maker() as session:
        found = await session.exec(
            select(ScheduleNote)
            .where(col(ScheduleNote.pipeline_id) == uuid.UUID(canvas.id))
            .order_by(col(ScheduleNote.at))
        )
        return [(note.kind, note.at, note.reason) for note in found.all()]


async def _runs(canvas: Canvas) -> list[Job]:
    async with async_session_maker() as session:
        found = await session.exec(select(Job).where(col(Job.subject_id) == uuid.UUID(canvas.id)))
        return list(found.all())


async def _owner() -> uuid.UUID:
    async with async_session_maker() as session:
        user = await user_crud.get_user_by_email(session=session, email=settings.EMAIL_TEST_USER)
        assert user is not None
        return user.id


def _scheduler(moment: datetime) -> Scheduler:
    return Scheduler(now=lambda: moment)


async def test_a_schedule_comes_only_while_its_pipeline_is_on_and_answers_its_owner_only(
    client: AsyncClient,
    normal_user_token_headers: dict[str, str],
    superuser_token_headers: dict[str, str],
    home: Path,
) -> None:
    canvas = await _copying(client, normal_user_token_headers, home)
    before = await client.get(f"{BASE}/{canvas.id}/schedule", headers=normal_user_token_headers)
    assert before.json() == {"settings": None, "next_at": None}
    # A scheduled link with no schedule is not switched on.
    refused = await _switch(canvas, True)
    assert refused.status_code == 422
    assert refused.json()["detail"]["code"] == "pipelines.no_schedule"

    kept = await _put(canvas, EVERY_FIVE)
    assert kept.status_code == 200, kept.text
    assert kept.json()["next_at"] is None

    started = datetime.now(UTC)
    on = await _switch(canvas, True)
    assert on.status_code == 200, on.text
    next_at = (await _row(canvas)).next_at
    assert next_at is not None
    assert timedelta(minutes=4) < next_at - started <= timedelta(minutes=5, seconds=5)
    assert on.json()["status"]["kind"] == "on"
    off = await _switch(canvas, False)
    assert off.json()["on"] is False
    assert (await _row(canvas)).next_at is None
    after = await client.get(f"{BASE}/{canvas.id}/schedule", headers=normal_user_token_headers)
    assert after.json()["settings"]["every_minutes"] == 5
    for wrong in ({**EVERY_FIVE, "every_minutes": 4}, {**EVERY_FIVE, "time_zone": "Mars/Olympus"}):
        assert (await _put(canvas, wrong)).status_code == 422
    elsewhere = await client.get(f"{BASE}/{canvas.id}/schedule", headers=superuser_token_headers)
    assert elsewhere.status_code == 404


async def test_a_schedule_that_comes_runs_the_pipeline_as_its_owner(
    client: AsyncClient, normal_user_token_headers: dict[str, str], home: Path
) -> None:
    canvas = await _copying(client, normal_user_token_headers, home)
    await _schedule(canvas, EVERY_FIVE)
    came = (await _row(canvas)).next_at
    assert came is not None

    started = await _scheduler(came + timedelta(seconds=10)).tick()

    assert started == 1
    runs = await _runs(canvas)
    assert len(runs) == 1
    await runner().finished(runs[0].id)
    async with async_session_maker() as session:
        job = await session.get(Job, runs[0].id)
        assert job is not None and job.state == "succeeded", job
        assert RunRecord.model_validate(job.parameters).scheduled_for == came
    user = await _owner()
    assert runs[0].owner_id == user
    row = await _row(canvas)
    assert row.next_at == came + timedelta(minutes=5)
    assert await _notes(canvas) == []
    # Not due again until then.
    assert await _scheduler(came + timedelta(minutes=1)).tick() == 0


async def test_a_time_that_comes_while_the_last_run_goes_is_skipped(
    client: AsyncClient, normal_user_token_headers: dict[str, str], home: Path
) -> None:
    canvas = await _copying(client, normal_user_token_headers, home)
    await _schedule(canvas, {**EVERY_FIVE, "kind": "times", "times": ["03:00"]})
    async with async_session_maker() as session:
        going = await job_crud.create(
            session, owner_id=await _owner(), kind="pipeline.run", subject_id=uuid.UUID(canvas.id), step_count=2
        )
        going.state = "running"
        session.add(going)
        await session.commit()
    came = (await _row(canvas)).next_at
    assert came is not None

    await _scheduler(came + timedelta(seconds=5)).tick()

    assert [job.id for job in await _runs(canvas)] == [going.id]
    assert await _notes(canvas) == [("skipped", came, "the previous run was still going")]
    assert (await _row(canvas)).next_at == _three_next_day(came)


async def test_a_pipeline_run_would_refuse_is_skipped_and_says_why(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    canvas = await Canvas(client, normal_user_token_headers).make()
    await _schedule(canvas, EVERY_FIVE)
    came = (await _row(canvas)).next_at
    assert came is not None

    await _scheduler(came).tick()

    assert await _runs(canvas) == []
    assert await _notes(canvas) == [("skipped", came, "draw a link first")]


async def test_a_time_missed_while_the_server_was_off_is_not_caught_up(
    client: AsyncClient, normal_user_token_headers: dict[str, str], home: Path
) -> None:
    canvas = await _copying(client, normal_user_token_headers, home)
    await _schedule(canvas, {**EVERY_FIVE, "kind": "times", "times": ["03:00"]})
    came = (await _row(canvas)).next_at
    assert came is not None
    back = came + timedelta(hours=5)

    assert await _scheduler(back).settle_missed() >= 1

    assert await _notes(canvas) == [("missed", came, "the pipeline runner was off")]
    assert (await _row(canvas)).next_at == _three_next_day(came)
    assert await _scheduler(back).tick() == 0
    assert await _runs(canvas) == []


async def test_after_the_database_was_away_the_newest_time_runs_late_and_the_others_are_noted(
    client: AsyncClient, normal_user_token_headers: dict[str, str], home: Path
) -> None:
    """D538: the runner lived through it, so one late run is owed, not many."""
    canvas = await _copying(client, normal_user_token_headers, home)
    await _schedule(canvas, EVERY_FIVE)
    came = (await _row(canvas)).next_at
    assert came is not None

    assert await _scheduler(came + timedelta(minutes=17)).tick(DATABASE_LOST) == 1

    reason = "the database could not be reached"
    assert await _notes(canvas) == [
        ("missed", came, reason),
        ("missed", came + timedelta(minutes=5), reason),
        ("missed", came + timedelta(minutes=10), reason),
    ]
    [late] = await _runs(canvas)
    assert RunRecord.model_validate(late.parameters).scheduled_for == came + timedelta(minutes=15)
    assert (await _row(canvas)).next_at == came + timedelta(minutes=20)
    await runner().finished(late.id)


async def test_a_schedule_keeps_its_last_hundred_skips_and_misses(
    client: AsyncClient, normal_user_token_headers: dict[str, str]
) -> None:
    canvas = await Canvas(client, normal_user_token_headers).make()
    await _schedule(canvas, EVERY_FIVE)
    came = (await _row(canvas)).next_at
    assert came is not None
    long_ago = came - timedelta(days=30)
    async with async_session_maker() as session:
        session.add_all(
            ScheduleNote(
                pipeline_id=uuid.UUID(canvas.id), kind="missed", at=long_ago + timedelta(minutes=index),
                reason="the server was off",
            )
            for index in range(100)
        )
        await session.commit()

    await _scheduler(came).tick()

    notes = await _notes(canvas)
    assert len(notes) == 100
    assert notes[0][1] == long_ago + timedelta(minutes=1)
    assert notes[-1] == ("skipped", came, "draw a link first")
