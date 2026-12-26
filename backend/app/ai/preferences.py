"""A person's keys and choices for the agent (D140).

A key is written, replaced, removed and checked, and never read back by anyone
but the runner that calls the provider with it. Gemini may be reached through
one of the person's Google Cloud accounts instead (D502), and Claude through
one of their AWS accounts on Amazon Bedrock (D509).
"""

import asyncio
import logging
import re
import uuid

from sqlmodel import select
from sqlmodel.ext.asyncio.session import AsyncSession
lazy import langchain_typesafe
lazy from langchain_core.tools import tool

from app.adapters.cloud import IssuedSecret
from app.adapters.cloud.requests import BedrockAccess, GoogleAccessToken
from app.adapters.protocol import AdapterError
from app.ai.attachments import RULES as ATTACHMENT_RULES
from app.ai.catalog import (
    ACCOUNT_KINDS,
    ACCOUNT_PROVIDERS,
    CHAT_PROVIDERS,
    PROVIDER_KEY_PAGES,
    PROVIDER_TITLES,
    PROVIDERS,
    AutoProvider,
    ChatProvider,
    ModelCatalog,
    ModelInfo,
    Provider,
    ReasoningEffort,
    auto_provider_of,
    effort_of,
)
from app.ai.models import (
    AgentModelPublic,
    AgentPreferences,
    AgentSettingsPublic,
    AgentSettingsUpdate,
    Conversation,
    ProviderAccount,
    ProviderAccountPublic,
    ProviderAccountWrite,
    ProviderKey,
    ProviderKeyCheck,
    ProviderKeyState,
)
from app.ai.providers import ChatModels
from app.ai.providers.credentials import (
    ApiKey,
    AwsBedrockAccess,
    Credential,
    GoogleCloudAccess,
    IssuedToken,
)
from app.connectors.cloud_accounts import OwnerCloud, get_own
from app.core import crypto
from app.core.schemas import get_datetime_utc
from app.core.translation import say

logger = logging.getLogger(__name__)

CHECK_TIMEOUT_SECONDS = 60.0
# Enough for a model that thinks before it answers, and little enough to cost
# nothing worth mentioning.
CHECK_OUTPUT_TOKENS = 2048
# An AWS region, as Bedrock is reached in one (D509).
AWS_REGION = re.compile(r"^[a-z]{2}(-[a-z]+)+-\d$")


async def _keys(session: AsyncSession, user_id: uuid.UUID) -> dict[str, ProviderKey]:
    rows = (
        await session.exec(select(ProviderKey).where(ProviderKey.user_id == user_id))
    ).all()
    return {row.provider: row for row in rows}


async def _accounts(
    session: AsyncSession, user_id: uuid.UUID
) -> dict[str, ProviderAccount]:
    rows = (
        await session.exec(select(ProviderAccount).where(ProviderAccount.user_id == user_id))
    ).all()
    return {row.provider: row for row in rows}


async def _reachable(session: AsyncSession, user_id: uuid.UUID) -> set[str]:
    """Providers this person can call: by a key, or through an account (D502)."""
    return set(await _keys(session, user_id)) | set(await _accounts(session, user_id))


async def can_call(session: AsyncSession, user_id: uuid.UUID, provider: ChatProvider) -> bool:
    return provider in await _reachable(session, user_id)


async def key_for(
    session: AsyncSession, user_id: uuid.UUID, provider: Provider
) -> str | None:
    row = await session.get(ProviderKey, (user_id, provider))
    if row is None:
        return None
    return crypto.decrypt(row.secret, purpose="connector").decode()


async def set_key(
    session: AsyncSession, user_id: uuid.UUID, provider: Provider, key: str
) -> None:
    row = await session.get(ProviderKey, (user_id, provider))
    # One way per provider: a key replaces the account it was reached through.
    account = await session.get(ProviderAccount, (user_id, provider))
    if account is not None:
        await session.delete(account)
    sealed = crypto.encrypt(key.encode(), purpose="connector")
    if row is None:
        row = ProviderKey(user_id=user_id, provider=provider, secret=sealed)
    else:
        row.secret = sealed
        row.updated_at = get_datetime_utc()
    session.add(row)
    await session.commit()


