# Quick chat history and the hand-off to the agent

Date: 2027-01-01. Decision: D557.

D159 put quick conversations in the main AI history, with the same rows and
actions as agent conversations and no mark of their kind. In practice the two
kinds were browsed as one list inside the agent's own space, although a quick
chat is opened from every space and is meant for short questions that are
rarely returned to; selecting one from the agent's history opened the quick
window over the agent's shoulder. The quick window itself had no history
selector, so the shared list was also the only way back to a quick chat.

The history is now split by surface, each kind where its conversation
continues. The AI space lists agent conversations only, with its pinned
folder and projects unchanged. The quick window carries its own history: a
button beside the composer opens a panel with a title filter, a new chat, and
every unarchived quick chat — pinned first, as the server already orders
them — each opening in the window, archivable there. While the panel is open it takes the
transcript's place — the chat is not shown behind it — and the composer stays
below it. No pin button is drawn in
the panel: a quick chat is a short question rarely returned to, so there is
nothing to pin there. The pin itself stays on the server, where the list is
ordered by it, for a surface that may draw it again.
Archiving
stays not-deleting, with its undo, and the settings archive remains the only
place either kind is restored or permanently deleted (D141). Global search
still finds quick chats by title (D204); browsing is separate, finding is
still one search.

A saved quick conversation may also continue with the agent. Continue with
the agent puts its newest twenty turns, bounded to 16,000 characters by
dropping the oldest first, into a new agent chat's composer as the unsent
first message — the same hand-over the search already uses for its words —
for the person to trim, edit and send; nothing is sent from the quick window,
and no quick conversation is converted in place, because the stores and the
execution are separate (D158). The hand-off is refused while the browser
model is the chosen one (D223): Gemini Nano runs in this browser and cannot
work as an agent, so the button is disabled with that reason as its tooltip,
and the hand-off itself refuses under it as well. Choosing a server model in
the window lifts the refusal; the agent chat then starts on the settings'
model, as every new agent chat does (D140).

Rejected: keeping the list in the settings archive — restoring and deleting
is administration, not resuming a conversation, and the archive's path is
long for a chat opened in one press; tabs or a kind filter in the shared
history — the clutter stays in the agent's space either way, and the way
back to a quick chat belongs where the quick chat is opened.
