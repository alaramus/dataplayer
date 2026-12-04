"""A person's pipelines: listed, made, saved whole, removed (D175), run
(D177), switched on to run by themselves (D179, D315, D362) and looked back
on (D180).

Private in this step: every route answers only the owner, and anyone else is
told there is no such pipeline, as a connection nobody shared is (D33).
"""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter
from sqlalchemy import func
from sqlmodel import col, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.adapters.resources import ResourcesDep
from app.connectors import crud as connector_crud
from app.core.db import SessionDep
from app.core.problems import Problem
from app.core.schemas import Message
from app.core.translation import say
from app.jobs import crud as job_crud
from app.jobs.worker import alive
from app.pipelines.check import card_state
from app.pipelines.history import PipelineHistory, history
from app.pipelines.models import (
    MAX_PIPELINES,
    CardState,
    LinkPlace,
    LinkReader,
    Pipeline,
    PipelineContent,
    PipelineCreate,
    PipelinePublic,
    PipelineSave,
    PipelineSummary,
    content_of,
    reader_of,
    summary,
)
from app.pipelines.offers import Asking, LinkOffers, LinkOffersRequest
from app.pipelines.order import ordered
from app.pipelines.results import Foresight
from app.pipelines.runs import (
    KIND,
    PROCESS,
    LastRun,
    PipelineRunPublic,
    lacking,
    last_run,
    run_of,
    start_run,
)
from app.pipelines.schedule import PipelineSchedule, SchedulePublic, ScheduleSettings
from app.pipelines.scheduler import public as schedule_public
from app.pipelines.scheduler import save as save_schedule
from app.pipelines.switch import SwitchRequest, SwitchState, switch, switch_state
from app.pipelines.targets import Targets, TargetsRequest, targets
from app.users.deps import CurrentUser
from app.users.models import User

router = APIRouter(prefix="/pipelines", tags=["pipelines"])


async def _owned(session: AsyncSession, user: User, pipeline_id: uuid.UUID) -> Pipeline:
    pipeline = await session.get(Pipeline, pipeline_id)
    if pipeline is None or pipeline.owner_id != user.id:
        raise Problem(404, "pipelines.not_found")
    return pipeline


async def _content(session: AsyncSession, user: User, pipeline_id: uuid.UUID) -> tuple[Pipeline, PipelineContent]:
    pipeline = await _owned(session, user, pipeline_id)
    # A body that no longer reads is shown empty (D175), so it holds nothing.
    return pipeline, content_of(pipeline) or PipelineContent()


def public(pipeline: Pipeline) -> PipelinePublic:
    """The pipeline as its owner reads it, each link numbered in the order a
    run takes it (D177), and what each makes as a row of its card (D178)."""
    content = content_of(pipeline)
    return PipelinePublic(
        id=pipeline.id,
        name=pipeline.name,
        version=pipeline.version,
        updated_at=pipeline.updated_at,
        cards=[] if content is None else content.cards,
        links=[] if content is None else content.links,
        broken=content is None,
        order=[]
        if content is None
        else [
            LinkPlace(link_id=placed.link.id, number=placed.number, circle=placed.circle)
            for placed in ordered(content)
        ],
        results=[] if content is None else Foresight(content).rows(),
        readers=[]
        if content is None
        else [
            LinkReader(link_id=link.id, name=name)
            for link in content.links
            if (name := reader_of(link)) is not None
        ],
        lacking=[] if content is None else lacking(content),
    )


@router.get("", response_model=list[PipelineSummary])
async def read_pipelines(session: SessionDep, current_user: CurrentUser) -> Any:
    """The caller's pipelines, by name."""
    found = await session.exec(
        select(Pipeline)
        .where(Pipeline.owner_id == current_user.id)
        .order_by(func.lower(col(Pipeline.name)), col(Pipeline.created_at))
    )
    return [summary(pipeline) for pipeline in found.all()]