async def remove_key(
    session: AsyncSession, user_id: uuid.UUID, provider: Provider
) -> None:
    row = await session.get(ProviderKey, (user_id, provider))
    account = await session.get(ProviderAccount, (user_id, provider))
    for one in (row, account):
        if one is not None:
            await session.delete(one)
    await session.commit()


class CredentialRefused(Exception):
    """The account could not be asked for a token; the message is safe to show."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


async def _own_account(
    session: AsyncSession, user_id: uuid.UUID, provider: Provider, way: ProviderAccountWrite
) -> None:
    """The account is the person's and of the kind the provider takes."""
    kind = ACCOUNT_KINDS[provider]
    row = await get_own(session, account_id=way.account_id, owner_id=user_id)
    if kind == "gcp":
        if row is None:
            raise CredentialRefused(say("Choose one of your Google Cloud accounts"))
        if row.kind != "gcp":
            raise CredentialRefused(say("{name} is not an account of Google Cloud", name=row.name))
        return
    if row is None:
        raise CredentialRefused(say("Choose one of your AWS accounts"))
    if row.kind != "aws":
        raise CredentialRefused(say("{name} is not an account of Amazon Web Services", name=row.name))
    if not AWS_REGION.match(way.location):
        raise CredentialRefused(say("Choose the AWS region Bedrock answers in"))


async def set_account(
    session: AsyncSession, user_id: uuid.UUID, provider: Provider, way: ProviderAccountWrite
) -> None:
    """Reach the provider through a cloud account, in place of its key (D502, D509)."""
    if provider not in ACCOUNT_PROVIDERS:
        raise CredentialRefused(say("This model provider signs in with an API key only"))
    await _own_account(session, user_id, provider, way)
    key = await session.get(ProviderKey, (user_id, provider))
    if key is not None:
        await session.delete(key)
    row = await session.get(ProviderAccount, (user_id, provider))
    if row is None:
        row = ProviderAccount(
            user_id=user_id, provider=provider, account_id=way.account_id, location=way.location
        )
    row.account_id = way.account_id
    row.location = way.location
    row.project = way.project if ACCOUNT_KINDS[provider] == "gcp" else None
    row.updated_at = get_datetime_utc()
    session.add(row)
    await session.commit()


async def _vertex_access(user_id: uuid.UUID, way: ProviderAccountWrite) -> GoogleCloudAccess:
    """A first token now, so a refused account stops the answer before it
    starts, and a way to ask for the next one when it runs out."""
    cloud = OwnerCloud(user_id)

    async def issue() -> IssuedSecret:
        return await cloud.issue(way.account_id, ("gcp",), GoogleAccessToken())

    async def renew() -> IssuedToken:
        issued = await issue()
        return IssuedToken(value=issued.value, expires_at=issued.expires_at)

    try:
        first = await issue()
    except AdapterError as error:
        raise CredentialRefused(error.message) from None
    project = way.project or first.project
    if not project:
        raise CredentialRefused(say("This account names no project; name the project for Vertex AI"))
    return GoogleCloudAccess(
        project=project,
        location=way.location,
        token=IssuedToken(value=first.value, expires_at=first.expires_at),
        renew=renew,
    )


async def _bedrock_access(user_id: uuid.UUID, way: ProviderAccountWrite) -> AwsBedrockAccess:
    """The account's keys for this answer, and the Claude Bedrock offers it in
    the region; a refusing account stops the answer before it starts."""
    try:
        issued = await OwnerCloud(user_id).issue(way.account_id, ("aws",), BedrockAccess(way.location))
    except AdapterError as error:
        raise CredentialRefused(error.message) from None
    if issued.user is None:
        raise CredentialRefused(say("This server has no AWS credentials of its own to sign in with"))
    models = (issued.described or {}).get("models") or []
    return AwsBedrockAccess(
        region=way.location,
        access_key=issued.user,
        secret_key=issued.value,
        session_token=issued.session_token,
        models=tuple(str(one) for one in models),
    )


