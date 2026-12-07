from datetime import timedelta
from typing import Annotated

from fastapi import APIRouter, Depends

from app.core import security
from app.core.config import settings
from app.core.db import SessionDep
from app.core.problems import Problem
from app.users import administrator, crud
from app.users.first_admin import FirstAdmin, anyone_exists, get_first_admin
from app.users.models import FirstAdminCreate, SetupState, Token, UserCreate

router = APIRouter(prefix="/setup", tags=["setup"])

FirstAdminDep = Annotated[FirstAdmin, Depends(get_first_admin)]


@router.get("/")
async def setup_state(session: SessionDep, first: FirstAdminDep) -> SetupState:
    """Whether this installation still waits for its first administrator."""
    if first.waiting and await anyone_exists(session):
        first.close()
    return SetupState(waiting=first.waiting)


@router.post("/")
async def claim(session: SessionDep, first: FirstAdminDep, body: FirstAdminCreate) -> Token:
    """Become the administrator with the code from the log; signed in at once."""
    async with first.lock:
        if not first.waiting or await anyone_exists(session):
            first.close()
            raise Problem(409, "setup.done")
        if not first.accepts(body.code):
            raise Problem(403, "setup.wrong_code")
        user = await crud.create_user(
            session=session,
            user_create=UserCreate(
                email=body.email,
                password=body.password,
                full_name=body.full_name,
                is_superuser=True,
            ),
        )
        await administrator.hand_over(session, user)
        first.close()
    return Token(
        access_token=security.create_access_token(
            user.id,
            expires_delta=timedelta(minutes=settings.ACCESS_TOKEN_EXPIRE_MINUTES),
        )
    )
