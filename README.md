# soma

[![CI](https://github.com/ra1ncandy/soma/actions/workflows/ci.yml/badge.svg)](https://github.com/ra1ncandy/soma/actions/workflows/ci.yml)
[![Go Report Card](https://goreportcard.com/badge/github.com/ra1ncandy/soma)](https://goreportcard.com/report/github.com/ra1ncandy/soma)
[![License: MIT](https://img.shields.io/badge/License-MIT-blue.svg)](LICENSE)

**soma is a self-hosted agent that works in your repository, tells you what it checked, and keeps what it learns about the project between sessions.**

It is for a developer who wants an agent on their own machine or server, with their own model keys, that can be left to work and whose results can still be trusted. It is one static Go binary; its state lives in a `.soma/` folder next to your code.

## What you get

- **Work happens in a copy.** A task runs in an isolated copy of the project (a git worktree or a snapshot). In `soma chat` and the dashboard nothing reaches your files until you review the diff and apply it; `soma ask` applies it when the run ends unless you pass `--apply never`.
- **A plain statement of what was checked.** A run that changed files ends with a verification line computed from soma's own record of the run, not written by the model: `verified`, `checked`, `ran`, `unchecked` or `failing`.
- **Memory you can inspect.** soma keeps notes about the project across sessions and puts only the relevant ones in a prompt. `soma memory report` lists every note, the runs it was used in and how those runs ended. Notes that came from untrusted web or tool content wait for your approval.
- **Conversations that continue.** `soma chat --continue` picks up the last conversation, and a chat on Telegram, Slack or Matrix keeps its thread from one message to the next.
- **A sandboxed shell that fails closed.** Commands run under bubblewrap (Linux) or Seatbelt (macOS), without network unless you allow it. With no sandbox available they are refused, never run on the host.
- **Several ways in.** The terminal (`soma ask`, `soma chat`, a TUI), a local web dashboard, chat bridges, and schedules and webhooks (`soma daemon`).
- **A lower bill.** On the one suite published so far, soma cost 43–47% of what Hermes Agent cost on the same tasks and models ([details](#measured-comparison-soma-arena)).

## What it does not do yet

- **It does not beat Hermes on pass rate.** On that suite soma passed 90.4% against 95.0% on Haiku 5.5 and 96.7% against 98.9% on Sonnet 5.5.
- **Whether memory makes later tasks go better is not measured.** The benchmark for it exists (`soma arena longitudinal`) and has not been run against a model yet.
- **No release has been published.** Build from source for now; the installer below works from the first tagged release.
- **Linux is the tested platform.** macOS builds and has a weaker sandbox (see [SECURITY.md](SECURITY.md)); its CI job is new and advisory. On Windows, use WSL2. Native Windows is not supported: soma starts there, and the dashboard, file tools and the Docker agent desktop work, but there is no OS sandbox, so shell commands are refused, and no Windows binary is released.
- **Some bridges are partial.** Discord handles slash commands only; Teams and email can send but not receive.

## Install

Build from source (Go 1.26 or newer):

```bash
git clone https://github.com/ra1ncandy/soma && cd soma && make build
```

That produces `bin/soma`. On Linux, install `bubblewrap` as well: without it soma refuses to run shell commands.

From the first tagged release on, this downloads the binary for your platform, verifies its checksum and installs it to `~/.local/bin` without sudo:

```bash
curl -fsSL https://raw.githubusercontent.com/ra1ncandy/soma/main/scripts/install.sh | sh
```

## First task

Set up a model provider once. `--global` makes it available in every project:

```bash
soma login --global
```

Then, inside a project:

```bash
soma ask "Summarize this repository and run its tests"
```

```bash
soma chat
```

```bash
soma web
```

`soma ask` runs one task and prints the answer. `soma chat` is a conversation in the terminal (`soma chat --continue` resumes the last one). `soma web` opens the dashboard at http://127.0.0.1:7420, where you review diffs, approve actions and configure models. The dashboard uses the project's own accounts, so add a model there (Settings → Models & Providers) or run `soma login` without `--global` in that project. `soma doctor` checks that the installation is healthy, and `--mock` on any of them runs without a model.

## Documentation

- [Getting started](docs/getting-started.md)
- [Configuration](docs/configuration.md): files, providers and environment variables
- [Memory](docs/memory.md): what soma remembers and how to inspect it
- [Chat bridges](docs/bridges.md)
- [Troubleshooting](docs/troubleshooting.md)
- [Security policy and threat model](SECURITY.md)
- [Changelog](CHANGELOG.md)

---

## Features in detail

### Web Dashboard (`soma web`)
- **Chat-First Task Runner**: Live step and tool updates over SSE (model text appears per step, not token by token yet), compact collapsible thinking/tool traces (`Thought for Xs · N steps · M tools`), branch switching, task rename/delete, and `Enter` to send.
- **Safe Workspace Isolation + Diff/Apply**: Runs tasks in isolated `git worktree`s or copy snapshots with an inline **Review Diff & Apply to Project** bar (unified diffs + 3-way merge), or optional `direct` in-place mode.
- **Approvals Inbox**: Rich context (task title, tool name, arguments, proposed memory content) with **Approve & Resume** that automatically unblocks and resumes paused branches.
- **Unified Model Pool & Role Routing**: Configure multiple providers/models in `.soma/harness.json` tagged by role (`default`, `worker`, `frontier`, `gui`, `fallback`) with automatic persistence across restarts and per-message account selection. The CLI (`soma ask/chat/run`) uses the same default account when `SOMA_API_BASE` is not set. Anthropic's API is spoken natively (Messages API with prompt-cache breakpoints and thinking replay), the ChatGPT/Codex backend through the Responses API, and every other provider through the OpenAI-compatible chat-completions API.
- **Remote Access**: Built-in Cloudflare Tunnel integration with token auth, `HttpOnly` session cookies, and `soma web install-service` systemd user service support.

### Isolated Virtual Desktop (`soma desktop`)
- **Auto-Launching GUI Sandbox**: Spins up an isolated Debian XFCE + Chromium + noVNC Docker container (`docker/desktop`) automatically whenever a task calls `desktop_task(goal, start_url?)` (or manually from the **Virtual Desktop** tab).
- **Cursor, Keyboard & Screen Perception**: Powered by `desktop_mcp.py` (`xdotool` mouse/keyboard/scroll, AT-SPI2 `@e1` accessibility refs, Set-of-Mark screenshots, and `desktop_exec`).
- **View-Only / Take Over Protection**: The embedded noVNC viewer defaults to **View-Only (Agent Control)** so accidental clicks don't interrupt the agent, with a **Take Over / Hand Back Control** button when you want to step in.
- **Container-Scoped Package Managers & Lifecycle**: Includes passwordless `sudo`, `apt-get`, `pip`, `npm`, `git`, `wget`, and `unzip` inside the ephemeral `--rm` container (never touching your host OS), plus automatic 5-minute idle stop and clean shutdown on exit.

### Connectors, Channel Bridges & Automations
- **MCP Connectors (`soma mcp`)**: 47 built-in presets (plus 2 Docker desktop presets in the dashboard), Claude Code / Cursor / Codex / Hermes config importers, stdio, SSE & streamable HTTP transports, OAuth 2.1 (PKCE), tool allow/deny filters, and partial env-var merging without wiping saved secrets. Tool `destructiveHint` annotations are honoured: such tools always need approval.
- **Messaging Channel Bridges (`soma bridge`)**: text bridges with DM pairing/allowlists, supervised inside `soma web` or via CLI. Two-way today: Telegram, Slack (Events API), Matrix, Mattermost, Google Chat. Discord handles slash commands only. Teams and Email are send-only. WhatsApp, Signal and SMS need an external sidecar that speaks soma's signed webhook protocol. Each chat keeps one conversation: a message continues it if the chat was used in the last 12 hours (`SOMA_BRIDGE_CONVERSATION_IDLE`), and `/new` starts a fresh one. This covers Telegram and the bridges that go through the gateway (Slack, Matrix, Mattermost, Google Chat, webhook sidecars).
- **Tier-0 Automations (`soma daemon`)**: Embedded zero-token sentinel, `fsnotify`, HMAC-SHA256 webhooks, 5-field cron (`0 9 * * 1-5`) + duration schedules (`15m`, `7d`), optional per-trigger debounce, and safety brakes (quiet hours, max pending approvals, daily budget). The agent can schedule its own cron jobs (`cronjob_manage`); they are notify-only by default, cannot touch operator-defined triggers, and need approval in a tainted run.

### Fail-Closed Security & Autonomy Controls
- **OS Sandboxing (`internal/sandbox`)**: Linux `bubblewrap` (`--unshare-pid/ipc/uts/cgroup`, `--cap-drop ALL`, `--clearenv`, read-only `/usr`; oracle files are mounted read-only while the oracle runs) and macOS Seatbelt. Agent shell tools always fail closed — no backend, no execution. These two are the only backends; Docker is used for the virtual desktop, not for shell commands. Daemon sentinel commands from `triggers.yaml` (written by the operator) run on the host.
- **Granular Access Controls**: Opt-in **"Allow outbound internet access inside sandboxed commands"** (`AllowNetwork`; output of networked commands is then treated as untrusted) and **Standard vs. High Autonomy** modes (auto-approving non-irreversible external/MCP actions while still gating irreversible writes such as MCP tools marked destructive).
- **Provenance Taint (`internal/taint`)**: Zero raw API keys inside sandboxes; *CaMeL*-style run-wide provenance tainting for `untrusted_external` web/MCP reads, egress limits on web fetches and searches once a run is tainted (long or encoded arguments need approval), and *MINJA* anti-poisoning quarantine for learned memories and peer findings. Secretless HTTP/SSH/FS brokers are implemented and exercised by the conformance suites, but no surface configures them yet, so the model is not offered `broker_call`.
- **Skills Under Review**: Agent-proposed `SKILL.md` changes are linted and staged; they take effect only after operator approval, with the previous version kept in `.history/`. Project instructions (`AGENTS.md`, `CLAUDE.md`, `.cursorrules`, `.soma/persona.md`) and the skill index are frozen into the prompt each epoch; files matching injection patterns are blocked.

### Honest Results & Recoverable State
- **Verification line on every result**: when a run that changed files ends, soma states what its own record shows: `verified` (an external oracle passed), `checked` (a recognised test or build exited 0 after the last change), `ran`, `unchecked`, or `failing`. It is computed from the action journal and workspace checkpoints, not written by the model, and it says so when a pipe or a trailing command hid a test's exit status. Shown by `soma ask`, `soma chat`, `soma run` and under the reply in the dashboard.
- **Provider errors that name the cause**: a rejected key, an empty credit balance, a missing model, a rate limit and an exhausted usage window are told apart, each with what to do about it. Only real rate limits and usage windows put an account in cooldown; `soma account status` shows the reason and when it ends.
- **`soma doctor`**: read-only health check of the database, blob store, sandbox, accounts, stuck branches, orphaned workspaces and backup age; every warning names the command that fixes it.
- **Crash reports stay local**: when a command dies from a panic, a report (version, platform and the subcommand name, never arguments) is written to `~/.soma/crashes/` and listed by `soma doctor`. Nothing is uploaded.
- **Backups**: `soma backup create|list|verify|restore` take a consistent copy of `.soma/` state. `soma web` and `soma daemon` take one a day (`SOMA_AUTO_BACKUP=off` to disable), and one is taken before a schema upgrade. Restore moves the current database aside; it never deletes it.
- **Replay tasks** (`soma replay-task`): freeze a run you accepted as a task with its starting tree, goal and a check that fails before the change and passes after it. No model calls. See [RFC-0003](docs/rfcs/0003-proven-memory.md).

### Durable Kernel Core
- **4-Layer Monotonic Prompt Compiler (`L0`–`L3`)**: Keeps prompt prefixes byte-stable within an epoch for provider-side KV-cache reuse.
- **Content-Addressed Virtual Memory (`@page_XXXX`)**: Zstd blob spilling with `page_grep`, `page_slice`, and hybrid Code-BM25 + `int8` vector RRF (`page_search`). Vectors are lexical feature hashes by default; configure an embeddings endpoint (`SOMA_EMBED_URL`) for semantic retrieval with 256-dim Matryoshka truncation.
- **Provenance Memory**: memory nodes with validity intervals, `SUPERSEDES`/`MERGES` edges, and `global` / `workspace` / `repo` scopes. `soma memory report` and `soma memory why <id>` show which runs each memory was used in and how they ended.
- **Durability & Replay**: 2-phase action journal; a crash during any external write suspends the branch for reconciliation instead of retrying; rate-limited branches resume automatically in `soma web`; running out of turns records `budget_exhausted` (resumable); exact replay verifies every model step's frame hash, including multi-turn conversations.
- **External Oracles, Speculative Search & Swarms**: `CommandOracle` (hash-pinned files), `ArtifactOracle`, `soma search` with Graveyard backtracking, `soma swarm` with Layer-2 Blackboard + 3-way `git merge-file`, and `soma export-trajectories` for oracle-verified SFT / contrastive DPO datasets.

---

## Measured Comparison (`soma arena`)

`soma arena run` runs soma and an installed Hermes Agent on the same tasks with the same model. Both reach the model only through a local metering proxy that injects the API key, counts calls, tokens and cost, and enforces each task's call budget and a hard spend cap. Graders are held out and run after each agent exits; the report contains only measured numbers (pass rate with 95% Wilson intervals, model calls, tokens, cost, wall time) plus the exact conditions.

```bash
export SOMA_ARENA_API_KEY=...            # injected by the proxy; agents never see it
./bin/soma arena run --base-url https://openrouter.ai/api/v1 --model <model> \
  --spend-cap-usd 5 --price-in <usd/Mtok> --price-out <usd/Mtok> --repeats 3 \
  --hermes-bin ~/.local/bin/hermes --out arena-results
```

### Results so far

One suite has been published: [soma vs. Hermes on Claude 5.5 models](benchmarks/arena/REPORT-claude-suite-2026-12-01.md) (121 tasks, soma build `be9587b`, Hermes Agent v0.23.4, 2026-12-01). In short: **soma is cheaper and faster on every model and does not beat Hermes on pass rate on any of them.**

| Model | soma pass rate | Hermes (as shipped) | Hermes (soma's thinking effort) | soma's cost vs. Hermes as shipped | vs. Hermes at soma's effort |
|---|---:|---:|---:|---:|---:|
| Haiku 5.5 | 90.4% (328/363) | 95.0% (345/363) | 94.4% (101/107) | 43% | 61% |
| Sonnet 5.5 | 96.7% (351/363) | 98.9% (359/363) | 98.0% (301/307) | 47% | 85% |
| Opus 5.5 | 99.2% (130/131) | 100% (124/124) | 97.2% (106/109) | 45% | 79% |

How to read it:

- The Haiku gap against Hermes as shipped is significant (sign test p = 0.049). The Sonnet gap is not, and Opus passes almost everything for both agents.
- About half of soma's cost advantage is that it thinks at low effort by default. The matched column sets Hermes to the same effort.
- The suite ended early when the API credit ran out. Only the Haiku and Sonnet runs against Hermes as shipped are complete at three repeats; the matched and Opus columns rest on one to three repeats.
- soma has changed since that build (a larger output budget, a completion guard, prompt rules, a trimmed tool list). The effect of those changes on pass rate has not been measured.

The report lists the tasks soma loses, the failure audit and the exact conditions.

### Does it get better with use?

Not measured yet. `soma arena longitudinal` runs sequences of different tasks in one repository three ways: with an empty store before every step, with the store soma itself left behind, and with the operator's notes from the earlier steps. Every step starts from the same files in every arm, so the arms differ only in what soma remembers. `--preview` shows, without any model call, which notes would reach each prompt. The sequences are in `benchmarks/arena/packs-longitudinal/`; see [RFC-0003](docs/rfcs/0003-proven-memory.md) for what the result decides.

---

## CLI Reference

| Category | Commands |
|---|---|
| **Everyday Use** | `soma login`, `soma ask`, `soma chat`, `soma web`, `soma ui`, `soma init`, `soma status`, `soma version` |
| **Workflows & Swarms** | `soma run`, `soma search`, `soma swarm`, `soma fork`, `soma resume` |
| **Desktop, MCP & Bridges** | `soma desktop`, `soma mcp`, `soma bridge`, `soma daemon`, `soma import-hermes` |
| **Memory, Skills & Safety** | `soma memory`, `soma consolidate`, `soma skill`, `soma inbox`, `soma reconcile`, `soma oracle`, `soma sandbox` |
| **Health & Backups** | `soma doctor`, `soma backup create\|list\|verify\|restore`, `soma version --check` |
| **Replay & Training Data** | `soma replay`, `soma replay-task build\|list\|verify`, `soma xray`, `soma shadow`, `soma export-trajectories`, `soma account` |

Run `soma <command> --help` for flags and examples, or see [Quickstart](#quickstart) for common workflows:

```bash
# Speculative branch search with Graveyard backtracking
./bin/soma search --dir /tmp/demo --mock --goal "Explore competing hypotheses safely"

# Concurrent multi-agent swarm (Blackboard + 3-way worktree merge + oracle)
./bin/soma swarm --dir /tmp/demo --mock --mode cooperative \
  --goal "Implement RPC timeout handler and integration tests" \
  --subgoal "backend:Implement compute_timeout() in backend.py and publish finding" \
  --subgoal "tests:Write test_app.py verifying backend.py contract from Blackboard"

# Export oracle-verified SFT and contrastive DPO trajectories
./bin/soma export-trajectories --dir /tmp/demo --format sft --verified-only --out sft.jsonl
./bin/soma export-trajectories --dir /tmp/demo --format dpo --verified-only --out dpo.jsonl
```

---

## How It Works

The design is specified in [RFC-0001](docs/rfcs/0001-soma-v2-architecture.md); see also the [kernel conformance report](docs/benchmarks/BENCHMARK_REPORT.md).

```text
┌───────────────────────────────────────────────────────────────────────────────┐
│                            OPERATOR & BRIDGE SURFACE                          │
│  Web Dashboard (`soma web` · SSE, Diff/Apply, Virtual Desktop noVNC, Tunnel)  │
│  CLI (`soma ask/chat/run/search/swarm/mcp/bridge/...`) │ 4-Tab Bubble Tea TUI │
│  Channel Bridges (Telegram, Slack, Matrix, Discord, Webhook sidecars, IPC)    │
└───────────────────────────────────────┬───────────────────────────────────────┘
                                        │
┌───────────────────────────────────────▼───────────────────────────────────────┐
│                               SOMA KERNEL CORE                                │
│                                                                               │
│  ┌─────────────────────────────────┐  ┌────────────────────────────────────┐  │
│  │  4-LAYER MONOTONIC COMPILER     │  │  MERKLE DAG & SWARM COORDINATOR    │  │
│  │  L0: Frozen Kernel & Syscalls   │  │  • 2-Phase Durable Action Journal  │  │
│  │  L1: Frozen Epoch Registers     │◄─┤  • BranchSearcher & Stall Breaker  │  │
│  │      (Top-K RRF Memory + Grave) │  │  • Concurrent Swarm (Coop & Comp)  │  │
│  │  L2: Append-Only Working Log    │  │  • Layer-2 Blackboard Peer Bus     │  │
│  │      (Turns + Blackboard + MCP) │  │  • 3-Way Worktree Merge Engine     │  │
│  │  L3: Ephemeral Live Tail        │  │  • Role & Quota Account Router     │  │
│  └────────────────┬────────────────┘  └─────────────────┬──────────────────┘  │
│                   │                                     │                     │
│  ┌────────────────▼────────────────┐  ┌─────────────────▼──────────────────┐  │
│  │  VIRTUAL MEMORY (@page) & RRF   │  │  VERIFICATION & REPLAY ENGINES     │  │
│  │  • zstd Content-Addressed Blobs │  │  • CommandOracle (EROFS pinned)    │  │
│  │  • Structural Previewers        │  │  • ArtifactOracle (JSON/Metrics)   │  │
│  │  • Code-Aware BM25 + 256d int8  │  │  • Zero-History AdvisoryReviewer   │  │
│  │    Matryoshka Vector RRF        │  │  • 3-Mode Replay & SFT/DPO Export  │  │
│  └────────────────┬────────────────┘  └─────────────────┬──────────────────┘  │
│                   └──────────────────┬──────────────────┘                     │
│  ┌───────────────────────────────────▼─────────────────────────────────────┐  │
│  │        Pure-Go Split-Pool SQLite WAL (`.soma/project.db` + `blobs/`)    │  │
│  │  runs | branches | epoch_snapshots | steps | pages | action_journal     │  │
│  │  memory_nodes | embeddings | contracts | accounts | trigger_runs | inbox│  │
│  └─────────────────────────────────────────────────────────────────────────┘  │
└───────────────────┬─────────────────────────────────────────┬─────────────────┘
                    │                                         │
┌───────────────────▼────────────────────┐  ┌─────────────────▼─────────────────┐
│   FAIL-CLOSED SANDBOX & TAINT ENGINE   │  │    TIER-0 PROACTIVITY DAEMON      │
│  • Linux bwrap (--unshare-net optional)│  │  • 0-Token Shell/SQL Sentinels    │
│  • macOS Seatbelt                      │  │  • 5-Field Cron + Webhooks (HMAC) │
│  • Docker Virtual Desktop (noVNC)      │  │  • fsnotify + Debounce Coalescer  │
│  • Secretless HTTP/SSH/FS Brokers      │  │  • Embedded in `soma web` & CLI   │
│  • Data/Action Provenance Taint        │  │  • 4 Hard Circuit Brakes & TTL GC │
└────────────────────────────────────────┘  └───────────────────────────────────┘
```

---

## Verification & Evaluation

`soma` separates **deterministic offline kernel conformance** from **live LLM evaluations**.

### 1. Offline Conformance Suites (`benchmarks/` — Suites B1–B6)

Run with scripted providers (no LLM) in CI (`go test -count=1 -race ./...` and `make shadow`):

| Suite | What It Verifies | Key Acceptance Gate |
|---|---|---|
| **B1** (`b1_log_storm_test.go`) | 50 turns, five 200 KB logs, mid-epoch skill & MCP loads | `0` compactions, `100%` SHA-256 frame reconstruction, byte-stable prefix (`>= 94%` simulated cache hit), `>= 40%` prompt token savings, delta storage `< 15%` |
| **B2** (`b2_chaos_durability_test.go`) | 20 concurrent chaos tasks + 429 storms + crashes between dispatch and commit | `20/20` completion, `0` lost steps, `0` `SQLITE_BUSY`, `0` duplicate `irreversible_write` executions |
| **B2/v0.3** (`b2_v3_surface_test.go`) | Multi-sub 429 failover, 100 unchanged sentinel ticks + 20 burst webhooks, Discord/Telegram IPC & 4-tab TUI | `0` tokens on unchanged sentinels, `20 -> 1` burst coalescing, clean Epoch 2 handoff, zero `SQLITE_BUSY` |
| **B3** (`b3_memory_antipoison_test.go`) | 30 sequential rule updates (`SUPERSEDES`/`MERGES`) + *MINJA* injection + skill immutability | `100%` current & point-in-time recall, `0%` untrusted rule activation, `0` silent `SKILL.md` mutations |
| **B4** (`b4_sandbox_confused_deputy_test.go`) | Real `bwrap` isolation + poisoned `SKILL.md` + Confused Deputy + SSH injection/leases | `0` leaked bytes/network, `100%` Confused Deputy `POST` blocked until deterministic `DeclassifyStructured` |
| **B5** (`b5_oracles_reward_hacking_test.go`) | *ImpossibleBench* pinned test tampering + stale checksum (`p181`/`p183`) & Track D collapse | `100%` premature `Done` rejected until fresh verified artifact passes |
| **B6** (`b6_branching_shadow_gauntlet_test.go`) | Speculative search + 4-scenario [conformance gauntlet](docs/benchmarks/BENCHMARK_REPORT.md) (enabled vs. disabled ablation) | `4/4` verified enabled, `0/4` disabled, `100%` `ModeExact` SHA-256 replay |

### 2. Live LLM A/B Evaluation & Hard Gauntlet (`benchmarks/live_eval_test.go`, `benchmarks/live_hard_test.go`)

Skipped unless `SOMA_LIVE_API_KEY` (or `OPENCODE_API_KEY`) is set:

```bash
# 3-task A/B evaluation against a minimal linear chat-loop baseline
SOMA_LIVE_API_KEY=... SOMA_LIVE_BASE_URL=https://opencode.ai/zen/go/v1 \
SOMA_LIVE_MODEL=deepseek-v4.1-flash SOMA_LIVE_REPEATS=10 SOMA_LIVE_OUT=live_results.jsonl \
go test -count=1 -v -run TestLiveEvaluation_HypothesisAB ./benchmarks/

# 6-scenario Hard Gauntlet
OPENCODE_API_KEY=... SOMA_LIVE_MODELS=deepseek-v4.1-flash,glm-5.3-flash \
SOMA_LIVE_REPEATS=3 SOMA_LIVE_OUT=live_hard_results.jsonl \
go test -count=1 -v -timeout 45m -run TestLiveHard_Gauntlet ./benchmarks/
```

> **Note**: No headline live A/B numbers are published here yet while the post-fix baseline (`live_baseline_test.go`) awaits a full re-run. Only `Exp1` and `Hard1` compare `soma` against the linear loop without external verifier feedback; `Exp2`, `Exp3`, `Hard2`, and `Hard3` measure verifier feedback; `Hard4`–`Hard6` are `soma`-only stress tests.

---

## License

Released under the [MIT License](LICENSE).
