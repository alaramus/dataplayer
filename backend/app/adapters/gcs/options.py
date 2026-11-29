"""How a Google Cloud Storage connection signs in and where it stands (D493).

One way of signing in: one of the owner's Google Cloud accounts, whose token
is asked for as the connection needs it. Where browsing stands — a bucket and
a folder in it, or every bucket of the project — is judged by the containment
rule node ids are, so a folder cannot be a way out of the root.
"""

import re
from pathlib import PurePosixPath
from typing import Self

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.adapters.cloud import account_field
from app.adapters.explorer.storage import stays_inside_root
from app.adapters.layout import layout
from app.core.translation import N_, say

# Google's project id: 6–30 lowercase letters, digits and hyphens, or one
# scoped to a domain (`example.com:project`).
PROJECT = re.compile(r"([a-z][a-z0-9.\-]{0,62}:)?[a-z][a-z0-9\-]{4,28}[a-z0-9]")
# A bucket's name as Google names them, dots included (D381's rules and more).
BUCKET = re.compile(r"[a-z0-9][a-z0-9._\-]{1,220}[a-z0-9]")
# Where a new bucket is made when the form names nowhere: Google's own default.
DEFAULT_LOCATION = "US"


class GcsAccount(BaseModel):
    """A Google Cloud account's token, asked for as the connection needs it."""

    model_config = ConfigDict(extra="forbid", title=N_("A Google Cloud account"))

    account: str = account_field(
        "gcp",
        title=N_("Google Cloud account"),
        description=N_(
            "Its IAM roles decide what it may do: Storage Object Viewer to read, "
            "Storage Object User to write, Storage Admin for buckets"
        ),
    )
    project: str = Field(
        default="",
        max_length=100,
        title=N_("Project"),
        description=N_("Where buckets are listed and made; empty is the key file's project"),
        json_schema_extra=layout(row="where"),
    )
    location: str = Field(
        default=DEFAULT_LOCATION,
        max_length=64,
        pattern=r"^[A-Za-z0-9-]+$",
        title=N_("Location of new buckets"),
        description=N_("A region such as EUROPE-WEST1, or US, EU or ASIA"),
        json_schema_extra=layout(row="where"),
    )
    bucket: str = Field(
        default="",
        max_length=222,
        title=N_("Bucket"),
        description=N_("Empty shows every bucket of the project"),
        json_schema_extra=layout(row="bucket"),
    )
    prefix: str = Field(
        default="",
        max_length=1024,
        title=N_("Folder"),
        description=N_("Where browsing starts inside the bucket"),
        json_schema_extra=layout(row="bucket"),
    )
    show_versions: bool = Field(
        default=False,
        title=N_("Show old versions"),
        description=N_(
            "A file's noncurrent versions beside it, read-only, in a bucket that keeps them"
        ),
        json_schema_extra=layout(),
    )

    @field_validator("project")
    @classmethod
    def _a_project(cls, value: str) -> str:
        value = value.strip()
        if value != "" and PROJECT.fullmatch(value) is None:
            raise ValueError(say('"{name}" is not a Google Cloud project id', name=value))
        return value

    @field_validator("location")
    @classmethod
    def _upper(cls, value: str) -> str:
        return value.strip().upper()

    @field_validator("bucket")
    @classmethod
    def _a_bucket(cls, value: str) -> str:
        value = value.strip()
        if value != "" and BUCKET.fullmatch(value) is None:
            raise ValueError(say("A bucket is one name, without slashes"))
        return value

    @field_validator("prefix")
    @classmethod
    def _stays_inside(cls, value: str) -> str:
        value = value.strip().strip("/")
        if not stays_inside_root(value):
            raise ValueError(say("The folder must stay inside the bucket"))
        return "/".join(PurePosixPath(value).parts)

    @model_validator(mode="after")
    def _prefix_in_a_bucket(self) -> Self:
        if self.prefix != "" and self.bucket == "":
            raise ValueError(say("A folder needs the bucket it is in"))
        return self


GcsOptions = GcsAccount
