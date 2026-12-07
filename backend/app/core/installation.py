"""Settings an administrator changes in the interface (D548).

Every setting of `config.Settings` is editable, hidden or shown. An override is
a row of `installation_setting` written onto the one `settings` object, so the
code reading `settings.X` knows nothing of this module.
"""

import json
import logging
import types
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Union, get_args, get_origin

from pydantic import BaseModel, EmailStr, SecretStr, TypeAdapter, ValidationError
from sqlalchemy import Column, DateTime, LargeBinary
from sqlalchemy.dialects.postgresql import JSONB
from sqlmodel import Field, SQLModel, select
from sqlmodel.ext.asyncio.session import AsyncSession

from app.core import crypto
from app.core.config import Settings, settings

Applies = Literal["now", "restart"]
Group = Literal["accounts", "mail", "storage", "work", "queries", "search", "connections", "agent"]
Kind = Literal["editable", "shown", "hidden"]
Source = Literal["default", "environment", "override"]
ValueType = Literal["integer", "number", "boolean", "string", "email", "secret"]

Value = int | float | bool | str | None

MEBIBYTE = 1024 * 1024


@dataclass(frozen=True)
class Editable:
    group: Group
    applies: Applies = "now"
    # Added to whatever the field itself declares; the stricter of the two holds.
    minimum: float | None = None
    maximum: float | None = None
    secret: bool = False


# Only settings read where they are used, or once at the start of a process
# that loads overrides first. One read at import time (a route's query default)
# cannot be here: the override arrives after it was read.
EDITABLE: dict[str, Editable] = {
    "ACCESS_TOKEN_EXPIRE_MINUTES": Editable("accounts", minimum=5, maximum=525_600),
    "INVITATION_EXPIRE_HOURS": Editable("accounts"),
    "EMAIL_RESET_TOKEN_EXPIRE_HOURS": Editable("accounts", minimum=1, maximum=720),
    "SMTP_HOST": Editable("mail"),
    "SMTP_PORT": Editable("mail", minimum=1, maximum=65_535),
    "SMTP_TLS": Editable("mail"),
    "SMTP_SSL": Editable("mail"),
    "SMTP_USER": Editable("mail"),
    "SMTP_PASSWORD": Editable("mail", secret=True),
    "EMAILS_FROM_EMAIL": Editable("mail"),
    "EMAILS_FROM_NAME": Editable("mail"),
    "USER_STORAGE_QUOTA_MB": Editable("storage"),
    "MAX_UPLOAD_BYTES": Editable("storage", minimum=MEBIBYTE, maximum=1024 * 1024 * MEBIBYTE),
    "TRANSFER_MAX_ACTIVE": Editable("work", minimum=1, maximum=50),
    "PIPELINE_MAX_ACTIVE": Editable("work", minimum=1, maximum=50),
    "PIPELINE_FOLLOW_MAX": Editable("work", minimum=1, maximum=50),
    "PIPELINE_FOLLOW_SERVER_MAX": Editable("work", minimum=1, maximum=500),
    "SERVICE_MAX_PER_USER": Editable("work", minimum=0, maximum=100),
    "SERVICE_MEMORY_MB": Editable("work", minimum=64, maximum=1_048_576),
    "SERVICE_CPUS": Editable("work", minimum=0.1, maximum=256),
    "SERVICE_PIDS_LIMIT": Editable("work", minimum=16, maximum=1_000_000),
    "QUERY_SCRIPT_TIMEOUT_SECONDS": Editable("queries", minimum=1, maximum=86_400),
    "QUERY_MAX_STATEMENTS": Editable("queries", minimum=1, maximum=10_000),
    "QUERY_RESULT_MAX_ROWS": Editable("queries", minimum=1, maximum=10_000_000),
    "QUERY_MAX_ACTIVE_RUNS": Editable("queries", minimum=1, maximum=50),
    "QUERY_MAX_TRANSACTIONS": Editable("queries", minimum=0, maximum=50),
    "QUERY_HISTORY_DEFAULT_DAYS": Editable("queries", minimum=1, maximum=3650),
    "QUERY_TRANSACTION_IDLE_SECONDS": Editable(
        "queries", applies="restart", minimum=10, maximum=86_400
    ),
    "QUERY_RESULT_TTL_SECONDS": Editable("queries", applies="restart", minimum=60, maximum=86_400),
    "QUERY_RESULT_STORE_MAX_BYTES": Editable(
        "queries", applies="restart", minimum=MEBIBYTE, maximum=64 * 1024 * MEBIBYTE
    ),
    "SEARCH_TOTAL_SECONDS": Editable("search", applies="restart"),
    "SEARCH_MAX_CONNECTIONS": Editable("search", applies="restart"),
    "HEALTH_PROBE_TIMEOUT_SECONDS": Editable("connections", minimum=1, maximum=120),
    "HEALTH_CONCURRENCY": Editable("connections", minimum=1, maximum=64),
    "MAIL_ARRIVALS_INTERVAL_SECONDS": Editable("connections", minimum=10, maximum=3600),
    "AI_RUN_TIMEOUT_SECONDS": Editable("agent", minimum=30, maximum=7200),
    "AI_MAX_OUTPUT_TOKENS": Editable("agent", minimum=256, maximum=1_000_000),
    "MCP_CLIENT_ALLOW_PRIVATE": Editable("agent"),
    "CLOUD_AMBIENT_CREDENTIALS": Editable("agent"),
}