async def _account_access(
    user_id: uuid.UUID, provider: Provider, way: ProviderAccountWrite
) -> GoogleCloudAccess | AwsBedrockAccess:
    if ACCOUNT_KINDS[provider] == "aws":
        return await _bedrock_access(user_id, way)
    return await _vertex_access(user_id, way)


async def credential_for(
    session: AsyncSession, user_id: uuid.UUID, provider: ChatProvider
) -> Credential | None:
    """What the provider is called with, or None when the person set neither.

    Raises `CredentialRefused` when the account it is reached through refuses.
    """
    account = await session.get(ProviderAccount, (user_id, provider))
    if account is not None and provider in ACCOUNT_PROVIDERS:
        return await _account_access(
            user_id,
            provider,
            ProviderAccountWrite(
                account_id=account.account_id, location=account.location, project=account.project
            ),
        )
    key = await key_for(session, user_id, provider)
    return None if key is None else ApiKey(key)


async def _stored(session: AsyncSession, user_id: uuid.UUID) -> AgentPreferences:
    row = await session.get(AgentPreferences, user_id)
    return row if row is not None else AgentPreferences(user_id=user_id)


async def settings_of(
    session: AsyncSession, user_id: uuid.UUID, models: ModelCatalog
) -> AgentSettingsPublic:
    stored = await _stored(session, user_id)
    keys = await _keys(session, user_id)
    accounts = await _accounts(session, user_id)
    chosen = models.find(stored.model_key)
    return AgentSettingsPublic(
        model_key=chosen.key if chosen else None,
        auto_provider=auto_provider_of(stored.auto_provider) if chosen else None,
        effort=effort_of(stored.effort),
        model_missing=stored.model_key is not None and chosen is None,
        allow_all_changes=stored.allow_all_changes,
        keys=[
            ProviderKeyState(
                provider=p,
                set=p in keys or p in accounts,
                key_page=PROVIDER_KEY_PAGES[p],
                takes_account=p in ACCOUNT_PROVIDERS,
                account_kind=ACCOUNT_KINDS.get(p),
                account=(
                    ProviderAccountPublic(
                        account_id=accounts[p].account_id,
                        location=accounts[p].location,
                        project=accounts[p].project,
                    )
                    if p in accounts
                    else None
                ),
            )
            for p in PROVIDERS
        ],
        attachments=ATTACHMENT_RULES,
    )


class SettingsRefused(Exception):
    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


async def check_auto_choice(
    session: AsyncSession,
    user_id: uuid.UUID,
    auto_provider: AutoProvider,
    fallback: ModelInfo | None,
) -> None:
    """Refuse a Jev choice that could not answer (D157).

    The fallback answers whenever Jev cannot, so it must be callable: across
    every provider it may be any keyed model, within one it must be of it.
    """
    if fallback is None:
        raise SettingsRefused(say("Choose a fallback model first"))
    if auto_provider == "all":
        if not await can_call(session, user_id, fallback.provider):
            raise SettingsRefused(
                say("Set the {provider} API key first", provider=PROVIDER_TITLES[fallback.provider])
            )
    else:
        if fallback.provider != auto_provider:
            raise SettingsRefused(say("Choose a fallback model from this provider"))
        if not await can_call(session, user_id, auto_provider):
            raise SettingsRefused(say("Set this model provider's API key first"))
    if await key_for(session, user_id, "typesafe") is None:
        raise SettingsRefused(say("Set a Jev API key first"))


