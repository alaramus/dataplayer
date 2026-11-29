"""How a Cloud Logging connection signs in and which project it reads (D497)."""

import re

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.cloud import account_field
from app.adapters.layout import layout
from app.core.translation import N_, say

# Google's project id: 6–30 lowercase letters, digits and hyphens, or one
# scoped to a domain (`example.com:project`).
PROJECT = re.compile(r"([a-z][a-z0-9.\-]{0,62}:)?[a-z][a-z0-9\-]{4,28}[a-z0-9]")


class CloudLoggingOptions(BaseModel):
    """A Google Cloud account's token and the project whose logs are read."""

    model_config = ConfigDict(extra="forbid", title=N_("A Google Cloud account"))

    account: str = account_field(
        "gcp",
        title=N_("Google Cloud account"),
        description=N_(
            "Logs Viewer reads the logs; Private Logs Viewer also reads the "
            "data access audit log"
        ),
    )
    project: str = Field(
        default="",
        max_length=100,
        title=N_("Project"),
        description=N_("Whose logs are read; empty is the key file's project"),
        json_schema_extra=layout(),
    )

    @field_validator("project")
    @classmethod
    def _a_project(cls, value: str) -> str:
        value = value.strip()
        if value != "" and PROJECT.fullmatch(value) is None:
            raise ValueError(say('"{name}" is not a Google Cloud project id', name=value))
        return value
