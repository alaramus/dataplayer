"""The agent's API: models, keys and choices, conversations and their answers."""

import uuid
from typing import Annotated, Any

from fastapi import (
    APIRouter,
    File,
    Form,
    HTTPException,
    Query,
    Response,
    UploadFile,
    status,
)
from pydantic import Json, ValidationError
from sqlmodel import col, update

from app.ai import attachments, conversations, preferences, quick_chat
from app.ai.catalog import Provider, catalog
from app.ai.content import opened, opened_bytes, sealed
from app.ai.conversations import NEW_CHAT
from app.ai.models import (
    TERMINAL,
    AgentAnswer,
    AgentModelPublic,
    AgentRun,
    AgentRunPublic,
    AgentSettingsPublic,
    AgentSettingsUpdate,
    ChatProjectPublic,
    ChatProjectsPublic,
    ChatProjectWrite,
    ConversationMessageCreate,
    ConversationPublic,
    ConversationsPublic,
    ConversationSummary,
    ConversationUpdate,
    ProjectChatsFate,
    ProviderAccountWrite,
    ProviderKeyCheck,
    ProviderKeyTry,
    ProviderKeyWrite,
    ScreenContexts,
)
from app.ai.runner import AgentRunnerDep, RunRefused
from app.connectors.content_tickets import content_disposition
from app.core.db import SessionDep
from app.core.problems import Problem
from app.core.schemas import Message
from app.core.translation import say
from app.realtime.topics import TopicsDep
from app.users.deps import CurrentUser

router = APIRouter(prefix="/ai", tags=["ai"])

@router.get("/quick-chats", response_model=list[quick_chat.QuickChatSummary])
async def list_quick_chats(
    session: SessionDep, current_user: CurrentUser, archived: bool = False
) -> Any:
    return await quick_chat.list_for_owner(session, current_user.id, archived=archived)


@router.post(
    "/quick-chats", response_model=quick_chat.QuickChatSummary,
    status_code=status.HTTP_201_CREATED,
)
async def create_quick_chat(session: SessionDep, current_user: CurrentUser) -> Any:
    chat = quick_chat.QuickConversation(
        owner_id=current_user.id, title=sealed(NEW_CHAT)
    )
    session.add(chat)
    await session.commit()
    return quick_chat.summary(chat)


@router.delete("/quick-chats/archived", response_model=Message)
async def delete_archived_quick_chats(
    session: SessionDep, current_user: CurrentUser
) -> Any:
    count = await quick_chat.delete_archived_for_owner(session, current_user.id)
    return Message(message=say("{count} quick chats deleted", count=count))


@router.get("/quick-chats/{chat_id}", response_model=quick_chat.QuickChatPublic)
async def read_quick_chat(
    session: SessionDep, current_user: CurrentUser, chat_id: uuid.UUID
) -> Any:
    chat = await quick_chat.get_for_owner(session, chat_id, current_user.id)
    if chat is None:
        raise Problem(404, "ai.quick_chat_not_found")
    return await quick_chat.public(session, chat)


@router.patch("/quick-chats/{chat_id}", response_model=quick_chat.QuickChatSummary)
async def update_quick_chat(
    session: SessionDep,
    current_user: CurrentUser,
    chat_id: uuid.UUID,
    body: quick_chat.QuickChatUpdate,
) -> Any:
    chat = await quick_chat.get_for_owner(session, chat_id, current_user.id)
    if chat is None:
        raise Problem(404, "ai.quick_chat_not_found")
    if "project_id" in body.model_fields_set and body.project_id is not None:
        project = await conversations.project_for_owner(session, body.project_id, current_user.id)
        if project is None:
            raise Problem(404, "ai.project_not_found")
    try:
        place = conversations.placement(
            body.pinned, "project_id" in body.model_fields_set, body.project_id
        )
    except ValueError as refused:
        raise HTTPException(status_code=422, detail={"message": str(refused)}) from refused
    if body.title is not None:
        if not body.title.strip():
            raise Problem(422, "ai.title_required")
        chat.title = sealed(body.title.strip())
    if place.pinned is not None:
        chat.pinned = place.pinned
    if body.archived is not None:
        chat.archived = body.archived
    if place.move:
        chat.project_id = place.project_id
    session.add(chat)
    await session.commit()
    return quick_chat.summary(chat)