# Secrets held as plain strings. A `SecretStr` is hidden by its type and needs
# no line here.
HIDDEN: frozenset[str] = frozenset({
    "SECRET_KEY",
    "CONNECTOR_SECRET_KEY",
    "QUERY_CONTENT_KEY",
    "AI_CONTENT_KEY",
    "DATA_CACHE_SECRET_KEY",
    "DATABASE_URL",
    "EMBEDDINGS_URL",
    "FIRST_SUPERUSER_PASSWORD",
})


class InstallationSetting(SQLModel, table=True):
    __tablename__ = "installation_setting"

    name: str = Field(primary_key=True, max_length=64)
    # JSON for an ordinary value; `sealed` instead for a secret.
    value: Any = Field(default=None, sa_column=Column(JSONB, nullable=True))
    sealed: bytes | None = Field(default=None, sa_column=Column(LargeBinary, nullable=True))
    updated_at: datetime = Field(sa_column=Column(DateTime(timezone=True), nullable=False))
    # An email rather than a key: the record outlives the account.
    updated_by: str | None = Field(default=None, max_length=255)


class SettingState(BaseModel):
    name: str
    kind: Kind
    group: Group | None
    type: ValueType
    nullable: bool
    # None for a hidden one and a secret; `is_set` says whether there is one.
    value: Value
    is_set: bool
    source: Source
    # What `.env` or the default gives without the override.
    base_value: Value
    applies: Applies | None
    # A `restart` one asked for and not yet in effect.
    waiting_for_restart: bool
    minimum: float | None
    maximum: float | None
    updated_at: datetime | None
    updated_by: str | None


class NotEditable(Exception):
    pass


class Refused(Exception):
    """A value the setting does not accept; the message is safe to show."""

    # Which of several values saved together, once known.
    name: str = ""


logger = logging.getLogger(__name__)

FIELDS = Settings.model_fields

# What the environment and the defaults gave, before any override.
_BASE: dict[str, Any] = {name: getattr(settings, name) for name in EDITABLE}
# Taken now: pydantic counts a field written later as set.
_FROM_ENVIRONMENT = frozenset(settings.model_fields_set)
# The value each `restart` setting had when this process loaded its overrides.
_IN_EFFECT: dict[str, Any] = {}
# The rows as last read, so the list needs no decrypting of what it hides.
_ROWS: dict[str, InstallationSetting] = {}


def kind_of(name: str) -> Kind:
    if name in EDITABLE:
        return "editable"
    if name in HIDDEN or _holds(FIELDS[name].annotation, SecretStr):
        return "hidden"
    return "shown"


def _holds(annotation: Any, wanted: type) -> bool:
    if annotation is wanted:
        return True
    return any(_holds(part, wanted) for part in get_args(annotation))


def _nullable(annotation: Any) -> bool:
    origin = get_origin(annotation)
    return (origin is Union or origin is types.UnionType) and type(None) in get_args(annotation)


def _value_type(name: str) -> ValueType:
    entry = EDITABLE.get(name)
    if entry is not None and entry.secret:
        return "secret"
    annotation = FIELDS[name].annotation
    # bool before int: a bool is an int to Python.
    for wanted, said in ((bool, "boolean"), (int, "integer"), (float, "number")):
        if _holds(annotation, wanted):
            return said  # type: ignore[return-value]  # a member of ValueType by the table above
    if _holds(annotation, EmailStr):
        return "email"
    return "string"


def _bounds(name: str) -> tuple[float | None, float | None]:
    low: float | None = None
    high: float | None = None
    for rule in FIELDS[name].metadata:
        for attribute, is_low in (("ge", True), ("gt", True), ("le", False), ("lt", False)):
            bound = getattr(rule, attribute, None)
            if bound is None:
                continue
            if is_low:
                low = bound if low is None else max(low, bound)
            else:
                high = bound if high is None else min(high, bound)
    entry = EDITABLE.get(name)
    if entry is not None:
        if entry.minimum is not None:
            low = entry.minimum if low is None else max(low, entry.minimum)
        if entry.maximum is not None:
            high = entry.maximum if high is None else min(high, entry.maximum)
    return low, high


def parse(name: str, raw: Value) -> Any:
    """`raw` as the setting's own type, refused past its bounds."""
    if name not in EDITABLE:
        raise NotEditable(name)
    field = FIELDS[name]
    if isinstance(raw, str) and raw.strip() == "" and _nullable(field.annotation):
        raw = None
    adapter: TypeAdapter[Any] = TypeAdapter(field.rebuild_annotation())
    try:
        value = adapter.validate_python(raw, strict=False)
    except ValidationError as failure:
        raise Refused(failure.errors()[0]["msg"]) from None
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        low, high = _bounds(name)
        if low is not None and value < low:
            raise Refused(f"At least {low:g}")
        if high is not None and value > high:
            raise Refused(f"At most {high:g}")
    return value