@router.post("", response_model=PipelinePublic)
async def create_pipeline(
    session: SessionDep, current_user: CurrentUser, body: PipelineCreate
) -> Any:
    held = await session.exec(
        select(func.count()).select_from(Pipeline).where(Pipeline.owner_id == current_user.id)
    )
    if held.one() >= MAX_PIPELINES:
        raise Problem(422, "pipelines.too_many", limit=MAX_PIPELINES)
    pipeline = Pipeline(
        owner_id=current_user.id,
        name=body.name,
        content=PipelineContent().model_dump(mode="json"),
    )
    session.add(pipeline)
    await session.commit()
    await session.refresh(pipeline)
    return public(pipeline)


@router.get("/{pipeline_id}", response_model=PipelinePublic)
async def read_pipeline(
    session: SessionDep, current_user: CurrentUser, pipeline_id: uuid.UUID
) -> Any:
    return public(await _owned(session, current_user, pipeline_id))


@router.put("/{pipeline_id}", response_model=PipelinePublic)
async def save_pipeline(
    session: SessionDep, current_user: CurrentUser, pipeline_id: uuid.UUID, body: PipelineSave
) -> Any:
    """The pipeline, replaced whole.

    A card already on it stays whatever happened to its connection since; a
    connection a card is added for must be one the caller can read now, or a
    stored pipeline would become a list of other people's ids.
    """
    pipeline = await _owned(session, current_user, pipeline_id)
    if body.version != pipeline.version:
        raise Problem(409, "pipelines.changed")
    stored = content_of(pipeline)
    known = set() if stored is None else {card.connector_id for card in stored.cards}
    for connector_id in {card.connector_id for card in body.cards} - known:
        if await connector_crud.get_with_access(
            session, connector_id=connector_id, user=current_user
        ) is None:
            raise Problem(422, "pipelines.card_unreadable")
    content = PipelineContent(cards=body.cards, links=body.links)
    pipeline.name = body.name
    pipeline.content = content.model_dump(mode="json")
    pipeline.version += 1
    pipeline.updated_at = datetime.now(UTC)
    session.add(pipeline)
    await session.commit()
    await session.refresh(pipeline)
    return public(pipeline)


@router.delete("/{pipeline_id}", response_model=Message)
async def delete_pipeline(
    session: SessionDep, current_user: CurrentUser, pipeline_id: uuid.UUID
) -> Any:
    """The pipeline, its schedule and its history (D180). A run still going
    ends as it would have, and stays in the footer's activity."""
    pipeline = await _owned(session, current_user, pipeline_id)
    await job_crud.forget_finished(session, kind=KIND, subject_id=pipeline.id)
    await session.delete(pipeline)
    await session.commit()
    return Message(message=say("{name} was removed", name=pipeline.name))


@router.get("/{pipeline_id}/cards/{card_id}/state", response_model=CardState)
async def read_card_state(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    pipeline_id: uuid.UUID,
    card_id: uuid.UUID,
) -> Any:
    """Whether the card's connection can be read, and which of its rows are gone.

    The card is read from the stored pipeline rather than sent: what is asked
    of a source is what the owner kept, never what a client names.
    """
    _, content = await _content(session, current_user, pipeline_id)
    card = content.card(card_id)
    if card is None:
        raise Problem(404, "pipelines.card_not_found")
    return await card_state(session, current_user, resources, card)


@router.get("/{pipeline_id}/switch", response_model=SwitchState)
async def read_switch(session: SessionDep, current_user: CurrentUser, pipeline_id: uuid.UUID) -> Any:
    """Whether the pipeline is on, what its status line says, and what its
    follower carried link by link (D362, D364)."""
    pipeline, content = await _content(session, current_user, pipeline_id)
    return await switch_state(session, pipeline, content)


@router.put("/{pipeline_id}/switch", response_model=SwitchState)
async def set_switch(
    session: SessionDep,
    current_user: CurrentUser,
    pipeline_id: uuid.UUID,
    body: SwitchRequest,
) -> Any:
    """Switched on, its continuous links followed and its schedule armed; or
    off, both stopped. Refused whole, before anything starts, for a link that
    lacks a choice or scheduled links with no schedule."""
    pipeline, content = await _content(session, current_user, pipeline_id)
    return await switch(session, current_user, pipeline, content, body.on)