@router.delete("/quick-chats/{chat_id}", response_model=Message)
async def delete_quick_chat(
    session: SessionDep, current_user: CurrentUser, chat_id: uuid.UUID
) -> Any:
    chat = await quick_chat.get_for_owner(session, chat_id, current_user.id)
    if chat is None:
        raise Problem(404, "ai.quick_chat_not_found")
    await session.delete(chat)
    await session.commit()
    return Message(message=say("Quick chat deleted"))


@router.post("/quick-chats/{chat_id}/messages", response_model=quick_chat.QuickChatPublic)
async def send_quick_chat_message(
    session: SessionDep,
    current_user: CurrentUser,
    runner: AgentRunnerDep,
    topics: TopicsDep,
    chat_id: uuid.UUID,
    body: quick_chat.QuickChatSend,
) -> Any:
    chat = await quick_chat.get_for_owner(session, chat_id, current_user.id)
    if chat is None:
        raise Problem(404, "ai.quick_chat_not_found")
    if body.model_key is not None and catalog().find(body.model_key) is None:
        raise Problem(422, "ai.unknown_model")
    try:
        return await quick_chat.send(
            session, chat, current_user.id, body, catalog(), runner.chat_models, topics,
            runner.quick_answers,
        )
    except ValueError as refused:
        raise HTTPException(status_code=422, detail={"message": str(refused)}) from refused
    except RuntimeError as failed:
        raise HTTPException(status_code=502, detail={"message": str(failed)}) from failed


@router.post("/quick-chats/{chat_id}/stop", response_model=Message)
async def stop_quick_chat_answer(
    current_user: CurrentUser, runner: AgentRunnerDep, chat_id: uuid.UUID
) -> Any:
    """Stops the answer a provider is writing; the send keeps what was written.

    Not an error when nothing is being written: Stop pressed as the answer
    ends is the same press, a moment late."""
    if runner.quick_answers.stop(chat_id, current_user.id):
        return Message(message=say("Stopped"))
    return Message(message=say("Nothing is being written"))


@router.post("/quick-chats/{chat_id}/browser-turns", response_model=quick_chat.BrowserTurn)
async def ask_quick_chat_in_browser(
    session: SessionDep,
    current_user: CurrentUser,
    chat_id: uuid.UUID,
    body: quick_chat.BrowserQuestion,
) -> Any:
    """Keeps a question the browser's own model will answer (D223)."""
    chat = await quick_chat.get_for_owner(session, chat_id, current_user.id)
    if chat is None:
        raise Problem(404, "ai.quick_chat_not_found")
    try:
        return await quick_chat.ask_in_browser(session, chat, body)
    except ValueError as refused:
        raise HTTPException(status_code=422, detail={"message": str(refused)}) from refused


@router.post(
    "/quick-chats/{chat_id}/browser-answers", response_model=quick_chat.QuickChatPublic
)
async def keep_quick_chat_browser_answer(
    session: SessionDep,
    current_user: CurrentUser,
    chat_id: uuid.UUID,
    body: quick_chat.BrowserAnswer,
) -> Any:
    chat = await quick_chat.get_for_owner(session, chat_id, current_user.id)
    if chat is None:
        raise Problem(404, "ai.quick_chat_not_found")
    try:
        return await quick_chat.answer_from_browser(session, chat, body)
    except ValueError as refused:
        raise HTTPException(status_code=409, detail={"message": str(refused)}) from refused