def _stored(name: str, row: InstallationSetting) -> Any:
    """The row's value read back through today's rules; the base value when
    it no longer reads — a key replaced, a bound narrowed — so a stale row
    cannot stop a process from starting."""
    try:
        if row.sealed is not None:
            return crypto.decrypt(row.sealed, purpose="connector").decode()
        return parse(name, row.value)
    except Exception as failure:
        logger.warning("The override of %s is not used: %s", name, type(failure).__name__)
        return _BASE[name]


def _apply(name: str, value: Any) -> None:
    setattr(settings, name, value)
    if name == "EMAILS_FROM_NAME" and not value:
        # What the settings' own validator does with no name.
        settings.EMAILS_FROM_NAME = settings.PROJECT_NAME


async def load(session: AsyncSession, *, starting: bool) -> None:
    """Read every override and write the ones this moment may change.

    At a process's start that is all of them; later only those read at use,
    since one read at start would not see the change anyway.
    """
    rows = {row.name: row for row in (await session.exec(select(InstallationSetting))).all()}
    _ROWS.clear()
    _ROWS.update({name: row for name, row in rows.items() if name in EDITABLE})
    for name, entry in EDITABLE.items():
        if not starting and entry.applies == "restart":
            continue
        kept = _ROWS.get(name)
        _apply(name, _BASE[name] if kept is None else _stored(name, kept))
        if starting and entry.applies == "restart":
            _IN_EFFECT[name] = getattr(settings, name)


async def put(session: AsyncSession, name: str, raw: Value, *, by: str) -> None:
    await put_many(session, {name: raw}, by=by)


async def put_many(session: AsyncSession, raws: dict[str, Value], *, by: str) -> None:
    """Several values saved together: all of them, or none when one is refused."""
    values: dict[str, Any] = {}
    for name, raw in raws.items():
        try:
            values[name] = parse(name, raw)
        except Refused as refusal:
            refusal.name = name
            raise
    rows: dict[str, InstallationSetting] = {}
    now = datetime.now(UTC)
    for name, value in values.items():
        found = await session.get(InstallationSetting, name)
        row = found or InstallationSetting(name=name, updated_at=now)
        if EDITABLE[name].secret:
            row.value = None
            row.sealed = (
                None if value is None else crypto.encrypt(str(value).encode(), purpose="connector")
            )
        else:
            row.value = json.loads(TypeAdapter(Any).dump_json(value))
            row.sealed = None
        row.updated_at = now
        row.updated_by = by
        session.add(row)
        rows[name] = row
    await session.commit()
    for name, row in rows.items():
        _ROWS[name] = row
        if EDITABLE[name].applies == "now":
            _apply(name, values[name])


async def clear(session: AsyncSession, name: str) -> None:
    if name not in EDITABLE:
        raise NotEditable(name)
    row = await session.get(InstallationSetting, name)
    if row is not None:
        await session.delete(row)
        await session.commit()
    _ROWS.pop(name, None)
    if EDITABLE[name].applies == "now":
        _apply(name, _BASE[name])


def _shown(value: Any) -> Value:
    if value is None or isinstance(value, (bool, int, float, str)):
        return value
    if isinstance(value, Path):
        return str(value)
    return str(value)


def describe() -> list[SettingState]:
    """Every setting as Administration lists it, in the order `Settings` declares them."""
    states: list[SettingState] = []
    for name, field in FIELDS.items():
        kind = kind_of(name)
        entry = EDITABLE.get(name)
        row = _ROWS.get(name)
        hides = kind == "hidden" or (entry is not None and entry.secret)
        current = getattr(settings, name)
        base = _BASE.get(name, current)
        # What is asked for, which for a `restart` one may not be in effect yet.
        wanted = current
        if entry is not None and entry.applies == "restart":
            wanted = base if row is None else _stored(name, row)
        if row is not None:
            source: Source = "override"
        elif name in _FROM_ENVIRONMENT:
            source = "environment"
        else:
            source = "default"
        waiting = name in _IN_EFFECT and wanted != _IN_EFFECT[name]
        low, high = _bounds(name)
        states.append(
            SettingState(
                name=name,
                kind=kind,
                group=entry.group if entry else None,
                type=_value_type(name),
                nullable=_nullable(field.annotation),
                value=None if hides else _shown(wanted),
                is_set=wanted is not None and wanted != "",
                source=source,
                base_value=None if hides else _shown(base),
                applies=entry.applies if entry else None,
                waiting_for_restart=waiting,
                minimum=low,
                maximum=high,
                updated_at=row.updated_at if row else None,
                updated_by=row.updated_by if row else None,
            )
        )
    return states
