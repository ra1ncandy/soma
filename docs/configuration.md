# Configuration reference

soma keeps per-project state in a `.soma/` directory at the project root, and a few per-user files in `~/.soma/`. Most settings can be given three ways: an environment variable, a file, or the dashboard.

## How soma picks a model provider

Commands that run a model (`soma ask`, `soma chat`, `soma run`, `soma resume`, `soma search`, `soma swarm`) pick a provider in this order. The first match wins.

1. `SOMA_API_BASE` in the environment. The model comes from `SOMA_MODEL` and the key from `SOMA_API_KEY`.
2. `api_base_url` in `.soma/config.yaml`, then in `~/.soma/config.yaml`. The model comes from `SOMA_MODEL`, or else `default_model` in the same files. A `default_model` that starts with `mock-` is ignored.
3. The default account in the project's `.soma/harness.json`, which `soma login` and the dashboard write.
4. The default account in `~/.soma/harness.json`, which `soma login --global` writes. This is skipped when the project directory is your home directory.

If nothing matches, the command stops with `no provider configured` and the ways to fix it. When step 1 or 2 supplies a base URL but no model, the error is `no model configured`. When a base URL comes from step 1 or 2, steps 3 and 4 are not consulted at all. With `SOMA_MODEL` set and a login in place, the environment variable overrides the model of the saved account.

## Files in `.soma/`

| Path | What it is |
|---|---|
| `project.db` | SQLite database with every run, step, memory and account. Open in WAL mode; `-wal` and `-shm` files sit next to it. |
| `blobs/` | Content-addressed store for large tool outputs and workspace checkpoints. |
| `workspaces/` | One folder per task branch: the isolated copy or git worktree the agent works in. |
| `config.yaml` | Small YAML file written by `soma init` (see below). |
| `harness.json` | Model accounts and keys, MCP servers, chat-bridge settings, and sandbox, autonomy and embedding defaults. Written by `soma login` and the dashboard. Secrets are stored in plain text, mode 0600. |
| `mcp.yaml` | MCP server definitions for this project. |
| `triggers.yaml` | Schedules, file watchers and webhooks for `soma daemon` (and the dashboard, which runs the daemon). |
| `skills/` | Project skills (SKILL.md packages). |
| `backups/` | Backups made by `soma backup`. |
| `bridge.token`, `kernel.sock` | Local socket and token the chat bridges use to reach soma. |
| `bridge_pairing.json`, `bridge_sessions.json` | Approved chat senders, and each chat's current conversation. |

You rarely edit these by hand. Add `.soma/` to your `.gitignore`: it contains keys and large binary state.

### `config.yaml`

`soma init` creates this file if it does not exist. `soma ask` and `soma chat` create `.soma/` without it.

| Field | Meaning |
|---|---|
| `default_model` | Model id used when `SOMA_MODEL` is not set. `soma init` fills it from `SOMA_MODEL`, which is empty if unset. |
| `api_base_url` | Provider base URL used when `SOMA_API_BASE` is not set. `soma init` fills it from `SOMA_API_BASE`. |
| `version`, `default_tier`, `workspace_kind` | Written by `soma init` (`2`, `worker`, and `git` or `generic`). soma does not read them back today. |

### `harness.json`

The dashboard's Settings page is the supported way to edit this file. The parts you will meet:

- Model accounts and their keys, and which one is the default.
- Sandbox and run defaults: workspace file mode (isolated git worktree, isolated copy, or direct in-place editing), sandbox backend (auto, bubblewrap, Seatbelt), whether sandboxed commands may use the internet, the autonomy level, and the default maximum steps per task.
- An optional embedding endpoint for memory search (see [memory.md](memory.md)).
- Chat-bridge tokens and allowlists (see [bridges.md](bridges.md)).

These defaults apply to tasks started from the dashboard. `soma ask` and `soma chat` do not read the network and workspace settings: their shell commands never have network access, and they use an isolated workspace.

## Files in `~/.soma/`

| Path | What it is |
|---|---|
| `harness.json` | Written by `soma login --global`. Only its default provider account is used, and only when a project has none of its own. (`soma login --global` also creates a `project.db` in `~/.soma`.) |
| `config.yaml` | Read after the project's own `config.yaml` (see the provider order above). |
| `mcp.yaml` | MCP servers available in every project. |
| `mcp_trust.json` | Which stdio MCP servers from a project's `.soma/mcp.yaml` you have trusted. A stdio server defined in a repository does not start until you trust that exact entry. |
| `mcp_tokens/` | OAuth tokens for MCP servers. |
| `skills/` | Skills available in every project. |
| `pricing.yaml` | Optional model price list, read together with `.soma/pricing.yaml`. |
| `crashes/` | Crash reports (see [troubleshooting.md](troubleshooting.md)). |

## Environment variables

Only variables meant for users are listed. Boolean-like values are matched case-insensitively.

### Model and provider

