"""How a DynamoDB connection signs in, and where (D511).

An AWS account and a region, as CloudWatch's (D505); or DynamoDB Local at its
own address, which takes any key and needs no account. A local key is a plain
name: without `-sharedDb` DynamoDB Local keeps a set of tables per key and
region, so the key chooses which set is read.
"""

from typing import Annotated, Any, Literal

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.adapters.addresses import http_origin
from app.adapters.cloud import account_field
from app.adapters.cloud.signin import region_field
from app.adapters.layout import layout
from app.core.translation import N_, say

LOCAL_REGION = "us-east-1"


def _auth_method_field(method: str) -> Any:
    return Field(default=method, title=N_("Authentication"), json_schema_extra=layout())


class DynamodbAccount(BaseModel):
    """One of the owner's AWS accounts and the region whose tables are read."""

    model_config = ConfigDict(extra="forbid", title=N_("AWS account"))

    auth_method: Literal["aws_account"] = _auth_method_field("aws_account")
    account: str = account_field(
        "aws",
        title=N_("AWS account"),
        description=N_(
            "AmazonDynamoDBReadOnlyAccess reads the tables; changing them needs AmazonDynamoDBFullAccess"
        ),
    )
    region: str = region_field()


class DynamodbLocal(BaseModel):
    """DynamoDB Local, or another server that speaks DynamoDB's API, at its address."""

    model_config = ConfigDict(extra="forbid", title=N_("DynamoDB Local"))

    auth_method: Literal["local"] = _auth_method_field("local")
    endpoint: str = Field(
        min_length=1,
        max_length=512,
        title=N_("Endpoint"),
        description=N_("Such as http://localhost:8000"),
        json_schema_extra=layout(row="where"),
    )
    # Empty is us-east-1: switching the form from an account keeps that
    # variant's empty region, and a region DynamoDB Local is given only
    # chooses which tables it keeps apart.
    region: str = Field(
        default=LOCAL_REGION,
        max_length=64,
        pattern=r"^[a-z0-9-]*$",
        title=N_("Region"),
        description=N_("Empty is us-east-1"),
        json_schema_extra=layout(row="where"),
    )
    access_key_id: str = Field(
        default="local",
        min_length=1,
        max_length=128,
        pattern=r"^[A-Za-z0-9_-]+$",
        title=N_("Access key"),
        description=N_("Without -sharedDb, DynamoDB Local keeps the tables of each key apart"),
        json_schema_extra=layout(),
    )

    @field_validator("endpoint")
    @classmethod
    def _an_address(cls, value: str) -> str:
        # `host:port`, as a service started here is named, is plain HTTP.
        value = value.strip()
        if value and "://" not in value:
            value = f"http://{value}"
        found = http_origin(value, say("The endpoint must be an http or https address"))
        if not found:
            raise ValueError(say("The endpoint must be an http or https address"))
        return found


DynamodbOptions = Annotated[DynamodbAccount | DynamodbLocal, Field(discriminator="auth_method")]
