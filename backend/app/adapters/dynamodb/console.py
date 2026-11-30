"""The AWS CLI as a DynamoDB connection's terminal (D286, D521).

bash in Amazon's own image, the CLI signed in for this connection: DynamoDB
Local's address in `AWS_ENDPOINT_URL_DYNAMODB` with its fixed key, or an
account's keys for an hour. The keys reach the container in its environment
and are written into `~/.aws/credentials` before bash starts, then taken out
of the environment, so `env` in the terminal does not show them. Neither
bash's history nor the CLI's is kept.
"""

from app.adapters.cloud import IssuedSecret
from app.adapters.dynamodb.options import LOCAL_REGION, DynamodbLocal
from app.adapters.dynamodb.session import LOCAL_SECRET, DynamodbSession
from app.adapters.protocol import AdapterError
from app.adapters.terminal import ConsoleProgram
from app.core.translation import say

IMAGE = "amazon/aws-cli:2.42.7"

KEY_VARIABLE = "DP_AWS_KEY"
SECRET_VARIABLE = "DP_AWS_SECRET"
TOKEN_VARIABLE = "DP_AWS_TOKEN"
RC_VARIABLE = "DP_RC"
NOTE_VARIABLE = "DP_NOTE"

RC_PATH = "/tmp/awsrc"
# What an account's keys last in a terminal: GetSessionToken's floor is 15
# minutes, and an hour is what a role's keys last (D449).
SESSION_SECONDS = 3600

_RC = (
    # Neither bash nor the pager the CLI pipes into keeps what was typed.
    "unset HISTFILE\n"
    "export LESSHISTFILE=-\n"
    "PS1='\\W \\$ '\n"
    f'printf "%s\\n\\n" "${NOTE_VARIABLE}"\n'
    f"unset {NOTE_VARIABLE}\n"
)

# The keys written for the CLI, the environment emptied of them, then bash.
_SCRIPT = (
    'umask 077; mkdir -p "$HOME/.aws"; '
    f"printf '[default]\\naws_access_key_id = %s\\naws_secret_access_key = %s\\n' "
    f'"${KEY_VARIABLE}" "${SECRET_VARIABLE}" > "$HOME/.aws/credentials"; '
    f'if [ -n "${TOKEN_VARIABLE}" ]; then '
    f"printf 'aws_session_token = %s\\n' \"${TOKEN_VARIABLE}\" >> \"$HOME/.aws/credentials\"; fi; "
    "printf '[default]\\ncli_history = disabled\\n' > \"$HOME/.aws/config\"; "
    f'printf "%s" "${RC_VARIABLE}" > {RC_PATH}; '
    f"unset {KEY_VARIABLE} {SECRET_VARIABLE} {TOKEN_VARIABLE} {RC_VARIABLE}; "
    f"exec bash --rcfile {RC_PATH} -i"
)


async def _account_keys(session: DynamodbSession) -> IssuedSecret:
    """The account's keys if they are already a session's, else an hour's
    session made from them: a key that never expires stays on this server."""
    keys = await session.api.keys()
    if keys.session_token:
        return keys
    answer = await session.api.call("sts", "get_session_token", {"DurationSeconds": SESSION_SECONDS})
    made = answer.get("Credentials") or {}
    key, secret, token = made.get("AccessKeyId"), made.get("SecretAccessKey"), made.get("SessionToken")
    if not (isinstance(key, str) and isinstance(secret, str) and isinstance(token, str)):
        raise AdapterError("auth", say("AWS made no session keys for the terminal"))
    return IssuedSecret(value=secret, user=key, session_token=token, expires_at=None)


async def console_program(session: DynamodbSession) -> ConsoleProgram:
    options = session.options
    environment: dict[str, str] = {}
    if isinstance(options, DynamodbLocal):
        keys = IssuedSecret(value=LOCAL_SECRET, user=options.access_key_id, expires_at=None)
        region = options.region or LOCAL_REGION
        # What `--endpoint-url` says, for every DynamoDB command.
        environment["AWS_ENDPOINT_URL_DYNAMODB"] = options.endpoint
        note = say(
            "The AWS CLI is set up for DynamoDB Local at {endpoint}. Try: "
            "aws dynamodb list-tables · aws dynamodb describe-table --table-name NAME · "
            "aws dynamodb scan --table-name NAME --max-items 10",
            endpoint=options.endpoint,
        )
    else:
        keys = await _account_keys(session)
        region = await session.region()
        note = say(
            "The AWS CLI is signed in to the connection's account in {region} for an hour. Try: "
            "aws dynamodb list-tables · aws dynamodb describe-table --table-name NAME · "
            "aws dynamodb scan --table-name NAME --max-items 10",
            region=region,
        )
    environment.update(
        {
            "AWS_REGION": region,
            KEY_VARIABLE: keys.user or "",
            SECRET_VARIABLE: keys.value,
            TOKEN_VARIABLE: keys.session_token or "",
            RC_VARIABLE: _RC,
            NOTE_VARIABLE: note,
        }
    )
    return ConsoleProgram(image=IMAGE, argv=("-c", _SCRIPT), environment=environment, entrypoint=("sh",))
