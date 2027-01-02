# Quick chat

The chat that answers without agent tools, opened from the global rail,
with a history of its own in its window, and answered by the model Chrome
runs where there is one. The agent with tools is [ai.md](ai.md); models and
keys are [ai-models.md](ai-models.md).

Decisions here: D158, D159, D223, D557.

## D158. A separate quick chat answers without agent tools

Quick conversations and messages are separate tables, encrypted under
`ai_content`, owned by one person. The request calls the chosen
chat model directly, with a maximum 16,000-character request and at most 20
recent messages within an 80,000-character context budget, and no LangGraph agent,
workspace context or application tools. It uses the same provider keys and
catalog as the agent. The model cannot read application data through this path.

Selecting text in an agent message offers Add to chat and More details. Add to
chat quotes the selection in that agent conversation's unsent draft. More
details creates a quick conversation and immediately sends an explanation
request: the ask, then the selection quoted once. The conversation is named by
the selection, set by the window, rather than by the first line of the
question, which would otherwise have to repeat it. The window opener accepts an intent,
independently of the AI space, so a later Data surface can call it with its
own selection. Selection is capped at 8,000 characters.
An empty quick chat is a local draft. Its first send creates the stored chat;
the question is committed before the model call, so a model error leaves the
question in history for a follow-up. What the model had already written is kept
as its answer when the provider fails on the way — Gemini answers "high demand"
with a 503 in the middle of a stream — and the error says so. A model that sends
nothing for 60 seconds is given up on; one that keeps writing is let go on for up
to 5 minutes. Stop cancels the writing, which this process tracks per chat
(D124), and the send keeps what was written as the answer, with no error. The answer streams on the `ai.quick`
topic as it is written, beside the agent's `ai.runs` rather than on it, whose
listener re-reads the list of conversations on every event; the send still
returns the saved chat, which is the authority, so a missed delta costs a
moment of text and nothing else.

Spec: [Quick chat and selected text](../decisions/2026-09-24-quick-chat.md)

## D159. Quick chat opens from a global rail and shares the AI history list

The Quick chat button is a movable block on the workspace tool rails, available
from every space. It opens a new plain conversation in a floating window. The
window remains a local draft until its first message is sent. It uses the agent
conversation's transcript and composer layout, with a
model selector but without a history selector or New/Delete controls. Plain
conversations appear in the main AI chat history alongside agent conversations,
with the same row appearance and actions: pin, project and archive. The archive
in AI settings restores or permanently deletes either kind of chat; the history
does not delete chats directly. Selecting a plain conversation opens it in the
quick-chat window, while selecting an agent conversation opens it in the AI
space. Storage and execution remain separate from agent conversations and runs. The shared window
opener accepts a saved conversation ID as well as new and explain intents, so
future screens can launch the same window without owning it.

The window starts at 540 × 650 pixels, can be resized, and uses the same browser
speech recognition control as the agent composer. Dictation appends to the
current draft and stops when the window closes or a message is sent.

Superseded in part by D557: the shared history above moved into the quick
window itself, and the agent's history lists agent chats only.

Spec: [Quick chat navigation](../decisions/2026-09-24-quick-chat-navigation.md)

## D223. The quick chat may be answered by the model Chrome runs here

The quick chat's model list ends with a "This browser" group holding Gemini
Nano, reached through Chrome's Prompt API; the agent does not offer it. The row
says what Chrome reports and cannot be chosen where Chrome has no API or the
computer is below its requirements. While the model is still to be downloaded,
a line above the composer offers Download — Chrome starts it only from a press
— and then shows its progress; sending waits for `available`.

The server never calls it. `browser-turns` keeps the question as a provider send
does and returns the prompt and the trimmed history it would give a provider;
`browser-answers` keeps what the browser wrote, and only while a question waits.
The chat's model is `browser:gemini-nano`, the history is the one every quick
chat shares, and what was written before a failure is kept (D158). While it
writes, Send becomes Stop; what was written by then is kept as the answer. A history
too long for Nano's window loses its older half until it fits, the instructions
kept. The settings name only models the server can call, so the choice is not
remembered there (D140); the browser remembers that the quick chat was last on
it.

Spec: [Quick chat with the browser's model](../decisions/2026-10-11-quick-chat-browser-model.md)

## D557. The quick chat's history lives in its window, and may continue with the agent

The shared history of D159 is split by surface. The AI space's history lists
agent conversations only — its pinned folder and projects are the agent's
(D141) — and a quick conversation is found in the quick window itself: a
History button beside the composer opens a panel holding a title filter and
every unarchived quick chat, pinned first as the list is already ordered, each
opening in the window with an archive button of its own, standing in the
transcript's place while it is open — the chat is not shown behind it, and the
composer stays below it. The panel draws no pin
button: a quick chat is a short question rarely returned to, so there is nothing
to pin there — the pin stays on the server, where the list is ordered by it, for
a surface that may draw it again. A quick chat that stood
in a project keeps its project on the server, but no surface draws it there
now. The settings archive is unchanged and still the only place either kind
is permanently deleted; global search still finds quick chats by title
(D204), which is the way back when a title is forgotten but a word is
remembered.

From a saved quick conversation, Continue with the agent hands it over: the
newest twenty turns, bounded to 16,000 characters by dropping the oldest
first, arrive as the unsent first message of a new agent chat — the person's
to edit or send, never sent from the quick window — as the words handed over
from search arrive. It is refused while the browser model is the chosen one
(D223): Gemini Nano runs in this browser and has no agent to hand to, and the
button says so instead of going quiet. Choosing a server model in the window
lifts the refusal; the agent chat itself starts on the settings' model either
way, as every new agent chat does (D140).

Rejected: the settings archive as the quick chats' home — a place for
restoring and deleting is not a place for resuming a conversation; tabs or a
filter in the shared history — the quick chat is opened from every space, and
its way back should be where it is opened; converting a quick conversation
into an agent one in place — the stores and the execution are separate
(D158), and the handed-over text is the person's to trim.

Spec: [Quick chat history and the hand-off to the agent](../decisions/2027-01-01-quick-chat-history.md)
