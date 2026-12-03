# Memory

soma keeps notes about your project between sessions and puts the relevant ones in the prompt of each new task. This page explains what is stored, what reaches the prompt, how to see what soma remembers, and what is not built yet.

Memory lives in the project's own database (`.soma/project.db`). Nothing is shared between projects.

## What a memory is

A memory is one short piece of text with a kind:

| Kind | Meaning | In the prompt |
|---|---|---|
| `rule` | A standing instruction, for example "never push to main". | Always. |
| `preference` | A standing preference, for example "use tabs". | Always. |
| `fact` | Something true about the project, for example "tests run with `go test ./...`". | Only when it is about the task. |

Records of approaches that were tried and failed are kept separately and are always shown too.

You add memories yourself, and in some sessions the agent adds them (see "Notes the agent writes"). `soma ask` does not offer the agent the note-writing tool; it can only read memory.

## Manage memories

Add one. The default kind is `rule` and the default scope is `global`, which here means every task in this project:

```bash
soma memory add --kind rule --content "never push to main"
```

```bash
soma memory add --kind fact --content "integration tests need the DB_URL variable"
```

List the active memories:

```bash
soma memory list
```

Change one, in place or through your `$EDITOR` when `--content` is left out:

```bash
soma memory edit <id> --content "new text"
```

Replace one with a new version and keep the history (the old one stops being active):

```bash
soma memory supersede <id> --content "replacement text"
```

Look for memories that mention files that no longer exist:

```bash
soma memory audit
```

`soma memory merge <id1,id2,...> --content "..."` combines several into one, and `soma memory graph <id>` shows how a memory relates to others. `soma consolidate` runs the same kind of audit and puts a report in the inbox.

## What reaches the prompt

Rules and preferences always go in. Facts go through a relevance gate: a fact is included only if it is similar enough to the task, and at most 8 facts are included. Studies of coding agents with memory suggest unrelated history makes runs worse, which is why facts are gated.

How similarity is measured depends on the embedder. With the built-in word-overlap embedder the threshold is 0.25. If you configure an embedding endpoint, facts are ranked and capped but not thresholded unless you set a threshold. The embedding endpoint is set in the dashboard, or with `SOMA_EMBED_URL` and `SOMA_EMBED_MODEL` for the terminal commands. Without one, soma uses the built-in embedder.

Three environment variables tune the gate:

| Variable | Effect |
|---|---|
| `SOMA_MEMORY_GATE=off` | No gate: every active memory is eligible, up to the prompt's overall memory cap. |
| `SOMA_MEMORY_MIN_COSINE` | Least similarity a fact needs. `0` or less removes the threshold. |
| `SOMA_MEMORY_MAX_FACTS` | Most facts per prompt. `0` or less removes the cap. |

## See what soma remembers and used

```bash
soma memory report
```

The report lists every memory, how many runs had it in their prompt, and how those runs ended. It also has a table comparing runs with memory in the prompt against runs without. Add `--scope <scope>` to list one scope, or `--json` for machine-readable output. The columns count runs, runs whose changes you applied yourself, runs whose result was `checked` or `verified` (see [getting-started.md](getting-started.md)), and failing runs.

Read the table with care. It counts ordinary use and is not a controlled comparison: runs that got memory are different runs from those that did not, so a gap between the two rows does not show that memory helped or hurt. The report prints this caveat itself.

To see the runs behind one memory:

```bash
soma memory why <id>
```

Both commands only read.

## Notes the agent writes, and quarantine

In sessions where the agent can write notes, a note goes in as active. But if the run has already read untrusted content (a web page from search or fetch, or the response of an MCP tool), the note is quarantined instead. It is stored as proposed, it does not reach any prompt, and it appears in your inbox. The same applies to findings a run shares with other agents.

The reason: untrusted content can contain instructions, and a note that quotes them would repeat them in every later task. Review quarantined notes with:

```bash
soma inbox list
```

```bash
soma inbox approve <item_id>
```

Approving activates the memory. `soma inbox dismiss <item_id>` throws it away.

## Replay tasks

A replay task freezes a run you accepted: the tree it started from, its goal, and a test or build command that failed before the change and passes after it. A run counts as accepted when you applied its changes yourself (the dashboard's Apply to Project, or `/apply` in chat) or when an external contract check passed. Changes applied automatically by `soma ask` do not count.

```bash
soma replay-task build
```

```bash
soma replay-task list
```

```bash
soma replay-task verify --all
```

`build` makes tasks from finished, accepted runs that have a usable check, and says why it skipped the others. `--include-unreviewed` also takes completed runs nobody reviewed; their checks are the run's own, so such tasks prove less. `verify` runs each task's check on the starting tree and on the accepted tree, in the sandbox, with a time limit per run (`--timeout`, 5 minutes by default). Building and verifying make no model calls.

A run only yields a task if it changed files and a recognised test or build passed afterwards. On the one real history the authors tried it on, no tasks were built, mostly because that history was not coding work.

## What is not built

Replay tasks are a measuring tool. Nothing uses them yet to decide which memories to keep. Specifically, these are not built:

- Admission trials, which would test a candidate memory against replay tasks before it is allowed in.
- Automatic retirement of memories that do not help.

Today a memory stays until you change, supersede or dismiss it. The design and its status are in [docs/rfcs/0003-proven-memory.md](rfcs/0003-proven-memory.md). To measure whether earlier tasks help later ones in a repository, `soma arena longitudinal` runs sequences of related tasks with soma's store empty, kept, or holding operator notes; `--preview` makes no model call and shows which notes the gate would include.
