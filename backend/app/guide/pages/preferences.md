# Preferences and your account

**Preferences**, in the user menu at the top right, holds what belongs to you
rather than to one connection. **Sign out** is in the same menu.

## General

- **Language**: the language of the whole interface. It is kept with your
  account, so it follows you to any browser. Until one is chosen, the browser's
  own is used.
- **Appearance**: a light or dark theme, or **System**, which follows the
  operating system. Kept with your account.
- **Reading voice**: the voice that reads messages aloud. Voices are the
  browser's own, so this is kept in this browser.
- **Personal storage**: how much of your own files on this server you use,
  against the limit an administrator set.

## Connections

**How often connections are checked**: every connection is probed on this
schedule while a workspace is open, and the dot beside it in the list says what
the last answer was. **Never** checks only when you ask. A slow or distant
server is worth asking less often.

## SSH keys

The keys your SSH connections sign in with. More about them is on the
[SSH](source-ssh.md) page.

- **New key** makes one on this server, where it stays. **Copy the public key**
  and add it to `authorized_keys` on the servers it should open.
- **Import** brings in a key you already have.
- A key can keep its passphrase, have none, or ask for it. One that asks is
  **Locked** until you **Unlock** it for 15 minutes, 1 hour or 8 hours; **Lock it
  now** locks it again.
- A key used by a connection cannot be deleted until its connections use
  another.

## Cloud accounts

Accounts of Amazon Web Services, Google Cloud, Microsoft Azure and HashiCorp
Vault that connections sign in with. More about them is on the
[Cloud accounts](cloud-accounts.md) page.

- **New account** asks for the cloud and how the account signs in. Its secrets
  are kept encrypted and never shown again.
- **Test** makes the cheapest harmless call and says who signed in.
- An account used by a connection cannot be deleted until its connections use
  another.

## Tours

The welcome tour and short tours of each part of DataPlayer — a table read
other ways, a pipeline, dashboards, the agent. **Take** starts one, **Again**
repeats one already taken. A tour makes a practice database for itself and
takes it away at the end.

## AI agent

The agent's own settings, also reached by the **Settings** gear in the AI
space: **Models** — the model every new chat starts with, its effort and the
provider keys — **Confirmations**, **MCP access** — tokens with which an AI
agent outside DataPlayer, such as Claude Code, Cursor or Codex, works with
your connections; how to make one is on [The AI agent](assistant.md) page —
**MCP servers**, the outside servers the agent may call, and the **Archive**
of archived chats.

## Administration

A superuser also has **Admin** in the user menu. Accounts, roles and the
server's settings are described on the [Users and access](users.md) page.
