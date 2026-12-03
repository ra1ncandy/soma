# Getting started

This page takes you from nothing to a first task run on your own project. It assumes Linux, macOS, or Windows with WSL2, and a git repository you can experiment in.

## What soma does

soma is an AI agent that you run on your own machine. You give it a task in plain English and it works in your repository.

- It does the work in an isolated copy of your project: a git worktree when the project is a clean git repository, otherwise a plain copy. Your files are not touched until the changes are applied (see "Review before you apply" for the one exception).
- It runs shell commands only inside an operating-system sandbox: bubblewrap on Linux, Seatbelt on macOS. On Windows, soma runs only inside WSL2.
- After each run it prints one line saying what its own record shows about whether the result was checked.
- It keeps memory of the project between sessions. See [memory.md](memory.md).

## Install

### Build from source (works today)

No release has been published yet, so the installer script below has nothing to download. Build from source instead. You need git, make, and the Go version named in `go.mod` (Go 1.26.0 or newer).

```bash
git clone https://github.com/ra1ncandy/soma
```

```bash
cd soma && make build
```

This writes `bin/soma` and `bin/soma-bridge-discord`. Copy `bin/soma` somewhere on your `PATH`:

```bash
install -m 0755 bin/soma ~/.local/bin/soma
```

### One-line installer (once the first release exists)

`scripts/install.sh` downloads the release archive for your OS and CPU, checks it against the release's `SHA256SUMS` file, and installs `soma` and `soma-bridge-discord` to `~/.local/bin`. It does not use sudo.

```bash
curl -fsSL https://raw.githubusercontent.com/ra1ncandy/soma/main/scripts/install.sh | sh
```

| Variable | Meaning | Default |
|---|---|---|
| `SOMA_VERSION` | Release tag to install, for example `v0.1.0` | latest release |
| `SOMA_INSTALL_DIR` | Directory to install into | `$HOME/.local/bin` |

On Linux the script warns if `bwrap` is missing.

### Linux: install bubblewrap

Shell commands run inside `bwrap`. Without it soma refuses to run shell tools; it does not fall back to running them unsandboxed. Install it with your package manager, for example:

```bash
sudo apt install bubblewrap
```

Check the install and the sandbox:

```bash
soma version
```

```bash
soma doctor
```

`soma version --json` prints the same information as JSON. `soma version --check` asks GitHub for the latest release. soma never checks for updates unless you pass `--check`.

## Connect a model

soma needs a model provider. `soma login` stores one for the current project:

```bash
soma login
```

It asks you to pick Anthropic, OpenAI, OpenRouter, Ollama (local), or a custom OpenAI-compatible URL, then asks for a key and a model. It checks the key with a models-list request, which is free.

For scripts, pass flags. The key is never accepted as a flag value; read it from an environment variable or from standard input:

```bash
soma login --provider anthropic --api-key-env ANTHROPIC_API_KEY --model <model-id>
```

```bash
printf '%s' "$KEY" | soma login --provider openrouter --api-key-stdin
```

Other flags: `--base-url` (required for `--provider custom`), `--no-verify` (save without contacting the provider), `--dir` (a different project).

The key is stored in plain text in `.soma/harness.json` with file mode 0600. Anyone who can read that file can read the key. Do not commit `.soma/`; add it to your `.gitignore`.

To use one login in every project, add `--global`. That saves under `~/.soma` and is used by `soma ask`, `soma chat` and `soma run` in any project that has no provider of its own. A project's own login wins over the global one. The dashboard (`soma web`) reads only the project's accounts. [configuration.md](configuration.md) lists the full order soma uses to pick a provider.

No model yet? Add `--mock` to `ask` or `chat` to run against an offline stand-in. It is useful for seeing the flow, not for real work.

## Run a task

From the root of your project:

```bash
soma ask "add a unit test for the parse function in parser.go"
```

The first run creates `.soma/` in the project. The answer prints on stdout. The verification line prints on stderr, so you can pipe the answer elsewhere.

### Review before you apply

`soma ask` applies the run's changes to your project when the run ends, unless the run is waiting for your approval of an action. That is the default (`--apply on-stop`). To keep your files untouched and look first, use:

```bash
soma ask --apply never "add a unit test for the parse function in parser.go"
```

`--apply completed` applies only when the run finished normally.

Other surfaces do not apply on their own. In `soma chat`, type `/diff` to see the changes and `/apply` to merge them into your project with a 3-way merge. In the dashboard, a finished task has Review Diff and Apply to Project buttons.

## Read the verification line

After a run that changed files, soma prints a line like `verification: unchecked — 1 file (…) changed and nothing was run afterwards.` It is computed from soma's record of what ran, not from what the model says. It reports facts, not whether the change is correct.

| Status | Meaning |
|---|---|
| `verified` | An external contract check (see `soma oracle`) passed. |
| `checked` | A recognised test or build command (such as `go test`, `pytest`, `npm test`, `cargo build`) exited 0 after the last change. |
| `ran` | Commands exited 0 after the last change, but none was a recognised test or build. |
| `unchecked` | Files changed and nothing ran afterwards. |
| `failing` | The deciding command, or an external check, failed. |

A run that changed no files prints no line. A test command whose exit status is hidden by a pipe or a trailing command (`pytest | tail`) counts as `ran`, not `checked`.

## Have a conversation

`soma chat` opens a terminal conversation in the project.

```bash
soma chat
```

Continue the most recent conversation in this project, or a specific one:

```bash
soma chat --continue
```

```bash
soma chat --resume <branch_id>
```

When you leave, chat prints the `--resume` command for that conversation. Inside chat, `/sessions` lists recent conversations and `/help` lists every command: `/new`, `/resume`, `/sessions`, `/search`, `/todo`, `/diff`, `/apply`, `/status`, `/help`, `/exit`. End a line with `\` to continue typing on the next line. Ctrl+C interrupts the running turn.

## Use the dashboard

```bash
soma web
```

This serves a dashboard at `http://127.0.0.1:7420`. It listens on the loopback address only. Binding another address needs `--allow-remote` and the `SOMA_WEB_TOKEN` environment variable. There is also a terminal interface, `soma ui`.

## Check health and back up

```bash
soma doctor
```

`doctor` only reads; it never changes anything. See [troubleshooting.md](troubleshooting.md) for what each line means. Take a backup of soma's state with `soma backup create`.

## Where next

- [configuration.md](configuration.md): files, settings and environment variables.
- [memory.md](memory.md): what soma remembers and how to see it.
- [bridges.md](bridges.md): using soma from Telegram, Slack and other chat apps.
- [troubleshooting.md](troubleshooting.md): when something does not work.