async def update_settings(
    session: AsyncSession,
    user_id: uuid.UUID,
    update: AgentSettingsUpdate,
    models: ModelCatalog,
) -> AgentSettingsPublic:
    stored = await _stored(session, user_id)
    if "model_key" in update.model_fields_set:
        if update.model_key is not None and models.find(update.model_key) is None:
            raise SettingsRefused(say("That model is not in the list"))
        stored.model_key = update.model_key
        if "auto_provider" not in update.model_fields_set:
            stored.auto_provider = None
    if "auto_provider" in update.model_fields_set:
        if update.auto_provider is not None:
            await check_auto_choice(
                session, user_id, update.auto_provider,
                models.find(update.model_key or stored.model_key),
            )
        stored.auto_provider = update.auto_provider
    if "effort" in update.model_fields_set:
        stored.effort = update.effort
    if update.allow_all_changes is not None:
        stored.allow_all_changes = update.allow_all_changes
    session.add(stored)
    await session.commit()
    return await settings_of(session, user_id, models)


async def remember_model(
    session: AsyncSession, user_id: uuid.UUID, model_key: str,
    auto_provider: AutoProvider | None = None,
) -> None:
    """A model chosen in a chat is what the next chat starts with too (D140).

    Staged and not committed: the conversation's own change commits both, so
    the chat and the settings never disagree about the last model chosen.
    """
    stored = await _stored(session, user_id)
    stored.model_key = model_key
    stored.auto_provider = auto_provider
    session.add(stored)


async def remember_effort(
    session: AsyncSession, user_id: uuid.UUID, effort: ReasoningEffort | None
) -> None:
    """An effort chosen in a chat is the person's too (D140).

    Staged and not committed, like `remember_model`: the conversation's own
    change commits both.
    """
    stored = await _stored(session, user_id)
    stored.effort = effort
    session.add(stored)


async def chosen_model(
    session: AsyncSession, user_id: uuid.UUID, models: ModelCatalog
) -> ModelInfo | None:
    return models.find((await _stored(session, user_id)).model_key)


async def model_for(
    session: AsyncSession,
    user_id: uuid.UUID,
    conversation: Conversation,
    models: ModelCatalog,
) -> ModelInfo | None:
    """The model a conversation is answered with (D140).

    Its own when it names one; otherwise the person's choice. A conversation
    naming a model the list no longer has falls back the same way a stored
    choice does, rather than refusing to answer at all.
    """
    return models.find(conversation.model_key) or await chosen_model(
        session, user_id, models
    )


async def effort_for(
    session: AsyncSession, user_id: uuid.UUID, conversation: Conversation
) -> ReasoningEffort | None:
    """The effort a conversation is answered with (D140).

    Its own when it names one; otherwise the person's. None sends no
    effort, and the model answers at its own default.
    """
    own = effort_of(conversation.effort)
    if own is not None:
        return own
    return effort_of((await _stored(session, user_id)).effort)


async def default_effort(
    session: AsyncSession, user_id: uuid.UUID
) -> ReasoningEffort | None:
    """The person's effort, for a chat that names no model of its own."""
    return effort_of((await _stored(session, user_id)).effort)


async def auto_provider_for(
    session: AsyncSession, user_id: uuid.UUID, conversation: Conversation
) -> AutoProvider | None:
    stored = (
        conversation.auto_provider
        if conversation.model_key is not None
        else (await _stored(session, user_id)).auto_provider
    )
    return auto_provider_of(stored)


async def keyed_chat_providers(
    session: AsyncSession, user_id: uuid.UUID
) -> list[ChatProvider]:
    """Every chat provider this person has a key for, in catalog order (D157).

    Read at the start of an answer rather than trusted from a stored choice:
    a key removed after the choice still routes only where a call can go.
    """
    reachable = await _reachable(session, user_id)
    return [provider for provider in CHAT_PROVIDERS if provider in reachable]


async def models_for(
    session: AsyncSession, user_id: uuid.UUID, models: ModelCatalog
) -> list[AgentModelPublic]:
    keys = await _reachable(session, user_id)
    return [
        AgentModelPublic(
            key=model.key,
            provider=model.provider,
            provider_label=PROVIDER_TITLES[model.provider],
            id=model.id,
            name=model.name,
            context_window=model.context_window,
            max_output_tokens=model.max_output_tokens,
            reasoning=model.reasoning,
            image_input=model.image_input,
            available=model.provider in keys,
        )
        # Grouped by provider in the order the providers are listed, the file's
        # own order within each: the client draws the groups as they arrive.
        for model in sorted(models.models, key=lambda one: PROVIDERS.index(one.provider))
    ]


