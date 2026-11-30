# The AWS CLI as a DynamoDB terminal

Date: 2026-11-30. Decision D521.

## Why

DynamoDB's own client is the AWS CLI: `aws dynamodb scan`, `put-item`,
`update-table`, `wait table-exists`. MongoDB, PostgreSQL, Redis, Kafka and
Cassandra each have their client program as a terminal, run in a container
(D286). DynamoDB had only the PartiQL console (D516), which covers reading
and changing items but not the API's other operations.

## What was weighed

- **The CLI's auto-prompt as the program** (`aws --cli-auto-prompt`). It runs
  one command and exits, so the terminal would end after each.
- **bash with the CLI**, as Kafka's tools run in bash (D307). Chosen: every
  `aws` command, pipes and `jq`-less `--query` work as they do on a laptop.
- **Keys as `AWS_ACCESS_KEY_ID` in the environment**, which the CLI reads
  itself. Simple, but `env` in the terminal prints them. Rejected for a
  credentials file written before bash starts, the variables then unset.
- **An account's own keys passed on.** For an access key that never expires,
  that is a lasting secret in a container. Rejected: STS `GetSessionToken`
  makes an hour's keys from it; keys already a session's (an assumed role,
  the server's own chain) are passed on as they are.
- **`--endpoint-url` added by a wrapper function** for DynamoDB Local. The
  CLI's `AWS_ENDPOINT_URL_DYNAMODB` (version 2.13 on) says the same for every
  DynamoDB command and leaves other services alone. Chosen.

The image's entrypoint is `aws`, so `ConsoleProgram` gains an optional
`entrypoint`, written as the container's `Entrypoint`; other consoles leave
it empty and keep their image's own.

## Decision

**D521.** A DynamoDB connection's terminal is bash in
`amazon/aws-cli:2.42.7`. DynamoDB Local: its endpoint in
`AWS_ENDPOINT_URL_DYNAMODB`, its access key. An account: its keys if they are
a session's, else an hour's from `GetSessionToken`; the connection's region,
else the account's. The keys are written to `~/.aws/credentials` and unset
before bash starts; bash keeps no history and the CLI's history is disabled.

Checked: the script run in the image against DynamoDB Local 3.1.0 lists its
tables, leaves no `DP_AWS_` variable and writes no `.bash_history`.
`GetSessionToken` was answered by moto only; no real account was used.
