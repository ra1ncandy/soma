# Troubleshooting

Start with `soma doctor`. It checks the project's state, prints one line per check, and for every warning or failure names the command that fixes it. It only reads; it never changes anything and has no repair mode.

```bash
soma doctor
```

`--deep` runs the full database integrity check and re-hashes every blob (slower). `--json` prints the report as JSON. The exit status is 1 if any check failed and 0 otherwise, so warnings do not fail it.

| Check | What it looks at |
|---|---|
| `database` | `.soma/project.db` opens and passes SQLite's quick check. |
| `schema` | The database version matches this soma. An older database upgrades itself, after a backup, the next time a command opens the project. A newer one needs a newer soma. |
| `blobs` | Blobs the database refers to exist in `.soma/blobs` and, with `--deep`, hash correctly. |
| `sandbox` | A sandbox backend is available (see below). |
| `accounts` | A model account exists, and none is in cooldown or over its daily budget. |
| `branches` | No task has been marked running for over an hour without an update. |
| `workspaces` | No workspace folder belongs to a deleted task. |
| `backups` | A backup exists, is readable, and is under 72 hours old. |
| `crash reports` | soma has not crashed in the last 7 days. |

## Shell commands are refused (sandbox)

soma runs shell commands only inside an OS sandbox. If no sandbox is available it refuses to run them, rather than running them unprotected. `soma init` and `soma doctor` say so.

- **Linux** needs bubblewrap. Install `bubblewrap` with your package manager (`apt`, `dnf`, `pacman`), then run `soma doctor` again. The check looks for `bwrap` on your `PATH`. To prove it actually works here, run a command through it:

```bash
soma sandbox exec -- echo hi
```

- **macOS** uses Seatbelt (`/usr/bin/sandbox-exec`). If doctor reports it missing or blocked, soma cannot run shell commands. Seatbelt is a weaker sandbox than Linux's: its profile allows everything by default and denies specific things, and its network setting is all or nothing. [SECURITY.md](../SECURITY.md) lists the limits.
- **Windows** is not supported directly. Install WSL2 and run soma inside it.

Docker is not part of the sandbox. It is needed only for the virtual desktop (`soma desktop`, and the `--desktop` flag).

### A command cannot reach the internet, or cannot find a tool

Shell commands have no network by default, so `curl`, `pip install`, `npm install` and `git fetch` fail. In the dashboard, Settings has an option, "Allow outbound internet access inside sandboxed commands". Only tasks started from the dashboard use it; `soma ask`, `soma chat` and chat bridges always run shell commands offline. On Linux, even with the option on, only programs that honour HTTP(S) proxy settings get network.

Commands see only `/usr` and the project. A toolchain installed elsewhere (a virtualenv, `~/.cargo`) is invisible. Expose it read-only with `SOMA_SANDBOX_RO_BINDS`; see [configuration.md](configuration.md).

## Model provider errors

When the provider refuses a request, soma names the cause. Run `soma account status` to see account state.

| Message says | Meaning | What to do |
|---|---|---|
| rejected the API key | The key is wrong or revoked. | Fix the key with `soma login`, in the dashboard under Settings, or in `SOMA_API_KEY`. |
| no credit left | The account is out of credit. | Add credit with the provider, or use another key. |
| refused this key access to the model | The key's plan or project may not use that model. | Pick another model (`SOMA_MODEL`) or change the key's access. |
| does not have the model | The model name is wrong for this provider. | Check `SOMA_MODEL` and that `SOMA_API_BASE` points at the right provider. |
| is rate limiting requests | Too many requests per minute. | soma waits and retries by itself. `soma account reset-cooldown <account_id>` clears the wait. |
| usage limit is used up | A daily, weekly or plan window is exhausted. | Wait for the reset time in the message, use another account, or raise the limit. |
| larger than the model accepts | The conversation outgrew the model's context. | Start a new task, or use a model with a larger context window. |
| is overloaded, or had an internal error | A temporary problem at the provider. | soma already retried. Try again shortly, or add a second account with `soma account add` for failover. |
| returned an error soma does not recognise | None of the above matched. | Compare `SOMA_API_BASE`, `SOMA_API_KEY` and `SOMA_MODEL` with the provider's message, which is quoted at the end. |

A rejected key, empty credit, a refused model and a missing model are not retried and do not put the account into cooldown, because retrying cannot help. Only rate limits and used-up usage windows do.

