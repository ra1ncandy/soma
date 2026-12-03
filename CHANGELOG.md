# Changelog

All notable changes to soma are recorded here. The format follows [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [Unreleased]

No release has been tagged yet. Everything below is in the repository but not in a published version.

### Added

- User documentation in `docs/`: getting started, configuration, memory, chat bridges and troubleshooting.
- `scripts/install.sh`, a one-line installer. It reads `SOMA_VERSION` and `SOMA_INSTALL_DIR`, checks the download against `SHA256SUMS`, installs `soma` and `soma-bridge-discord` to `~/.local/bin`, and warns when `bwrap` is missing. It has nothing to download until the first release is published; build with `make build` until then.
- `soma version`, `soma version --json` and `soma version --check`. The update check runs only when you pass `--check`; soma never checks for updates by itself.
- `soma login`: set up a model provider interactively or with `--provider`, `--api-key-env`, `--api-key-stdin`, `--model`, `--base-url` and `--no-verify`. Keys are checked with a free models-list request and stored in plain text in `.soma/harness.json` (mode 0600). `--global` saves under `~/.soma` for every project that has no provider of its own.
- Conversations that survive: `soma chat --continue` (`-c`) and `soma chat --resume <branch_id>`.
- Chat bridges keep one conversation per chat. A message continues the chat's last conversation if the chat was used within 12 hours (`SOMA_BRIDGE_CONVERSATION_IDLE`; `0` or `off` makes every message a new run), and `/new` starts a fresh one. A conversation waiting on an approval is not continued. This covers Telegram and the bridges that go through the gateway (Slack, Matrix, Mattermost, Google Chat, signed webhooks).
- `soma memory report` and `soma memory why <id>`: what is remembered, which runs had each memory in their prompt, and how those runs ended. The with/without table is not a controlled comparison and the report says so.
- A relevance gate for memory facts. Rules and preferences are always in the prompt; facts are included only when they are about the task, at most 8 by default. Tunable with `SOMA_MEMORY_GATE`, `SOMA_MEMORY_MIN_COSINE` and `SOMA_MEMORY_MAX_FACTS`. Runs record which memories were in their prompt and how they ended.
- Notes written during a run that read untrusted web or MCP content are quarantined for review in `soma inbox`.
- `soma replay-task build|list|verify`: freeze accepted runs into replay tasks and check them in the sandbox, with no model calls. Admission trials and automatic retirement of memories are not built.
- A verification line after each run that changed files: `verified`, `checked`, `ran`, `unchecked` or `failing`, computed from soma's own record of what ran.
- `soma doctor`: read-only checks of the database, schema, blobs, sandbox, accounts, stuck branches, orphaned workspaces, backups and crash reports. `--deep` and `--json` are available.
- `soma backup create|list|verify|restore`. `soma web` and `soma daemon start` take a daily backup unless `SOMA_AUTO_BACKUP=off`.
- Crash reports in `~/.soma/crashes/`: soma version, Go version, OS and architecture, the subcommand name (never its arguments) and the Go runtime's crash output. The newest 20 are kept and nothing is uploaded.
- Named model-provider errors: a rejected key, an empty credit balance, a refused or missing model, a rate limit, an exhausted usage window, a request that is too large, and an overloaded or failing provider each say what happened and what to do.
- `soma arena longitudinal`: measures later tasks in a repository with soma's store empty, kept, or holding operator notes. `--preview` makes no model call.
- A headless-browser test of the dashboard, run in CI.
- A macOS CI job. It is advisory and does not block merges.

### Changed

- `broker_call` is no longer offered to the model unless a broker is configured.
- `soma init` reports the sandbox as ready only when bubblewrap (Linux) or Seatbelt (macOS) is usable. It used to report ready from a Landlock probe alone.
- `soma version` now prints the version, commit, build date and platform. It used to print a fixed kernel version string.
- `soma ask` offers the model a smaller set of tools than `soma chat`, and sends a reply that leaves work open back once (`SOMA_COMPLETION_GUARD=0` turns that off).

### Removed

- The Docker and SSH sandbox backends and the Landlock stub. They existed in the code but were never reachable from a run (`internal/sandbox/remote_backends.go`, `landlock_linux.go` and `landlock_other.go` were deleted). Docker is still used for the virtual desktop.

## Earlier history

No release was tagged before this. The history of the project is in `git log`.
