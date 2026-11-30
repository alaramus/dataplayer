"""The AWS CLI as a DynamoDB terminal (D521): what the container is given.

DynamoDB Local's way needs no server for this; the account's is answered by
moto, so the session keys are moto's, not AWS's.
"""

import asyncio
import json
import subprocess
import time
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest
from moto import mock_aws

from app.adapters.cloud import AccountKind, IssuedSecret, SecretRequest
from app.adapters.dynamodb.adapter import DynamodbAdapter
from app.adapters.dynamodb.console import IMAGE
from app.adapters.dynamodb.options import DynamodbAccount, DynamodbLocal
from app.adapters.registry import AdapterContext
from app.services.consoles import console_body
from tests.adapters.dynamodb_stand import endpoint

ACCOUNT = str(uuid.uuid4())
KEY = "AKIALASTINGKEY000001"
SECRET = "lasting-secret-of-the-account"


class FakeCloud:
    def __init__(self, token: str | None = None) -> None:
        self.token = token

    async def issue(
        self, account_id: uuid.UUID, kinds: tuple[AccountKind, ...], request: SecretRequest
    ) -> IssuedSecret:
        return IssuedSecret(
            value=SECRET, user=KEY, session_token=self.token, expires_at=time.time() + 3600, region="eu-west-1"
        )


@pytest.fixture
def aws(monkeypatch: pytest.MonkeyPatch) -> Iterator[None]:
    for name in ("AWS_PROFILE", "AWS_ENDPOINT_URL", "AWS_ENDPOINT_URL_DYNAMODB", "AWS_ENDPOINT_URL_STS"):
        monkeypatch.delenv(name, raising=False)
    with mock_aws():
        yield


def _account(cloud: FakeCloud) -> DynamodbAdapter:
    options = DynamodbAccount.model_validate({"account": ACCOUNT})
    return DynamodbAdapter(options, AdapterContext(home_dir=Path("."), cloud=cloud))


async def test_dynamodb_local_is_named_by_its_address_and_key() -> None:
    options = DynamodbLocal(endpoint="http://dynamodb:8000", access_key_id="tenant", region="eu-north-1")
    program = await DynamodbAdapter(options, AdapterContext(home_dir=Path("."))).console_program()
    assert program.image == IMAGE and program.entrypoint == ("sh",)
    assert program.environment["AWS_ENDPOINT_URL_DYNAMODB"] == "http://dynamodb:8000"
    assert program.environment["AWS_REGION"] == "eu-north-1"
    assert program.environment["DP_AWS_KEY"] == "tenant"
    body = console_body(program, {})
    assert body["Entrypoint"] == ["sh"]
    # The keys are taken out of the environment before bash starts, and no
    # history is kept.
    script = program.argv[-1]
    assert "unset DP_AWS_KEY DP_AWS_SECRET DP_AWS_TOKEN" in script
    assert "cli_history = disabled" in script and "unset HISTFILE" in program.environment["DP_RC"]


@pytest.mark.usefixtures("aws")
async def test_an_accounts_lasting_key_stays_here_and_a_session_goes() -> None:
    program = await _account(FakeCloud()).console_program()
    environment = program.environment
    assert environment["AWS_REGION"] == "eu-west-1"
    assert environment["DP_AWS_TOKEN"] and environment["DP_AWS_KEY"] != KEY
    assert SECRET not in json.dumps(dict(environment)) and SECRET not in " ".join(program.argv)
    assert "AWS_ENDPOINT_URL_DYNAMODB" not in environment
    assert SECRET not in repr(program) and environment["DP_AWS_SECRET"] not in repr(program)


@pytest.mark.usefixtures("aws")
async def test_keys_already_a_sessions_are_passed_on() -> None:
    program = await _account(FakeCloud(token="role-session")).console_program()
    assert program.environment["DP_AWS_KEY"] == KEY
    assert program.environment["DP_AWS_TOKEN"] == "role-session"


def _docker_can_run(image: str) -> bool:
    try:
        found = subprocess.run(["docker", "image", "inspect", image], capture_output=True, timeout=20)  # noqa: S607 - the test machine's docker
    except (OSError, subprocess.TimeoutExpired):
        return False
    return found.returncode == 0


async def test_the_cli_in_its_image_reads_dynamodb_local() -> None:
    """The script run as the container runs it, against the test server, with
    a command in place of the person typing; no shell history is written."""
    url = endpoint()
    if not _docker_can_run(IMAGE):
        pytest.skip(f"docker pull {IMAGE}")
    options = DynamodbLocal(endpoint=url.replace("127.0.0.1", "host.docker.internal"))
    program = await DynamodbAdapter(options, AdapterContext(home_dir=Path("."))).console_program()
    script = program.argv[-1].replace(
        "exec bash --rcfile /tmp/awsrc -i",
        "env | grep -c DP_AWS_ || true; aws dynamodb list-tables --output json; ls -a $HOME",
    )
    environment: list[str] = []
    for name, value in program.environment.items():
        environment += ["-e", f"{name}={value}"]
    ran = await asyncio.to_thread(
        subprocess.run,  # noqa: S603 - fixed arguments to the test machine's docker
        ["docker", "run", "--rm", *environment, "--entrypoint", "sh", IMAGE, "-c", script],  # noqa: S607 - the test machine's docker
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert ran.returncode == 0, ran.stderr
    lines = ran.stdout.splitlines()
    assert lines[0] == "0"
    listed: Any = json.loads("\n".join(line for line in lines[1:] if not line.startswith(".")))
    assert "TableNames" in listed
    assert ".bash_history" not in lines
    assert "LESSHISTFILE=-" in program.environment["DP_RC"]
