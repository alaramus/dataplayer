# Gemini on Vertex AI through a Google Cloud account

Date: 2026-11-29. Decision: D502.

Gemini is reached by a key from Google AI Studio. Many people who already
open BigQuery, GCS or GKE here with a Google Cloud account (D451) would rather
call the same models on Vertex AI: no second secret, the bill goes to a project
they already pay for, the data stays under their organisation's policies, and
some organisations allow Vertex and refuse AI Studio keys.

## What is decided

Gemini's key window offers two ways in: an API key, or a Google Cloud account
with a location (`global` by default) and, optionally, a project. One way at a
time per provider: storing one removes the other, and Clear removes whichever
is set. The model list, Jev's routing (D157) and every "is there a key"
question count either way. The location is a choice of what Vertex AI's
`locations.list` answers for the project, as an AWS region is a choice of what
Amazon answers (D461); the field falls back to typing when Google refuses.

The account is one of the person's own Google Cloud accounts, checked to be
theirs and of kind `gcp` when it is stored. A row in `provideraccount` names
it, with the location and the project, and goes with the account when the
account is deleted: an account's `used_by` lists connections, and the agent is
not a connection, so a refusal there would name nothing the person could find.

At the start of an answer, the quick chat, a check and a title, the server
asks the account for a `cloud-platform` token through the cloud accounts'
issuer and cache (D449), the same path a BigQuery connection takes. The first
token is asked for before the run is recorded, so a refused account answers the
send with its own sentence instead of a failed run. The project is the one named,
else the account's own (the key file's, or the server's for `gcp_adc`); with
neither, the send is refused and asks for one.

The Gemini client is LangChain's `ChatGoogleGenerativeAI` with `vertexai=True`,
the project, the location and a credentials object of our own. google-genai
refreshes credentials in a thread of its own (`asyncio.to_thread`), so the
object's `refresh` asks the account for a new token on the event loop the
answer runs on and waits for it there: an answer longer than the token's hour
keeps going. A refresh asked on the loop's own thread would wait forever and is
refused.

A 403 that names Vertex AI (`aiplatform`) or a refused refresh is said as the
account's failure, naming the Vertex AI User role and the Vertex AI API, not as
"the provider refused the key".

## Rejected

- **Claude through Vertex AI in the same step.** The same window shape would
  carry it; it waits until someone asks, because Anthropic on Vertex has its own
  regions, quotas and model ids to keep in the catalog.
- **A token fixed for the whole answer.** Simpler, and a long tool loop would
  stop after an hour with a refused key.
- **The model ids of Vertex in a second list.** Gemini's ids are the same on
  both, and the catalog stays one list (D140).
