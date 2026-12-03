# soma documentation

soma is a self-hosted AI agent that works in your repository. It does each task in an isolated copy of the project so you can review a diff first, runs shell commands only inside an OS sandbox, tells you after each run whether the result was checked, and remembers the project between sessions.

## User guide

Read these in order if you are new.

| Page | What it covers |
|---|---|
| [Getting started](getting-started.md) | Install, connect a model, run a task, review changes, read the verification line. |
| [Configuration](configuration.md) | Files in `.soma/` and `~/.soma/`, how a provider is chosen, and every environment variable. |
| [Memory](memory.md) | What soma remembers, what reaches the prompt, how to inspect and correct it. |
| [Chat bridges](bridges.md) | Using soma from Telegram, Slack, Matrix and other chat apps, and who is allowed to. |
| [Troubleshooting](troubleshooting.md) | `soma doctor`, sandbox problems, provider errors, backups and crash reports. |

## Project documents

- [Changelog](../CHANGELOG.md)
- [Security policy and threat model](../SECURITY.md)
- [README](../README.md)

## Design and measurements

These are for people who want to know how soma works or how it was measured. You do not need them to use soma.

- [RFC 0001: architecture](rfcs/0001-soma-v2-architecture.md)
- [RFC 0003: proven memory](rfcs/0003-proven-memory.md): the memory design, with what is built and what is not
- [Benchmark report](benchmarks/BENCHMARK_REPORT.md)