@router.get("/{pipeline_id}/run", response_model=LastRun)
async def read_last_run(
    session: SessionDep, current_user: CurrentUser, pipeline_id: uuid.UUID
) -> Any:
    """The pipeline's last run as its job says now, or nothing before the first."""
    pipeline, content = await _content(session, current_user, pipeline_id)
    return await last_run(session, pipeline, content)


@router.get("/{pipeline_id}/history", response_model=PipelineHistory)
async def read_history(
    session: SessionDep, current_user: CurrentUser, pipeline_id: uuid.UUID
) -> Any:
    """The pipeline's runs and its schedule's skips and misses, newest first."""
    pipeline = await _owned(session, current_user, pipeline_id)
    return await history(session, pipeline)


@router.get("/{pipeline_id}/runs/{job_id}", response_model=PipelineRunPublic)
async def read_run(
    session: SessionDep, current_user: CurrentUser, pipeline_id: uuid.UUID, job_id: uuid.UUID
) -> Any:
    """One run of the history, as the canvas shows it (D180)."""
    pipeline, content = await _content(session, current_user, pipeline_id)
    return await run_of(session, pipeline, content, job_id)


@router.post("/{pipeline_id}/run", response_model=PipelineRunPublic)
async def run_pipeline(
    session: SessionDep,
    current_user: CurrentUser,
    pipeline_id: uuid.UUID,
) -> Any:
    """Queue every link of the pipeline as saved for the pipeline runner, which
    runs them one after another (D177, D538).

    Refused whole, before anything runs, when a link lacks a choice its
    operation needs or the runner is not there to run it; each link's own
    refusal is its step's outcome instead.
    """
    pipeline, content = await _content(session, current_user, pipeline_id)
    if not await alive(session, PROCESS):
        raise Problem(503, "pipelines.no_runner")
    return await start_run(session, current_user, pipeline, content)


@router.get("/{pipeline_id}/schedule", response_model=SchedulePublic)
async def read_schedule(
    session: SessionDep, current_user: CurrentUser, pipeline_id: uuid.UUID
) -> Any:
    """When the pipeline runs by itself, and when next."""
    pipeline = await _owned(session, current_user, pipeline_id)
    return schedule_public(await session.get(PipelineSchedule, pipeline.id))


@router.put("/{pipeline_id}/schedule", response_model=SchedulePublic)
async def set_schedule(
    session: SessionDep, current_user: CurrentUser, pipeline_id: uuid.UUID, body: ScheduleSettings
) -> Any:
    """The schedule, replaced; it comes only while the pipeline is on."""
    pipeline = await _owned(session, current_user, pipeline_id)
    return await save_schedule(session, pipeline.id, body, datetime.now(UTC))


@router.post("/{pipeline_id}/offers", response_model=LinkOffers)
async def read_link_offers(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    pipeline_id: uuid.UUID,
    body: LinkOffersRequest,
) -> Any:
    """What can go from one row of the pipeline into another (D176).

    A row that is what a link makes is asked of as the link will make it
    (D178), so the pipeline as kept is what answers: a screen saves first.
    """
    _, content = await _content(session, current_user, pipeline_id)
    asking = Asking(session, current_user, resources, content, strict=True)
    return LinkOffers(offers=await asking.link_offers(body.source, body.target))


@router.post("/{pipeline_id}/targets", response_model=Targets)
async def read_targets(
    session: SessionDep,
    current_user: CurrentUser,
    resources: ResourcesDep,
    pipeline_id: uuid.UUID,
    body: TargetsRequest,
) -> Any:
    """Where a row being dragged can go, row by row, and why not (D363)."""
    _, content = await _content(session, current_user, pipeline_id)
    return await targets(session, current_user, resources, content, body)
