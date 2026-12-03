# Chat bridges

A bridge connects soma to a chat app, so you can send it a task from your phone and get the answer in the same chat. soma also uses bridges to send you inbox alerts, such as an action waiting for your approval.

## What each bridge can do

| Bridge | Direction | How it connects |
|---|---|---|
| Telegram | Two-way | soma polls the Bot API. Free-form messages work in a private chat with the bot. Slash commands also work in groups. |
| Slack | Two-way | Slack Events API webhook; replies through a bot token. |
| Matrix | Two-way | soma polls the homeserver (`/sync`). |
| Mattermost | Two-way | Bot API for replies; an outgoing webhook for incoming messages. |
| Google Chat | Two-way | Event webhook with synchronous replies. |
| Discord | Slash commands only | Interactions webhook. Plain messages are not turned into tasks. |
| Microsoft Teams | Send-only | Incoming webhook. soma can post to Teams but cannot receive from it. |
| Email | Send-only | SMTP. soma can send notifications but cannot receive mail. |
| WhatsApp, Signal, SMS | Two-way, through a sidecar | You run a separate program that speaks soma's signed JSON webhook protocol; soma does not talk to these networks itself. |

`soma bridge list` prints the adapters your binary supports.

## Set one up

The usual way is the dashboard: start `soma web`, open Connectors, then Channel Bridges, and fill in the tokens and allowlists for the bridge. The dashboard runs the enabled bridges itself and reloads them when you save. Its settings are stored in `.soma/harness.json`, in plain text with mode 0600.

Slack, Mattermost, Google Chat, Discord and the sidecar bridges receive messages as webhooks, at `/webhooks/bridges/<channel>` on the dashboard's address (`http://127.0.0.1:7420` by default). The chat service must be able to reach that address, which means a public URL or a tunnel in front of it. The dashboard does not listen publicly unless you start it with `--allow-remote` and `SOMA_WEB_TOKEN`.

### Without the dashboard

Start the local bridge server in one terminal, then a bridge in another:

```bash
soma bridge serve
```

```bash
soma bridge start telegram
```

`soma bridge start` takes one of `discord`, `telegram`, `slack`, `matrix`, `mattermost`, `google-chat`, `whatsapp`, `signal`, `sms`. It reads the settings in `.soma/harness.json`, and an environment variable overrides the matching setting:

| Bridge | Variables |
|---|---|
| Telegram | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_ALLOWED_USERS`, `TELEGRAM_ALLOWED_CHATS`, `TELEGRAM_ALERT_CHAT_ID` |
| Slack | `SLACK_BOT_TOKEN`, `SLACK_SIGNING_SECRET`, `SLACK_ALLOWED_USERS`, `SLACK_ALLOWED_CHANNELS` |
| Matrix | `MATRIX_HOMESERVER_URL`, `MATRIX_ACCESS_TOKEN`, `MATRIX_USER_ID`, `MATRIX_ALLOWED_SENDERS`, `MATRIX_ALLOWED_ROOMS` |
| Mattermost | `MATTERMOST_URL`, `MATTERMOST_BOT_TOKEN`, `MATTERMOST_WEBHOOK_URL`, `MATTERMOST_OUTGOING_TOKEN`, `MATTERMOST_ALLOWED_USERS` |
| Google Chat | `GOOGLE_CHAT_WEBHOOK_URL`, `GOOGLE_CHAT_ALLOWED_USERS` |
| Discord | `DISCORD_BOT_TOKEN`, `DISCORD_PUBLIC_KEY`, `DISCORD_CHANNEL_ID`, `DISCORD_ALLOWED_USERS`, `DISCORD_ALLOWED_CHANNELS` |
| WhatsApp, Signal, SMS | `<NAME>_OUTBOUND_URL`, `<NAME>_BEARER_TOKEN`, `<NAME>_HMAC_SECRET`, `<NAME>_ALLOWED_SENDERS`, with `<NAME>` in capitals |

Lists are comma-separated. Webhook-based bridges listen on `--listen` (default `127.0.0.1:8790`). Teams and Email are configured only in the dashboard.

The release also ships a standalone `soma-bridge-discord` program that does the Discord part on its own; it reads `SOMA_DIR` (default `.soma`) and the same `DISCORD_*` variables.

## Who may talk to soma

A chat message can start work on your machine, so every bridge checks the sender. A sender must be on the bridge's allowlist or be paired. Messages from anyone else are ignored, with one exception: on the other bridges that can receive, a direct message from an unknown sender gets a pairing code in reply. Discord never issues codes; it accepts only senders on its allowlist (or already paired), and answers anyone else with "unauthorized".

1. The person sends the bot a direct message. The bot replies with a code and the command to approve it.
2. On the machine running soma, approve the code:

```bash
soma bridge pair <code>
```

Codes expire after 15 minutes. To see approved senders and pending codes, or to revoke someone:

```bash
soma bridge paired
```

```bash
soma bridge unpair <channel> <sender_id>
```

Approved senders are stored in `.soma/bridge_pairing.json`. Use the allowlists in the bridge settings for people you want to admit without a pairing step.

## One conversation per chat

On Telegram and on the bridges that go through soma's gateway (Slack, Matrix, Mattermost, Google Chat and the signed-webhook sidecars), each chat keeps one conversation. A message continues the chat's last conversation if the chat was used within the idle window. After that, the next message starts a new run.

- The window is 12 hours by default. Change it with `SOMA_BRIDGE_CONVERSATION_IDLE`, a Go duration such as `2h`. `0` or `off` makes every message a new run.
- `/new` (or `/reset`, or `!soma new`) starts a fresh conversation now. The earlier run is kept.
- A conversation that is still working, or waiting for your approval or for a crash to be reconciled, is not continued; the message starts a new run instead. A conversation that finished, ran out of budget, failed or stopped can be continued.

Discord keeps no conversations: each command starts its own run. Conversation state is kept in `.soma/bridge_sessions.json`.

## Commands in chat

Commands start with `/`, or with `!soma ` where a slash is awkward:

| Command | Effect |
|---|---|
| `status` | Counts of runs, branches, accounts and pending inbox items. |
| `inbox` | Lists pending inbox items. |
| `approve <id>`, `dismiss <id>` | Resolve an inbox item, for example an action waiting for approval. |
| `run <goal>` | Start a run. |
| `new` | Start a fresh conversation (not on Discord). |

Anything else you type in a chat that supports conversations is sent to the agent as your next message.

## Limits to know

- A bridge run works in the same isolated workspace as any other run, with its shell commands in the sandbox. The bridge does not apply the changes to your project; they stay in the run's workspace until you review and apply them.
- Bridge runs have no network access for shell commands, and are capped at 12 steps unless a request asks for more.
- Replies are split into several messages when they exceed the chat's length limit.