@router.get("/models", response_model=list[AgentModelPublic])
async def read_models(session: SessionDep, current_user: CurrentUser) -> Any:
    """Every model the list holds, and whether this person has a key for it (D140)."""
    return await preferences.models_for(session, current_user.id, catalog())


@router.get("/settings", response_model=AgentSettingsPublic)
async def read_settings(session: SessionDep, current_user: CurrentUser) -> Any:
    return await preferences.settings_of(session, current_user.id, catalog())


@router.patch("/settings", response_model=AgentSettingsPublic)
async def update_settings(
    session: SessionDep, current_user: CurrentUser, update: AgentSettingsUpdate
) -> Any:
    try:
        return await preferences.update_settings(
            session, current_user.id, update, catalog()
        )
    except preferences.SettingsRefused as refused:
        raise HTTPException(status_code=422, detail={"message": refused.message})


@router.put("/keys/{provider}", response_model=AgentSettingsPublic)
async def write_key(
    session: SessionDep,
    current_user: CurrentUser,
    runner: AgentRunnerDep,
    provider: Provider,
    body: ProviderKeyWrite,
) -> Any:
    """Set or replace a key. What comes back says it is set, never what it is."""
    if provider == "typesafe":
        checked = await preferences.check_key(
            session,
            current_user.id,
            provider,
            catalog(),
            runner.chat_models,
            candidate=body.key.get_secret_value(),
        )
        if not checked.ok:
            raise HTTPException(status_code=422, detail={"message": checked.message})
    await preferences.set_key(
        session, current_user.id, provider, body.key.get_secret_value()
    )
    return await preferences.settings_of(session, current_user.id, catalog())


@router.put("/keys/{provider}/account", response_model=AgentSettingsPublic)
async def write_account(
    session: SessionDep,
    current_user: CurrentUser,
    provider: Provider,
    body: ProviderAccountWrite,
) -> Any:
    """Reach the provider through a Google Cloud account instead of a key (D502)."""
    try:
        await preferences.set_account(session, current_user.id, provider, body)
    except preferences.CredentialRefused as refused:
        raise HTTPException(status_code=422, detail={"message": refused.message})
    return await preferences.settings_of(session, current_user.id, catalog())


@router.delete("/keys/{provider}", response_model=AgentSettingsPublic)
async def remove_key(
    session: SessionDep, current_user: CurrentUser, provider: Provider
) -> Any:
    await preferences.remove_key(session, current_user.id, provider)
    return await preferences.settings_of(session, current_user.id, catalog())


@router.post("/keys/{provider}/check", response_model=ProviderKeyCheck)
async def check_key(
    session: SessionDep,
    current_user: CurrentUser,
    runner: AgentRunnerDep,
    provider: Provider,
    body: ProviderKeyTry | None = None,
) -> Any:
    """The key being typed, the account chosen, or the stored way. A check
    stores nothing (D140, D502)."""
    candidate = body.key.get_secret_value() if body is not None and body.key else None
    return await preferences.check_key(
        session,
        current_user.id,
        provider,
        catalog(),
        runner.chat_models,
        candidate=candidate,
        account=body.account if body is not None else None,
    )


@router.get("/projects", response_model=ChatProjectsPublic)
async def read_projects(session: SessionDep, current_user: CurrentUser) -> Any:
    """The folders a person sorted their conversations into (D141)."""
    return await conversations.projects_for_owner(session, current_user.id)


@router.post(
    "/projects", response_model=ChatProjectPublic, status_code=status.HTTP_201_CREATED
)
async def create_project(
    session: SessionDep, current_user: CurrentUser, body: ChatProjectWrite
) -> Any:
    project = await conversations.create_project(
        session, current_user.id, body.name.strip()
    )
    return ChatProjectPublic(id=project.id, name=body.name.strip())


