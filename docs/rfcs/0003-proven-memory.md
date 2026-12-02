# RFC-0003: Proven Memory — Experience That Is Admitted by Trial and Kept by Evidence

| Metadata | Value |
|---|---|
| **Document ID** | RFC-0003 |
| **Status** | Draft. Nothing here is built. Gated on §8 (P2 and P3) before the trial machinery. |
| **Depends on** | RFC-0001 §3 (DAG, replay, branch workspaces), §6 (memory graph), §7 (oracles, scheduler, daemon) |
| **Touches** | `internal/memory`, `internal/dag` (executor, swarm, blackboard), `internal/replay`, `internal/oracle`, `internal/workspace`, `internal/daemon`, `internal/store`, `internal/arena` |
| **New package** | `internal/trial` |

---

## 1. Summary

soma gets better with use only if what it remembers is true and useful. Today nothing checks
either. This RFC makes memory an evidence-driven system:

1. **Every accepted run becomes a replay task.** Its starting tree, its goal and the checks that
   failed before and passed after are frozen. Over time a project accumulates its own private
   benchmark, built from the operator's real work.
2. **Nothing enters memory untested.** A candidate memory is tried on replay tasks it did not come
   from, with the memory on and off, and admitted only if the result is better.
3. **Every memory carries its evidence.** Trials and live use feed a utility ledger. Memories that
   stop paying, or whose anchoring files changed, are retired.
4. **The trial runs are a swarm job.** Paired arms are sibling branches run by cheap workers at
   idle time, under the daemon's budget brake.
5. **The operator can see the curve.** `soma memory report` shows pass rate and cost on the
   project's replay tasks with memory on and off, and the evidence behind each memory.

No new vector store. Retrieval stays what it is (§2.1 explains why).

## 2. Evidence

### 2.1 Literature

Most 2026 entries were checked at abstract level only (the arXiv page was opened; the full paper
was not read). Numbers are as stated in the abstract.

