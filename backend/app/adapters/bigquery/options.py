"""How a BigQuery connection signs in and what it may spend (D480, D484).

A union on `auth`: one of the owner's Google Cloud accounts, or the emulator
the test stand runs, which takes any request without credentials.
"""

import re
from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.cloud import account_field
from app.adapters.layout import layout
from app.core.translation import N_, say

GB = 1000**3
TB = 1000**4
DEFAULT_CEILING = 10 * GB
MAX_CEILING = 10 * TB
DEFAULT_QUESTION = 1 * GB
# Google refuses a ceiling below 10 MiB, its least bill per table (checked).
MIN_CEILING = 10 * 1024 * 1024
# The US on-demand list price per TiB scanned, when this was written.
DEFAULT_PRICE = 6.25
DEFAULT_LOCATION = "US"

# Google's project id: 6–30 lowercase letters, digits and hyphens, or one
# scoped to a domain (`example.com:project`).
PROJECT = re.compile(r"([a-z][a-z0-9.\-]{0,62}:)?[a-z][a-z0-9\-]{4,28}[a-z0-9]")
# The emulator takes any short name, `test` for the stand.
EMULATED_PROJECT = re.compile(r"[a-z][a-z0-9\-]{0,62}")


def _auth_field(method: str) -> Any:
    return Field(default=method, title=N_("Sign in with"), json_schema_extra=layout())


def checked_projects(value: str, pattern: re.Pattern[str]) -> list[str]:
    names = list(dict.fromkeys(line.strip() for line in value.splitlines() if line.strip()))
    for name in names:
        if pattern.fullmatch(name) is None:
            raise ValueError(say('"{name}" is not a Google Cloud project id', name=name))
    return names


class BigqueryAccount(BaseModel):
    """A Google Cloud account's token, asked for at every session (D480)."""

    model_config = ConfigDict(extra="forbid", title=N_("A Google Cloud account"))

    auth: Literal["account"] = _auth_field("account")
    account: str = account_field(
        "gcp",
        title=N_("Google Cloud account"),
        description=N_(
            "Its IAM roles decide what it may do: BigQuery Data Viewer to read, "
            "Job User to query, Data Editor to change"
        ),
    )
    project: str = Field(
        default="",
        title=N_("Billing project"),
        description=N_("Where every query runs and is billed; empty: the project of the account's key"),
        max_length=100,
        json_schema_extra=layout(),
    )
    more_projects: str = Field(
        default="",
        title=N_("More projects"),
        description=N_("Projects whose data the account may read, one per line: bigquery-public-data, for one"),
        max_length=4000,
        json_schema_extra=layout(multiline=True),
    )
    ceiling_bytes: int = Field(
        default=DEFAULT_CEILING,
        ge=MIN_CEILING,
        le=MAX_CEILING,
        title=N_("Cost ceiling, bytes"),
        description=N_("Google refuses a query that would bill more; 10 GB unless changed"),
        json_schema_extra=layout(),
    )
    question_bytes: int = Field(
        default=DEFAULT_QUESTION,
        ge=0,
        le=MAX_CEILING,
        title=N_("Ask above, bytes"),
        description=N_("A query estimated above this is asked about first"),
        json_schema_extra=layout(),
    )
    price_per_tib: float = Field(
        default=DEFAULT_PRICE,
        ge=0,
        le=1000,
        title=N_("Price per TiB"),
        description=N_("Only to say what a query costs; 0 on capacity pricing says bytes alone"),
        json_schema_extra=layout(),
    )
    location: str = Field(
        default="",
        pattern=r"^[A-Za-z0-9\-]*$",
        title=N_("Default location"),
        description=N_("For a query that names no table; empty: US"),
        max_length=40,
        json_schema_extra=layout(),
    )
    # Off by default: what is free stays the only way until somebody says
    # otherwise; the ceiling and the question hold either way (D490, D491).
    paid_conveniences: bool = Field(
        default=False,
        title=N_("Allow paid queries for convenience"),
        description=N_(
            "BigQuery bills every query. Off, the app runs none of its own and does only what is free. "
            "On, it may run small paid queries itself, at least 10 MB each: to edit rows of a table with a primary key "
            "in the grid, show the Jobs, 30 days and Table storage reports, search columns in every table, show DDL "
            "exactly as BigQuery keeps it, and ask rather than refuse before a costly download. "
            "The cost ceiling and the question above the threshold still apply."
        ),
        json_schema_extra=layout(),
    )

    @field_validator("project")
    @classmethod
    def _project(cls, value: str) -> str:
        return "\n".join(checked_projects(value, PROJECT))

    @field_validator("more_projects")
    @classmethod
    def _more(cls, value: str) -> str:
        return "\n".join(checked_projects(value, PROJECT))


class BigqueryEmulator(BaseModel):
    """goccy's emulator, which takes any request (D489). For a test stand and a
    developer's own machine: it reaches nothing a person could not with curl."""

    model_config = ConfigDict(extra="forbid", title=N_("The BigQuery emulator"))

    auth: Literal["emulator"] = _auth_field("emulator")
    endpoint: str = Field(
        default="http://localhost:9050",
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

    @field_validator("project")
    @classmethod
    def _project(cls, value: str) -> str:
        found = checked_projects(value, EMULATED_PROJECT)
        if len(found) != 1:
            raise ValueError(say('"{name}" is not a Google Cloud project id', name=value))
        return found[0]


type BigqueryConnection = BigqueryAccount | BigqueryEmulator

BigqueryOptions = Annotated[BigqueryAccount | BigqueryEmulator, Field(discriminator="auth")]