@router.patch("/projects/{project_id}", response_model=ChatProjectPublic)
async def rename_project(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: uuid.UUID,
    body: ChatProjectWrite,
) -> Any:
    project = await conversations.project_for_owner(session, project_id, current_user.id)
    if project is None:
        raise Problem(404, "ai.project_not_found")
    renamed = await conversations.rename_project(session, project, body.name.strip())
    return ChatProjectPublic(id=renamed.id, name=body.name.strip())


@router.delete("/projects/{project_id}", response_model=Message)
async def delete_project(
    session: SessionDep,
    current_user: CurrentUser,
    project_id: uuid.UUID,
    chats: ProjectChatsFate = "keep",
) -> Any:
    """The folder only. Every conversation in it stays, out of any folder:
    in the history, or in the archive when `chats` says so."""
    project = await conversations.project_for_owner(session, project_id, current_user.id)
    if project is None:
        raise Problem(404, "ai.project_not_found")
    archive = chats == "archive"
    await session.exec(
        update(quick_chat.QuickConversation)
        .where(col(quick_chat.QuickConversation.project_id) == project.id)
        .values(project_id=None, **({"archived": True} if archive else {}))
    )
    await conversations.delete_project(session, project, archive=archive)
    return Message(message=say("Project deleted"))


@router.get("/conversations", response_model=ConversationsPublic)
async def read_conversations(
    session: SessionDep,
    current_user: CurrentUser,
    skip: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=200)] = 100,
    archived: bool = False,
) -> Any:
    """The history, pinned first; or the archive, which the settings show."""
    return await conversations.list_for_owner(
        session, current_user.id, skip=skip, limit=limit, archived=archived
    )


@router.post(
    "/conversations",
    response_model=ConversationSummary,
    status_code=status.HTTP_201_CREATED,
)
async def create_conversation(session: SessionDep, current_user: CurrentUser) -> Any:
    conversation = await conversations.create(session, current_user.id)
    return conversations.summary_of(conversation, None)


# Before the route addressed by id, which would otherwise answer 422 for this
# path rather than letting it through.
@router.delete("/conversations/archived", response_model=Message)
async def delete_archived_conversations(
    session: SessionDep, current_user: CurrentUser, runner: AgentRunnerDep
) -> Any:
    """Empty the archive, permanently. Nothing in the history is touched (D141)."""
    ids = await conversations.archived_ids_for_owner(session, current_user.id)
    await runner.forget(ids)
    await conversations.delete_rows(session, ids)
    return Message(message=say("{count} conversations deleted", count=len(ids)))


@router.get("/conversations/{conversation_id}", response_model=ConversationPublic)
async def read_conversation(
    session: SessionDep,
    current_user: CurrentUser,
    runner: AgentRunnerDep,
    conversation_id: uuid.UUID,
) -> Any:
    conversation = await conversations.get_for_owner(
        session, conversation_id, current_user.id
    )
    if conversation is None:
        raise Problem(404, "ai.conversation_not_found")
    return await conversations.conversation_public(
        session, conversation, runner.partial_answers()
    )


