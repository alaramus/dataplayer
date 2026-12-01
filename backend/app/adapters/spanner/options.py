"""How a Spanner connection signs in and what it shows (D527).

A union on `auth`: one of the owner's Google Cloud accounts, or the emulator
the test stand runs, which takes any request without credentials.
"""

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.cloud import account_field
from app.adapters.layout import layout
from app.core.translation import N_, say

# Google's project id: 6–30 lowercase letters, digits and hyphens, or one
# scoped to a domain (`example.com:project`).
PROJECT = re.compile(r"([a-z][a-z0-9.\-]{0,62}:)?[a-z][a-z0-9\-]{4,28}[a-z0-9]")
# The emulator takes any short name, `test` for the stand.
EMULATED_PROJECT = re.compile(r"[a-z][a-z0-9\-]{0,62}")
# An instance id: 2–64 lowercase letters, digits and hyphens, starting with a
# letter (Spanner's rule); it never holds a dot, which node ids rely on (D528).
INSTANCE = re.compile(r"[a-z][a-z0-9\-]{0,62}[a-z0-9]")
# A database id: 2–30 lowercase letters, digits, `_` and `-` (Spanner's rule).
DATABASE = re.compile(r"[a-z][a-z0-9_\-]{0,28}[a-z0-9]")


def _auth_field(method: str) -> Any:
    return Field(default=method, title=N_("Sign in with"), json_schema_extra=layout())


def _instance_field() -> Any:
    return Field(
        default="",
        title=N_("Instance"),
        description=N_("Show only this instance; empty: every instance of the project"),
        max_length=64,
        json_schema_extra=layout(),
    )


def _database_field() -> Any:
    return Field(
        default="",
        title=N_("Console database"),
        description=N_(
            "The database the console runs in, in the instance above; empty: the only database there is"
        ),
        max_length=30,
        json_schema_extra=layout(),
    )


def _checked_database(value: str) -> str:
    value = value.strip()
    if value and DATABASE.fullmatch(value) is None:
        raise ValueError(say('"{name}" is not a Spanner database id', name=value))
    return value


def _checked_instance(value: str) -> str:
    value = value.strip()
    if value and INSTANCE.fullmatch(value) is None:
        raise ValueError(say('"{name}" is not a Spanner instance id', name=value))
    return value


class SpannerAccount(BaseModel):
    """A Google Cloud account's token, asked for at every session (D527)."""

    model_config = ConfigDict(extra="forbid", title=N_("A Google Cloud account"))

    auth: Literal["account"] = _auth_field("account")
    account: str = account_field(
        "gcp",
        title=N_("Google Cloud account"),
        description=N_(
            "Its IAM roles decide what it may do: Cloud Spanner Database Reader to read, "
            "Database User to change rows, Database Admin to change structure"
        ),
    )
    project: str = Field(
        default="",
        title=N_("Project"),
        description=N_("The project whose instances are shown; empty: the project of the account's key"),
        max_length=100,
        json_schema_extra=layout(),
    )
    instance: str = _instance_field()
    database: str = _database_field()

    @field_validator("project")
    @classmethod
    def _project(cls, value: str) -> str:
        value = value.strip()
        if value and PROJECT.fullmatch(value) is None:
            raise ValueError(say('"{name}" is not a Google Cloud project id', name=value))
        return value

    @field_validator("instance")
    @classmethod
    def _instance(cls, value: str) -> str:
        return _checked_instance(value)

    @field_validator("database")
    @classmethod
    def _database(cls, value: str) -> str:
        return _checked_database(value)


class SpannerEmulator(BaseModel):
    """Google's Spanner emulator, which takes any request (D527). For a test
    stand and a developer's own machine: it reaches nothing a person could not
    with curl."""

    model_config = ConfigDict(extra="forbid", title=N_("The Spanner emulator"))

    auth: Literal["emulator"] = _auth_field("emulator")
    endpoint: str = Field(
        default="http://localhost:9020",
        pattern=r"^https?://[^\s/:]+(:\d{1,5})?/?$",
        max_length=200,
        title=N_("Endpoint"),
        description=N_("The emulator's REST address; it takes any request, so use it only for tests"),
        json_schema_extra=layout(),
    )
    project: str = Field(
        default="test",
        min_length=1,
        max_length=63,
        title=N_("Project"),
        json_schema_extra=layout(),
    )
    instance: str = _instance_field()
    database: str = _database_field()

    @field_validator("endpoint", mode="before")
    @classmethod
    def _an_address(cls, value: object) -> object:
        # `host:port`, as a service started here is named (D80), is plain HTTP.
        if isinstance(value, str) and value.strip() and "://" not in value:
            return f"http://{value.strip()}"
        return value

    @field_validator("project")
    @classmethod
    def _project(cls, value: str) -> str:
        value = value.strip()
        if EMULATED_PROJECT.fullmatch(value) is None:
            raise ValueError(say('"{name}" is not a Google Cloud project id', name=value))
        return value

    @field_validator("instance")
    @classmethod
    def _instance(cls, value: str) -> str:
        return _checked_instance(value)

    @field_validator("database")
    @classmethod
    def _database(cls, value: str) -> str:
        return _checked_database(value)


type SpannerConnection = SpannerAccount | SpannerEmulator

SpannerOptions = Annotated[SpannerAccount | SpannerEmulator, Field(discriminator="auth")]