| Variable | Meaning | Default |
|---|---|---|
| `SOMA_API_BASE` | Base URL of the model API. | unset |
| `SOMA_MODEL` | Model id. | unset |
| `SOMA_API_KEY` | API key sent to `SOMA_API_BASE`. Also the fallback key for `SOMA_VISION_*` and `SOMA_EMBED_*`. | unset |
| `SOMA_MAX_TOKENS` | Output token limit per model call. Applied only when the provider comes from `SOMA_API_BASE`. | provider default |
| `SOMA_REASONING_EFFORT` | Reasoning effort to request. `provider` or `default` sends nothing and lets the provider decide. | `minimal` |
| `SOMA_PASS_REASONING` | `1` or `true`: send earlier reasoning text back to OpenAI-compatible endpoints. Costs more input tokens. Applied only with `SOMA_API_BASE`. | off |
| `SOMA_THINKING_REPLAY` | `0`, `false`, `off` or `no` stops sending earlier thinking blocks back to Anthropic. | on |
| `SOMA_TEMPERATURE` | Sampling temperature, 0 to 2. Out-of-range values are ignored. | provider default |
| `SOMA_SERVICE_TIER` | Adds a `service_tier` field to requests on OpenAI-compatible chat endpoints (for example `flex`, where the provider offers it). | unset |
| `SOMA_GUI_MODEL` | Model for the browser and desktop sub-agent (same as `--gui-model`). | unset |

### Behaviour of runs

| Variable | Meaning | Default |
|---|---|---|
| `SOMA_COMPLETION_GUARD` | `soma ask` sends a reply that leaves work open back to the model once. `0`, `false`, `off` or `no` turns this off. | on |
| `SOMA_TOOLS` | `all` offers `soma ask` the full tool list instead of the smaller one-shot set. | one-shot set |
| `SOMA_COMPACT_HISTORY` | `1`, `true`, `on` or `yes` replaces old large tool-call arguments in the history with short stubs. | off |
| `SOMA_RUN_TIMEOUT` | Go duration (for example `2h`). Wall-clock limit for a task started from the dashboard. | 6 minutes per allowed step, at least 30 minutes, at most 12 hours |
| `SOMA_SEARCH_URL` | Endpoint for the agent's web search. | DuckDuckGo's HTML endpoint |
| `SOMA_VISION_URL`, `SOMA_VISION_KEY`, `SOMA_VISION_MODEL` | Endpoint, key and model for image analysis. Without a URL soma inspects images locally. | key: `SOMA_API_KEY`; model: `gpt-4o-mini` |

### Memory

| Variable | Meaning | Default |
|---|---|---|
| `SOMA_MEMORY_GATE` | `off` puts every active memory in the prompt (up to the prompt's memory cap) instead of filtering facts by relevance. | on |
| `SOMA_MEMORY_MIN_COSINE` | Least similarity to the task a fact needs. `0` or less removes the threshold. | `0.25` with the built-in lexical embedder; none with an external embedder |
| `SOMA_MEMORY_MAX_FACTS` | Most facts in one prompt. `0` or less removes the cap. | `8` |
| `SOMA_EMBED_URL`, `SOMA_EMBED_MODEL`, `SOMA_EMBED_KEY` | OpenAI-compatible embedding endpoint for memory retrieval in the terminal commands (`soma ask`, `soma chat`, `soma run`, `soma resume`, `soma search`, `soma swarm`). The dashboard uses its own Settings field instead (key from `SOMA_EMBED_KEY` or the account key). | URL: `SOMA_API_BASE`, else `http://127.0.0.1:11434/v1`; model: `qwen3-embedding:0.6b`; key: `SOMA_API_KEY` |

### Sandbox

| Variable | Meaning | Default |
|---|---|---|
| `SOMA_SANDBOX_RO_BINDS` | Extra host paths to show read-only inside the sandbox, as `host[:dest],host[:dest]`. Paths must be absolute. soma refuses `/`, your home directory, credential folders (`~/.ssh`, `~/.aws`, `~/.gnupg` and similar) and anything under `.soma`. One bad entry rejects the whole list. | none (only `/usr` and its aliases) |
| `SOMA_SANDBOX_ENV` | Extra environment for sandboxed commands, as `NAME=value;NAME=value`. Names that look like credentials are rejected. | none |

Use these for toolchains installed outside `/usr`, such as a virtualenv or `~/.cargo`.

### Dashboard and API

| Variable | Meaning | Default |
|---|---|---|
| `SOMA_WEB_TOKEN` | Access token for the dashboard. Required to bind a non-loopback address with `--allow-remote`. | unset |
| `SOMA_ALLOWED_HOSTS` | Comma-separated extra host names the dashboard accepts when no token is set. | none |
| `SOMA_API_KEY_SERVER` | Bearer key for the dashboard's OpenAI-compatible API. With neither this nor a dashboard token set, that API is disabled. | unset |

### Backups, bridges and updates

| Variable | Meaning | Default |
|---|---|---|
| `SOMA_AUTO_BACKUP` | `off`, `0`, `false`, `no` or `disabled` stops `soma web` and `soma daemon start` from taking a daily backup. | on |
| `SOMA_BRIDGE_CONVERSATION_IDLE` | Go duration. How long a chat keeps its conversation. `0` or `off` makes every message a new run. | `12h` |
| `SOMA_DIR` | Path to `.soma` for the standalone `soma-bridge-discord` program. | `.soma` |
| `SOMA_RELEASE_API_URL` | Release API URL used by `soma version --check`. For mirrors. | GitHub's latest-release API for this repository |
| `SOMA_MCP_TRUST_FILE` | Where soma stores MCP trust decisions. | `~/.soma/mcp_trust.json` |

Variables used by the chat bridges (`TELEGRAM_BOT_TOKEN` and so on) are listed in [bridges.md](bridges.md).