| Finding | Source | Consequence here |
|---|---|---|
| On coding tasks with executable tests, 11 of 12 pairings of a solver with an existing memory system did not beat memory-off; injecting verified history helped 4 of 5 solvers by 1.1–4.5 points and cut steps for all 5 | VibeMemBench, [2609.23570](https://arxiv.org/abs/2609.23570) | Verified history is the asset; the memory system around it usually is not |
| Memory can break tasks that were solvable without it; unrelated history makes it worse; raw trajectories cut steps more than memory systems | MemDev-Bench, [2610.27524](https://arxiv.org/abs/2610.27524) | Gate on relevance; keep raw cases |
| Retrieved experience is followed, so errors propagate and are stored again; selective add and delete with evaluator feedback helps | Xiong et al., [2505.16067](https://arxiv.org/abs/2505.16067) | Admission and eviction, both driven by outcomes |
| Admitting a memory only after replaying with and without it: up to +19.9% on held-out tasks, 41% fewer memories kept (ALFWorld, WebShop) | Anchor, [2611.10382](https://arxiv.org/abs/2611.10382) | The admission trial of §4.4; not yet shown on coding |
| Meta-knowledge (validation routines) transfers across coding benchmarks, +3.7% average; low-level traces transfer negatively | Memory Transfer Learning, [2604.14004](https://arxiv.org/abs/2604.14004) | Two tiers: repo procedures and cases |
| Agents rely on raw experience and often ignore or misread condensed lessons | Zhao et al., [2601.22436](https://arxiv.org/abs/2601.22436) | Distilled lessons come last and must pass the same trial |
| Single-vector retrieval has a hard ceiling; across 11 methods no memory substrate dominates and over-retrieval hurts | LIMIT, [2508.21038](https://arxiv.org/abs/2508.21038); Harness the Memory, [2608.15008](https://arxiv.org/abs/2608.15008) | Do not invest in the store; retrieve less |
| Benign experience alone can degrade safety behaviour; poisoning success drops with realistic existing memory but is not zero | [2604.16968](https://arxiv.org/abs/2604.16968), [2601.05504](https://arxiv.org/abs/2601.05504) | A trial proves usefulness, not safety (§4.8) |

Expected size of the effect on coding, from the above: a few points of pass rate and a consistent
reduction in steps and cost. Not a step change. No benchmark was found that measures improvement
over weeks of real use, which is what §6 would report.

### 2.2 soma today

- **No write path from outcomes.** A memory is created only when the model calls the memory tool
  or `publish_finding` ([executor.go](../../internal/dag/executor.go)). Work orders do not offer
  the memory tool ([toolset.go](../../internal/dag/toolset.go)).
- **No relevance gate.** `loadMemoryAndGraveyard` injects every active memory in scope, and ranks
  against the goal only when there are more than `MaxLayer1Memories` (25). Below that, unrelated
  memories go into every prompt, which is the condition the literature says hurts.
- **Acceptance is not recorded.** Applying a branch to the project calls
  `ApplyBranchWorkspace` and stores nothing.
- **Ordinary runs have no oracle.** This checkout's database: 15 runs, 485 steps, 0 contracts,
  1 memory node, 7 of 15 runs ended with status `stopped`.
- **The arena cannot see memory.** Every attempt starts in a fresh workspace with an empty store.

### 2.3 Is an effect detectable?

From soma's attempts in two complete suite runs (121 tasks, 3 repeats):

| | Haiku 5.5 | Sonnet 5.5 |
|---|---|---|
| Cost variation across repeats of one task (CV), median / p75 / p90 | 0.07 / 0.12 / 0.18 | 0.03 / 0.05 / 0.13 |
| Tasks with mixed pass and fail across repeats | 13 of 121 | 7 of 121 |
| Tasks already at the floor of 3 model calls | 73 of 121 | 79 of 121 |
| Cost per attempt, median | $0.0024 | $0.027 |

- A 20% cost reduction on one task is detectable with about 2–6 repeats per arm at these CVs.
  Three repeats underestimate variance, and GLM 5 Flex runs swung far more (one task went from 9
  to 38 calls), so repeats must be set per model from measured variance.
- Most arena tasks have no headroom: they already finish in three calls. Trials must pick tasks
  with headroom (unstable pass, or cost well above the floor).
- At arena task size a trial of 4 tasks × 2 arms × 3 repeats is 24 runs: roughly $0.06 on Haiku or
  $0.65 on Sonnet. Real runs in this checkout average about 32 steps, so expect ten times that.

## 3. Terms

- **Outcome**: what is known about whether a run's result was right.
- **Replay task**: a frozen task that can be run again and checked without the operator.
- **Candidate**: a proposed memory. Never injected.
- **Trial**: paired runs of replay tasks with and without one candidate.
- **Exposure**: a record that a memory was (or was deliberately not) in a live run's prompt.

## 4. Design

### 4.1 Outcome ledger

One row per finished branch, written by the surface that knows:

| Signal | Source | Weight |
|---|---|---|
| `contract_pass` / `contract_fail` | existing `contract_runs` | strong |
| `applied`, source `web` or `repl` | the operator clicked Apply or typed `/apply` | strong (human accepted) |
| `applied`, source `cli_auto` | `soma ask` applying on its own when the run ends | none by itself; it marks what a later correction would be about |
| `corrected` | a follow-up turn or new run on the same files within a window after `applied` | negative |
| `discarded` | reviewed and never applied | negative, derived from the absence of `applied`. Deleting a run deletes its outcomes with it, so deletion itself records nothing |
| `self_verified` | final check command in the journal exited 0 | weak |
| `stopped` | operator stopped the run | excluded |

Only `contract_pass` and `applied` without `corrected` count as accepted.

### 4.2 Replay tasks

Built at idle time from accepted runs, with no model calls:

- **Base tree**: the branch's base manifest already lists every file hash at start
  ([manifest.go](../../internal/workspace/manifest.go)). The contents are stored once in the
  existing content-addressed blob store; trees of one project share almost all blobs.
- **Goal**: the run's `goal_spec`, verbatim.
- **Check**: an explicit contract if the run had one. Otherwise the commands from the run's
  journal that exit non-zero on the base tree and zero on the accepted tree (fail-to-pass). The
  files those commands depend on that the run itself wrote (its tests) are pinned from the
  accepted tree and laid over the workspace before checking, using the existing hash-pinned
  `CommandOracle`.
- A run with no discriminating check does not become a replay task. It can still supply cases.

The replay set is the project's private benchmark. It is the thing no other harness has, and it is
what makes everything below testable.

### 4.3 Candidates

Three kinds, in the order they will be built:

1. **Repo procedures (mined, no model).** Commands that served as the passing check in two or more
   accepted runs; a failed command followed by the variant that worked (`pytest: not found` then
   `python3 -m unittest`); paths every accepted run in a scope read first.
2. **Cases (assembled, no model).** For an accepted run: goal, files touched, the final check
   command, a diffstat and the first lines of the diff. Retrieved by goal similarity inside the
   same repo scope only.
3. **Lessons (distilled by a model at idle time).** From pairs of a failed and an accepted attempt
   on similar goals, and from graveyard entries. Lowest priority; §2.1 says condensed lessons are
   the least reliably used.

Model-written memories (`memory_write`, `publish_finding` with `PersistToMemory`) become candidates
too instead of going straight to active. Operator-written memories stay trusted and active.

### 4.4 Admission trial

For candidate `c` mined from run `r`:

1. **Pick tasks.** Up to `k` replay tasks in `c`'s scope where retrieval would select `c` for the
   task's goal, excluding the task built from `r` and any task that shares `r`'s goal. Prefer
   tasks with headroom (§2.3). If fewer than two qualify, `c` waits.
2. **Run paired arms.** For each task, arm *off* is today's prompt; arm *on* adds `c` to Layer 1.
   Same model role, same Layer 0, sandbox without network, base tree restored from blobs.
3. **Stop early.** Repeats are added one pair at a time until the decision is clear or the
   candidate's budget is spent.
4. **Decide.**
   - *Admit*: pass rate not lower, and either pass rate higher or cost lower by at least `δ`.
   - *Reject*: pass rate lower, or cost higher by `δ`.
   - *Inconclusive*: stays a candidate and is retried when new replay tasks appear, up to a cap.

Procedures that are checkable without a model skip the trial: the command is run in the sandbox on
the current tree and admitted if it behaves as recorded.

Utility is stored per model family. A memory admitted on the worker model is a candidate again for
the frontier model.

### 4.5 Injection

- Retrieval is unchanged (BM25 + int8 vectors, RRF) but always runs for facts, with a similarity
  threshold and a cap of 8. Fewer than the cap is normal; zero is allowed.
- Rules and preferences are standing instructions, not statements about a goal, so they are
  always included as before. Until §4.3 turns model-written memories into candidates, a
  model-written rule still gets in ungated.
- The threshold (cosine 0.25) is calibrated only for the built-in lexical embedder, from a probe
  of 40 goal/memory pairs: related facts scored 0.32–0.44, unrelated ones at most 0.19, one
  borderline pair 0.29. With an external embedder facts are ranked and capped but not
  thresholded unless `SOMA_MEMORY_MIN_COSINE` is set. `SOMA_MEMORY_GATE=off` restores the old
  behaviour.
- Rank weighted by utility, and scope order repo → workspace → global, come with P4.
- The selected set is still frozen into Layer 1 at epoch start, so prompt-cache behaviour is
  unchanged.
- **Randomized withholding.** Each selected memory is left out with a small probability (default
  10%) and the choice is recorded. This gives an unbiased on/off comparison from live runs at no
  extra model cost.

### 4.6 Utility ledger and retirement

Each memory accumulates trial results and live exposures joined to outcomes. A memory is retired
(`valid_to` set, existing bi-temporal model) when the evidence says it no longer helps, when a
newer memory supersedes it in a head-to-head trial (`SUPERSEDES` edge), or when it goes stale.

### 4.7 Staleness

A memory records anchors: the paths it mentions and their content hashes at admission. When an
anchored file changes, the memory is suspended and re-queued as a candidate. This replaces the
current path-existence audit (`AuditWorkspace`) with a content check.

### 4.8 Safety

- Candidates from runs that read untrusted data stay quarantined for operator review, as today.
  A trial does not lift quarantine.
- Trials run sandboxed and offline. A memory that asks for an outside action shows up as a denied
  call, which rejects it.
- Candidate text passes the existing injection-pattern lint before any trial.
- A trial shows a memory is useful on replay tasks. It does not show it is harmless. Imperative
  rules that change behaviour broadly go to the inbox even when the trial passes.

### 4.9 Orchestration

- `internal/trial` plans trials; `SwarmCoordinator` runs them. Each arm is a sibling branch with
  its own workspace; the per-arm check is the task's oracle; the quota scheduler and the `worker`
  model role apply as for any swarm.
- The daemon starts trial batches when idle, under the existing quiet-hours and daily-budget
  brakes, with a separate memory budget so trials cannot starve user work.
- In a live swarm, findings still reach siblings through the blackboard for the current run. They
  reach durable memory only through §4.4.
- **The trial is not specific to memory.** A prompt rule, a model routing choice or a team shape
  (frontier lead with cheap workers, versus solo) is another treatment that can be run on the same
  replay tasks with the same decision rule. This RFC builds it for memory; a later RFC can use it
  to choose team configurations per project, which is where the multi-agent literature says the
  gains are conditional on task structure and need measuring rather than assuming.

## 5. Schema

```text
run_outcomes(branch_id, signal, weight, source, created_at)
replay_tasks(id, scope, source_run_id, goal, base_tree_hash, check_json, pinned_json,
             baseline_json, status, created_at)
memory_nodes += status 'candidate', anchors_json, origin ('operator'|'mined'|'case'|'lesson'|'model')
memory_trials(id, memory_id, replay_task_id, model_family, arm, repeat, branch_id,
              passed, cost_usd, model_calls, created_at)
memory_exposures(run_id, branch_id, epoch, memory_id, arm, rank, score)
memory_utility(memory_id, model_family, trials, d_pass, d_cost, exposures, updated_at)
```

## 6. What the operator sees

- `soma memory report [--scope]`: replay tasks in scope; pass rate and cost with memory on and
  off over time; per memory: origin, evidence, last trial, anchors.
- `soma memory why <id>`: the trials and live exposures behind one memory.
- `soma replay-task list|verify`: the project's benchmark and whether each check still
  discriminates.
- The web dashboard gets the same report. Candidates in quarantine appear in the inbox as today.

## 7. Non-goals

- A new vector database or embedding model.
- Chat-fact recall (LoCoMo-style memory).
- Fine-tuning from trajectories. The exporter exists; replay tasks would give it a held-out set.
- Sharing memory between users or machines.
- Building lead/worker teams. §4.9 provides how they would be evaluated.

## 8. Phases and gates

| Phase | Work | Model cost | Gate to continue |
|---|---|---|---|
| **P1** (built, not yet run against a model) | Outcome ledger, apply events, exposure logging, relevance gate with threshold and cap | none | Existing tests; no arena regression |
| **P2** (built; gate not met on the one history tried, see §8.1) | Replay-task builder and `replay-task verify` | none | On real history, a useful share of accepted runs yields a discriminating check. If under about a third, the check source in §4.2 needs rethinking before anything else |
| **P3** | Arena tier `longitudinal`: sequences of related tasks in one repo, store kept between tasks. Baseline by hand: inject the verified earlier solution as a case and compare on/off | small | A hand-picked verified case measurably helps. If it does not, stop: automated admission cannot do better than this |
| **P4** | `internal/trial`, admission for procedures and cases, per-model utility | budgeted | On the longitudinal tier, admitted memory beats both memory-off and admit-everything |
| **P5** | Randomized withholding, retirement, anchors, `memory report` | none extra | Retired memories are ones whose removal does not hurt on replay |
| **P6** | Distilled lessons | budgeted | Lessons pass trials at a rate that justifies their cost |

P1 is worth doing regardless of the rest: it fixes the missing relevance gate and starts recording
the data every later phase needs.

### 8.1 What P2 showed on real history

`soma replay-task build --include-unreviewed` on a copy of this checkout's own store (34
branches, 2026-12-02) built **no** tasks:

| Branches | Reason |
|---:|---|
| 16 | the run did not complete |
| 12 | the run changed no files (browser, desktop and question tasks) |
| 3 | no recognised test or build passed after the last change |
| 3 | no workspace checkpoints (runs older than checkpointing) |

Two things follow.

- **This history is not coding work.** Most of it is MCP and desktop tasks. Replay tasks as
  designed only exist for runs that change files and run a test. The gate has to be tried on a
  project used for coding before it says anything about the design.
- **Models hide their own test results.** In the runs that did test, the commands look like
  `python3 -m unittest ... 2>&1 | tail -4; echo "exit: $?"; ls -la`. The shell's exit status is
  then the last command's, so a recorded `exit_code=0` says nothing about the tests. The
  attestation (`dag.Attest`) reports such a run as `ran`, never `checked`, and no task is built
  from it. Getting usable checks out of ordinary runs needs the model to stop masking exit
  status (a kernel prompt rule, to be measured on the arena) or soma to run the check itself.

The check a task uses comes from the same record that produces the verification line shown to
the user (`internal/dag/attest.go`), which is also stored as an `attested` outcome.

## 9. Risks

- **Tasks may not recur.** The papers' gains come from related history. A project where every
  task is novel gets procedures and little else. P3 measures this on a constructed sequence; real
  use may differ.
- **Checks written by the agent are weak.** Fail-to-pass filtering removes trivial ones, not wrong
  ones. A replay task with a bad check admits bad memories. Mitigation: prefer explicit contracts
  and human-applied runs; show each task's check in the report.
- **Overfitting to the replay set.** A memory can help the tasks it was tried on and nothing else.
  Mitigations: never try a memory on its source; withholding in live runs is the independent
  check; retire on live evidence.
- **Replay tasks age.** A base tree from six months ago is a valid test but a poor predictor.
  Weight recent tasks; drop tasks whose files no longer exist.
- **Cost.** Trials are real runs. The budget is separate and capped; with no budget the system
  degrades to mined procedures with direct verification.
- **Model changes.** Utility is per model family; a new model starts with candidates.
- **Storage.** Base trees are deduplicated blobs, but a large repo with many tasks grows the
  store. Cap replay tasks per scope.

## 10. Open questions

1. What window after `applied` counts a later edit of the same files as `corrected`?
2. Should a memory admitted by trial but never selected in live runs be retired for disuse?
3. Should operator-written memories be trialled too (reported, never auto-retired)?
4. Is 10% withholding acceptable in interactive use, or should it apply only to background runs?
5. For non-code projects with no commands to check, is `applied` plus `ArtifactOracle` enough to
   build replay tasks?