@router.patch("/conversations/{conversation_id}", response_model=ConversationSummary)
async def update_conversation(
    session: SessionDep,
    current_user: CurrentUser,
    conversation_id: uuid.UUID,
    body: ConversationUpdate,
) -> Any:
    """Its name, pin, archive, model, policy or project; a model is also the person's."""
    conversation = await conversations.get_for_owner(
        session, conversation_id, current_user.id
    )
    if conversation is None:
        raise Problem(404, "ai.conversation_not_found")
    if body.model_key is not None and catalog().find(body.model_key) is None:
        raise Problem(422, "ai.unknown_model")
    model_key = body.model_key
    if "auto_provider" in body.model_fields_set:
        # The fallback is what answers when Jev cannot: the model sent with
        # the choice, else the conversation's own, else the person's (D157).
        fallback = (
            catalog().find(body.model_key)
            or catalog().find(conversation.model_key)
            or await preferences.chosen_model(session, current_user.id, catalog())
        )
        if body.auto_provider is not None:
            try:
                await preferences.check_auto_choice(
                    session, current_user.id, body.auto_provider, fallback
                )
            except preferences.SettingsRefused as refused:
                raise HTTPException(
                    status_code=422, detail={"message": refused.message}
                ) from refused
        # A conversation without a model of its own reads the person's Jev
        # choice, not its own, so the choice is pinned with its fallback.
        if fallback is not None:
            model_key = fallback.key
    if body.change_policy == "jev" and await preferences.key_for(
        session, current_user.id, "typesafe"
    ) is None:
        raise Problem(422, "ai.jev_key_required")
    # A folder is named as sent, so that `null` can take a conversation out of
    # one; somebody else's folder is not found, like everything else here.
    move = "project_id" in body.model_fields_set
    if move and body.project_id is not None:
        project = await conversations.project_for_owner(
            session, body.project_id, current_user.id
        )
        if project is None:
            raise Problem(404, "ai.project_not_found")
    try:
        place = conversations.placement(body.pinned, move, body.project_id)
    except ValueError as refused:
        raise HTTPException(status_code=422, detail={"message": str(refused)}) from refused
    title = body.title.strip() if body.title is not None else None
    if model_key is not None:
        await preferences.remember_model(
            session, current_user.id, model_key, body.auto_provider
        )
    if "effort" in body.model_fields_set:
        await preferences.remember_effort(session, current_user.id, body.effort)
    changed = await conversations.change(
        session,
        conversation,
        title=title,
        pinned=place.pinned,
        archived=body.archived,
        model_key=model_key,
        auto_provider=body.auto_provider,
        set_auto_provider=(
            "auto_provider" in body.model_fields_set or model_key is not None
        ),
        effort=body.effort,
        set_effort="effort" in body.model_fields_set,
        change_policy=body.change_policy,
        mcp_servers_off=body.mcp_servers_off,
        project_id=place.project_id,
        move=place.move,
    )
    latest = await conversations.latest_statuses(session, [conversation_id])
    return conversations.summary_of(changed, latest.get(conversation_id))


@router.delete("/conversations/{conversation_id}", response_model=Message)
async def delete_conversation(
    session: SessionDep,
    current_user: CurrentUser,
    runner: AgentRunnerDep,
    conversation_id: uuid.UUID,
) -> Any:
    """Permanently. A running answer is stopped first (D141)."""
    conversation = await conversations.get_for_owner(
        session, conversation_id, current_user.id
    )
    if conversation is None:
        raise Problem(404, "ai.conversation_not_found")
    await runner.forget([conversation_id])
    await conversations.delete_rows(session, [conversation_id])
    return Message(message=say("Conversation deleted"))


@router.post(
    "/conversations/{conversation_id}/messages",
    response_model=AgentRunPublic,
    status_code=status.HTTP_202_ACCEPTED,
)
async def send_message(
    session: SessionDep,
    current_user: CurrentUser,
    runner: AgentRunnerDep,
    conversation_id: uuid.UUID,
    text: Annotated[str, Form()] = "",
    contexts: Annotated[Json[ScreenContexts] | None, Form()] = None,
    files: Annotated[list[UploadFile] | None, File()] = None,
) -> Any:
    """Say something, with files if any; the answer is written by a task and
    heard on the socket (D137, D142).

    A form rather than JSON, for the files. The attached tabs are a field of it
    holding their JSON list, the way an action's parameters travel beside its
    file; typed as JSON of ScreenContext rather than as a bare string, so the
    schema still names the type the client builds them with.
    """
    conversation = await conversations.get_for_owner(
        session, conversation_id, current_user.id
    )
    if conversation is None:
        raise Problem(404, "ai.conversation_not_found")
    try:
        body = ConversationMessageCreate(
            text=text, contexts=contexts.root if contexts is not None else []
        )
    except ValidationError as refused:
        raise Problem(422, "ai.message_unreadable") from refused
    try:
        attached = await attachments.read_uploads(files or [])
    except attachments.AttachmentRefused as refused:
        raise HTTPException(status_code=422, detail={"message": refused.message}) from refused
    if not body.text.strip() and not attached:
        raise Problem(422, "ai.message_empty")
    try:
        run = await runner.start(
            session, owner_id=current_user.id, conversation=conversation,
            text=body.text, contexts=body.contexts, attachments=attached,
        )
    except RunRefused as refused:
        raise HTTPException(
            status_code=refused.status_code, detail={"message": refused.message}
        )
    return await conversations.run_public(session, run, partial_answer="")


