"""The installation's settings, read and changed by an administrator (D548)."""

from fastapi import APIRouter, Depends
from pydantic import BaseModel

from app.core import installation
from app.core.db import SessionDep
from app.core.installation import SettingState, Value
from app.core.problems import Problem
from app.users.deps import CurrentUser, get_current_administrator

router = APIRouter(
    prefix="/installation",
    tags=["installation"],
    # The administrator's, not every superuser's (D549).
    dependencies=[Depends(get_current_administrator)],
)


class SettingChanges(BaseModel):
    # Saved together: every one, or none when one is refused.
    values: dict[str, Value]


def _known(name: str) -> None:
    if name not in installation.FIELDS:
        raise Problem(404, "installation.no_such_setting", name=name)
    if installation.kind_of(name) != "editable":
        raise Problem(422, "installation.not_editable", name=name)


@router.get("/settings", response_model=list[SettingState])
async def read_settings() -> list[SettingState]:
    return installation.describe()


@router.patch("/settings", response_model=list[SettingState])
async def change_settings(
    session: SessionDep, current_user: CurrentUser, body: SettingChanges
) -> list[SettingState]:
    for name in body.values:
        _known(name)
    try:
        await installation.put_many(session, body.values, by=current_user.email)
    except installation.Refused as refusal:
        raise Problem(
            422, "installation.value_refused", name=refusal.name, reason=str(refusal)
        ) from None
    return installation.describe()


@router.delete("/settings/{name}", response_model=SettingState)
async def reset_setting(session: SessionDep, name: str) -> SettingState:
    _known(name)
    await installation.clear(session, name)
    return _state(name)


def _state(name: str) -> SettingState:
    return next(state for state in installation.describe() if state.name == name)