`no provider configured` means no model is set up: run `soma login`, or set `SOMA_API_BASE` and `SOMA_MODEL`. See [configuration.md](configuration.md) for the order soma looks in.

## A run stopped before finishing

- **Waiting for approval.** Actions with outside effects, especially after the agent read web content, wait in the inbox. Run `soma inbox list`, then `soma inbox approve <id>` or `soma inbox dismiss <id>`. Then continue with `soma resume <branch_id>`.
- **Out of steps.** `soma ask` stops after 40 turns and `soma chat` after 60 per message. Raise `--max-turns`, or continue the conversation.
- **Marked running but nothing is happening.** `soma doctor` reports tasks with no update for an hour. If no soma process is working on one, `soma resume <branch_id>` continues it.
- **An action was interrupted mid-flight.** A crash during an outside action leaves it as ambiguous, and soma will not retry it by itself. Resolve it with `soma reconcile <action_id> --outcome succeeded` (or `failed`), after checking what actually happened; the action is listed in the inbox.

## Changes did not land, or landed unexpectedly

- `soma ask` applies the run's changes to your project when the run ends, even if the run did not finish. It prints a note when that happens. To look before anything changes, use `--apply never`.
- `warning: changes were NOT applied` means the merge failed, for example because you edited the same files meanwhile. The changes are kept in the run's workspace, and the path is printed. In the dashboard, use Review Diff and Apply to Project; in chat, `/diff` and `/apply`.
- soma works in a git worktree only when the project directory is a git repository root with at least one commit and no uncommitted changes outside `.soma`. Otherwise it uses a copy of the folder. Add `.soma/` to `.gitignore` so it does not clutter `git status`.

## The dashboard

- It listens on `127.0.0.1:7420`. Another address needs `--allow-remote` and `SOMA_WEB_TOKEN`.
- If you reach it through a custom local host name and no token is set, add the name to `SOMA_ALLOWED_HOSTS`.
- Settings changes take effect for tasks started from the dashboard. Bridges and schedules reload when you save.

## Chat bridges

- **No reply at all.** The sender is not allowed. Check `soma bridge paired` and the bridge's allowlist, and pair the sender (see [bridges.md](bridges.md)).
- **Messages are ignored in a Telegram group.** Free-form text works only in a private chat with the bot; slash commands work in groups.
- **Slack, Mattermost, Google Chat or Discord never get messages.** They deliver to `/webhooks/bridges/<channel>` on the dashboard, which must be reachable from the internet.
- **The bot forgot the earlier conversation.** The chat was idle longer than the window (`SOMA_BRIDGE_CONVERSATION_IDLE`, 12 hours by default), or you sent `/new`, or the last run was waiting for approval.

## Memory

- **A note the agent wrote is missing.** If the run had read web or MCP content, the note was quarantined. Check `soma inbox list`.
- **A fact is not used.** Facts are included only when relevant to the task. See `soma memory report` and [memory.md](memory.md).

## Damaged or lost state, and backups

If `soma doctor` reports a damaged database or missing blobs, stop soma (the dashboard, the daemon and any running task), then restore the newest backup:

```bash
soma backup restore latest
```

Restore verifies the backup first, moves your current files into `.soma/backups/pre-restore-<time>/` without deleting them, and refuses to run while another process has the database open. `--with-config` also restores `harness.json`, skills and other config. Blobs are restored only from backups made with `--with-blobs`.

`soma backup create` takes a backup now, `soma backup list` lists them, and `soma backup verify <name|latest>` checks one. The dashboard and `soma daemon start` take a backup once a day in the background; `SOMA_AUTO_BACKUP=off` turns that off. A backup holds a copy of `harness.json`, so it contains your keys in plain text; treat the backups folder like the original.

## Crash reports

If soma dies from a panic or a Go runtime fatal error, it leaves a report in `~/.soma/crashes/`. The next soma command prints where it is, and `soma doctor` lists crashes from the last 7 days.

A report holds the soma version, the Go version, the OS and CPU architecture, the name of the subcommand (never its arguments), and the Go runtime's own crash output: the panic message and stack trace. It never contains your prompts, command-line arguments, environment variables or file contents. Nothing is uploaded. soma keeps the newest 20 reports.

The panic message is free text from the program, so read a report before you attach it to an issue.

## Reporting a problem

Include the output of `soma version` and `soma doctor`, and any crash report. Open an issue on the project's GitHub repository, `ra1ncandy/soma`. Report security problems privately through GitHub Security Advisories, as described in [SECURITY.md](../SECURITY.md).
