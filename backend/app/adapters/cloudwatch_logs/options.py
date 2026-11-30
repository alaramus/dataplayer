"""How a CloudWatch Logs connection signs in and which region it reads (D505)."""

from pydantic import BaseModel, ConfigDict

from app.adapters.cloud import account_field
from app.adapters.cloud.signin import region_field
from app.core.translation import N_


class CloudwatchLogsOptions(BaseModel):
    """An AWS account's keys and the region whose logs and trail are read."""

    model_config = ConfigDict(extra="forbid", title=N_("An AWS account"))

    account: str = account_field(
        "aws",
        title=N_("AWS account"),
        description=N_(
            "CloudWatchLogsReadOnlyAccess reads the log groups; AWSCloudTrail_ReadOnlyAccess the trail"
        ),
    )
    region: str = region_field()