@router.get(
    "/conversations/{conversation_id}/attachments/{attachment_id}",
    response_class=Response,
    responses={200: {"content": {"application/octet-stream": {}}}},
)
async def read_attachment(
    session: SessionDep,
    current_user: CurrentUser,
    conversation_id: uuid.UUID,
    attachment_id: uuid.UUID,
) -> Response:
    """A file sent with a message, as it was sent (D142).

    Served as what it was taken for, never as what its name says: an image by
    the type its bytes showed, anything else as plain text.
    """
    found = await conversations.attachment_for_owner(
        session, conversation_id, attachment_id, current_user.id
    )
    if found is None:
        raise Problem(404, "ai.file_not_found")
    return Response(
        content=opened_bytes(found.content),
        media_type=found.media_type if found.kind == "image" else "text/plain; charset=utf-8",
        headers={
            "Content-Disposition": content_disposition(opened(found.name), inline=True),
            "X-Content-Type-Options": "nosniff",
            "Cache-Control": "private, no-store",
        },
    )


async def _owned_run(
    session: SessionDep, run_id: uuid.UUID, owner_id: uuid.UUID
) -> AgentRun:
    run = await session.get(AgentRun, run_id)
    if run is None or run.owner_id != owner_id:
        raise Problem(404, "ai.answer_not_found")
    return run


@router.get("/runs/{run_id}", response_model=AgentRunPublic)
async def read_run(
    session: SessionDep,
    current_user: CurrentUser,
    runner: AgentRunnerDep,
    run_id: uuid.UUID,
) -> Any:
    """The authority on an answer, with its text so far while it is written."""
    run = await _owned_run(session, run_id, current_user.id)
    return await conversations.run_public(
        session, run, partial_answer=runner.partial_answers().get(run_id)
    )


@router.post("/runs/{run_id}/answer", response_model=AgentRunPublic)
async def answer_run(
    session: SessionDep,
    current_user: CurrentUser,
    runner: AgentRunnerDep,
    run_id: uuid.UUID,
    body: AgentAnswer,
) -> Any:
    """Continue the exact tool call held in LangGraph's persisted pause."""
    run = await _owned_run(session, run_id, current_user.id)
    try:
        await runner.resume(session, run=run, answer=body.answer)
    except RunRefused as refused:
        raise HTTPException(
            status_code=refused.status_code, detail={"message": refused.message}
        )
    await session.refresh(run)
    return await conversations.run_public(session, run, partial_answer="")


@router.post("/runs/{run_id}/cancel", response_model=AgentRunPublic)
async def cancel_run(
    session: SessionDep,
    current_user: CurrentUser,
    runner: AgentRunnerDep,
    run_id: uuid.UUID,
) -> Any:
    """Stop. What was already written stays in the conversation (D137)."""
    run = await _owned_run(session, run_id, current_user.id)
    if run.status in TERMINAL:
        return await conversations.run_public(session, run)
    if await runner.cancel_pause(session, run):
        await session.refresh(run)
        return await conversations.run_public(session, run)
    if not await runner.cancel(run_id):
        raise Problem(409, "ai.answer_elsewhere")
    await session.refresh(run)
    return await conversations.run_public(session, run)
