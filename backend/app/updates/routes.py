"""Updating the installation, offered to the administrator alone (D553).

Three answers, in the shape the screen needs them: where this installation
runs, whether it may update from here, and — once asked — whether a newer
version is there. The version a press installs is resolved here, from the
release, never taken from the client.
"""

from typing import Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core.config import settings
from app.core.db import SessionDep
from app.core.problems import Problem
from app.jobs import crud as job_crud
from app.jobs.models import JobPublic, public
from app.jobs.worker import wake
from app.updates.handler import UpdateHandler
from app.updates.versions import CheckUnavailable, is_newer
from app.updates.versions import latest_version as newest_version
from app.users.deps import CurrentUser, get_current_administrator

router = APIRouter(
    prefix="/installation",
    tags=["installation"],
    # The administrator's, not every superuser's (D549, D553).
    dependencies=[Depends(get_current_administrator)],
)

Place = Literal["local", "internet", "checkout"]


class UpdateState(BaseModel):
    """What the update screen can say before anybody asks for more."""

    current_version: str
    place: Place
    can_update: bool
    # Why not, where it cannot: the screen words the command for `internet`
    # and the rebuild for `checkout` itself (D553).
    blocked_reason: Literal["internet", "checkout"] | None
    latest_version: str | None = None
    update_available: bool | None = None
    check_unavailable: bool = False


def _state(
    *,
    latest: str | None = None,
    available: bool | None = None,
    check_unavailable: bool = False,
) -> UpdateState:
    place: Place = settings.DEPLOYMENT_PLACE
    return UpdateState(
        current_version=settings.DATAPLAYER_IMAGE_VERSION,
        place=place,
        can_update=place == "local",
        blocked_reason=None if place == "local" else place,
        latest_version=latest,
        update_available=available,
        check_unavailable=check_unavailable,
    )


async def _newest() -> str:
    return await newest_version(settings.SELF_UPDATE_IMAGE)


@router.get("/update", response_model=UpdateState)
async def read_update() -> UpdateState:
    """The current version and whether this installation may update here."""
    return _state()


@router.post("/update/check", response_model=UpdateState)
async def check_update() -> UpdateState:
    """Ask the release whether a newer version is there. Asked, not polled."""
    state = _state()
    if not state.can_update:
        return state
    try:
        latest = await _newest()
    except CheckUnavailable:
        return _state(check_unavailable=True)
    return _state(
        latest=latest,
        available=is_newer(latest, settings.DATAPLAYER_IMAGE_VERSION),
    )


@router.post("/update", response_model=JobPublic, status_code=202)
async def start_update(session: SessionDep, current_user: CurrentUser) -> JobPublic:
    """Write the update job down. The updater carries it out (D553)."""
    state = _state()
    if not state.can_update:
        raise Problem(403, "update.blocked", place=state.place)
    try:
        latest = await _newest()
    except CheckUnavailable:
        raise Problem(502, "update.check_unavailable") from None
    if not is_newer(latest, settings.DATAPLAYER_IMAGE_VERSION):
        raise Problem(409, "update.not_available")
    try:
        job = await job_crud.admit_within(
            session,
            owner_id=current_user.id,
            kind="installation.update",
            limit=1,
            subject_id=None,
            step_count=len(UpdateHandler.steps),
            parameters={
                "image": settings.SELF_UPDATE_IMAGE,
                "from_version": settings.DATAPLAYER_IMAGE_VERSION,
                "to_version": latest,
            },
            process="updater",
        )
    except job_crud.TooManyActive:
        raise Problem(409, "update.already_running") from None
    await wake(session, "updater")
    await session.commit()
    return public(job)