def ping() -> str:
    """Answer that the connection works. Call it when asked to check."""
    return "pong"


async def check_key(
    session: AsyncSession,
    user_id: uuid.UUID,
    provider: Provider,
    models: ModelCatalog,
    chat_models: ChatModels,
    candidate: str | None = None,
    account: ProviderAccountWrite | None = None,
) -> ProviderKeyCheck:
    """A small call that uses a tool, which also proves the model can call one.

    The model is the one chosen when it belongs to this provider, otherwise
    the first the list has for it.

    A key typed into the form is checked as it stands, before anybody decides
    to keep it; nothing is written either way. Without one the stored key is
    checked. An account chosen in the window is checked the same way (D502).
    """
    if provider == "typesafe":
        key = candidate if candidate is not None else await key_for(session, user_id, provider)
        if key is None:
            return ProviderKeyCheck(ok=False, message=say("No key is set for this provider"))
        try:
            async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
                answer = await langchain_typesafe.TypeSafeClassifier(api_key=key).ainvoke(
                    {
                        "state": "Check the Jev API key.",
                        "questions": {
                            "ready": langchain_typesafe.Noul(instructions="Is this a key check?")
                        },
                    }
                )
            if "ready" in answer.nouls:
                return ProviderKeyCheck(ok=True, message=say("The Jev key works"))
        except Exception as error:  # noqa: BLE001 - provider text must stay private
            logger.info("A Jev key check failed: %s", type(error).__name__)
        return ProviderKeyCheck(ok=False, message=say("The Jev key could not be verified"))
    credential: Credential | None
    try:
        if account is not None:
            if provider not in ACCOUNT_PROVIDERS:
                return ProviderKeyCheck(
                    ok=False, message=say("This model provider signs in with an API key only")
                )
            await _own_account(session, user_id, provider, account)
            credential = await _account_access(user_id, provider, account)
        elif candidate is not None:
            credential = ApiKey(candidate)
        else:
            credential = await credential_for(session, user_id, provider)
    except CredentialRefused as refused:
        return ProviderKeyCheck(ok=False, message=refused.message)
    if credential is None:
        return ProviderKeyCheck(ok=False, message=say("No key is set for this provider"))
    chosen = await chosen_model(session, user_id, models)
    model = (
        chosen
        if chosen is not None and chosen.provider == provider
        else next((m for m in models.models if m.provider == provider), None)
    )
    if model is None:
        return ProviderKeyCheck(ok=False, message=say("The list has no model of this provider"))
    chat = chat_models.build(model, credential, max_output_tokens=CHECK_OUTPUT_TOKENS)
    try:
        async with asyncio.timeout(CHECK_TIMEOUT_SECONDS):
            chat_answer = await chat.bind_tools([tool(ping)]).ainvoke(
                "Call the ping tool to check the connection."
            )
    except TimeoutError:
        return ProviderKeyCheck(ok=False, message=say("The provider did not answer in time"))
    except Exception as error:  # noqa: BLE001 - reduced to a sentence below
        # By type only: a provider's text may carry the request it failed on.
        logger.info("A key check failed: %s", type(error).__name__)
        sentence = chat_models.sentence(model, error)
        return ProviderKeyCheck(ok=False, message=say(sentence))
    through_account = isinstance(credential, GoogleCloudAccess | AwsBedrockAccess)
    service = "Amazon Bedrock" if isinstance(credential, AwsBedrockAccess) else "Vertex AI"
    if not getattr(chat_answer, "tool_calls", None):
        return ProviderKeyCheck(
            ok=True,
            message=(
                say("The account works, but {model} did not call a tool when asked", model=model.name)
                if through_account
                else say("The key works, but {model} did not call a tool when asked", model=model.name)
            ),
        )
    return ProviderKeyCheck(
        ok=True,
        message=(
            say("The account works with {model} on {service}", model=model.name, service=service)
            if through_account
            else say("The key works with {model}", model=model.name)
        ),
    )
