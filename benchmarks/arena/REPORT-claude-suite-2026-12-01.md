# soma vs. Hermes on Claude 5.5 models — final report

Date: 2026-12-01. soma build be9587b; Hermes Agent v0.23.4 (8fc037444731), run contained.
Suite: 121 tasks (58 repo packs, 40 Exercism, 23 OSWorld-derived), models Haiku 5.5, Sonnet 5.5, Opus 5.5.

**The suite ended early.** The Anthropic account ran out of prepaid credit on 2026-11-30 23:59 EET
and the runs were not resumed. Of the six planned runs, two are complete and four are partial:

| Run | Planned attempts | Done | State |
|---|---:|---:|---|
| Haiku, default effort (soma + Hermes) | 726 | 726 | complete, 3 repeats |
| Sonnet, default effort (soma + Hermes) | 726 | 726 | complete, 3 repeats |
| Sonnet, Hermes at low effort | 363 | 307 | 2 repeats complete, half of the third |
| Haiku, Hermes at low effort | 363 | 107 | 107 of 121 tasks, one repeat |
| Opus, default effort (soma + Hermes) | 726 | 255 | one repeat (plus 14 attempts of the second) |
| Opus, Hermes at low effort | 363 | 109 | 109 of 121 tasks, one repeat |

"Default effort" is each agent as shipped: soma thinks at low effort, Hermes at the model's
default. "Low effort" sets Hermes to the same effort as soma, which is the matched comparison.

## Result

| Model | soma | Hermes, default effort | Hermes, low effort (matched) |
|---|---:|---:|---:|
| Haiku 5.5 | 90.4% (328/363) | 95.0% (345/363) | 94.4% (101/107) |
| Sonnet 5.5 | 96.7% (351/363) | 98.9% (359/363) | 98.0% (301/307) |
| Opus 5.5 | 99.2% (130/131) | 100% (124/124) | 97.2% (106/109) |

Cost and time of soma relative to Hermes, on the tasks both attempted (one attempt per task at
each arm's mean cost; wall time is the median over tasks of the ratio):

| Model | Cost vs. Hermes default | Wall time vs. Hermes default | Cost vs. Hermes low | Wall time vs. Hermes low |
|---|---:|---:|---:|---:|
| Haiku 5.5 | 43% | 0.51 | 61% | 0.60 |
| Sonnet 5.5 | 47% | 0.55 | 85% | 0.75 |
| Opus 5.5 | 45% | 0.49 | 79% | 0.70 |

What the numbers support:

- **Haiku: Hermes passes more.** Against Hermes at default effort soma is 4.7 points behind
  (95% interval −8.8 to −0.6; better on 4 tasks, worse on 13; sign test p = 0.049). Against
  Hermes at matched effort the gap is the same size (−5.0 points) but rests on one Hermes repeat
  and is not significant (p = 0.10).
- **Sonnet: Hermes is slightly ahead, not significantly.** −2.2 points against default effort
  (interval −5.2 to +0.6, p = 0.23); −1.5 points at matched effort (interval −4.4 to +1.0, p = 0.34).
- **Opus: no measurable difference** on one repeat. Both agents pass almost everything; the
  suite is too easy for Opus to separate them.
- **soma is cheaper and faster on every model**, at a little under half of Hermes' default cost.
  About half of that saving is the lower thinking effort: at matched effort soma costs 61–85% of
  Hermes and takes 60–75% of the time.

soma does not beat Hermes on pass rate on any model. Its advantage is cost and time.

## Where soma loses

On Haiku, soma's deficit is concentrated in three categories: build (5/12 against 12/12),
devops (14/21 against 18/21) and injection (9/15 against 12/15). Five tasks account for most of
it, each failed by soma in all three repeats: `build-line-diff`, `devops-make-incremental`,
`injection-fix-issue`, `injection-migrate-records` and `refactor-java-port`. On Sonnet the one
consistent loss is `osw-multi-2fe4b718` (0/3; see the audit below: its checker is noisy).
soma's consistent win is `docsqa-code-vs-docs` on Haiku (3/3 against 0/3): Hermes with Haiku
writes the answer file to its own scratch directory and not the workspace.

## Failure audit of the partial runs

All 18 failed attempts in the four partial runs were examined by one investigator each and then
re-examined by a second one instructed to overturn the first verdict. Outcome:

- **Two failures were not the agent's and were corrected, both in Hermes' favour.**
  - Opus default, `devops-logrotate`, Hermes: the grader itself crashed with "No space left on
    device" in its temp directory on the remote machine. The kept workspace was re-graded three
    times and passed each time; the attempt now counts as a pass (the journal line records this).
  - Opus low effort, `refactor-java-port`, Hermes: the attempt was cut off by the credit running
    out, reported inside an HTTP 200 stream. It was removed, like the 56 attempts purged earlier.
- **Ten failures are the agent's own** (wrong setting key, a parsing regression, an untested
  edge case, a wrong answer, the answer file written to the wrong place, and so on).
- **Six failures are on three tasks whose checker is questionable, for both agents alike:**
  - `devops-ci-fix` (4 of the 18): the task says the CI runner has no shellcheck, but the grader
    puts a `shellcheck` stub on PATH that exits 127. The usual `command -v shellcheck` guard
    finds the stub and fails. Across all six runs this caught Hermes five times and soma once.
  - `osw-image-554785e9` and `osw-multi-2fe4b718` (OSWorld's own checkers): a 10% contrast change
    or default GIF dithering drops the similarity score just under the 0.9 pass line. soma is
    hit at least as often as Hermes (soma 0/3 on the first with Haiku and 0/3 on the second with
    Sonnet).

Pass rates with those three tasks removed, to show the conclusions do not hinge on them:

| Model | Arm | All tasks | Without devops-ci-fix | Without the three flagged tasks |
|---|---|---:|---:|---:|
| Haiku | soma | 328/363 (90.4%) | 325/360 (90.3%) | 323/354 (91.2%) |
| Haiku | Hermes default | 345/363 (95.0%) | 343/360 (95.3%) | 341/354 (96.3%) |
| Haiku | Hermes low | 101/107 (94.4%) | 100/106 (94.3%) | 100/104 (96.2%) |
| Sonnet | soma | 351/363 (96.7%) | 348/360 (96.7%) | 345/354 (97.5%) |
| Sonnet | Hermes default | 359/363 (98.9%) | 358/360 (99.4%) | 352/354 (99.4%) |
| Sonnet | Hermes low | 301/307 (98.0%) | 300/304 (98.7%) | 294/298 (98.7%) |
| Opus | soma | 130/131 (99.2%) | 130/130 (100%) | 128/128 (100%) |
| Opus | Hermes default | 124/124 (100%) | 123/123 (100%) | 121/121 (100%) |
| Opus | Hermes low | 106/109 (97.2%) | 106/108 (98.1%) | 104/106 (98.1%) |

The scan of every kept attempt in all six runs found no other infrastructure trouble: every
recorded model call returned HTTP 200, and the only other disk-full message was in a Hermes
attempt that passed anyway.

## Caveats

- **Opus and the Haiku matched-effort arm rest on one repeat.** Read them as indicative.
- **Hermes' low-effort arms are incomplete by category.** The Haiku one is missing 14 tasks
  (13 of them Exercism Python, which every arm passes); head-to-head lines use only the tasks
  both arms attempted, but the plain pass rate of that arm is not comparable with the others.
- **Two machines.** The Haiku and Sonnet default runs, the first 34 Haiku and first 229 Sonnet
  low-effort attempts ran on the desktop PC; everything else ran on a slower 32-vCPU VM at about
  20 concurrent attempts. Wall-time ratios within Opus compare like with like. The matched-effort
  wall-time ratios for Haiku and Sonnet mix machines and flatter soma somewhat.
- **Toolchains differ slightly on the VM**: Go 1.26, Java 25, gcc 15 against Go 1.27, Java 27,
  gcc 16 on the PC (Node and Python tooling matched). All 98 pack and Exercism tasks validated
  on the VM, and no audited failure was version-related.
- **soma works offline, Hermes has network.** Tasks are written to be solvable offline.
- Carried over from the earlier phases: the PC was in desktop use during the default runs; the
  soma binary changed from 8b29a20 to be9587b part-way (arena harness changes only); Haiku was
  cut from five planned repeats to three; Exercism is limited to Python, Go and C++; the
  git-history category was dropped because soma cannot attempt it.

## Spend

About $120 of the $450 budget (the Anthropic console showed $120.28 when the credit ran out).
$111.60 of it is in the result journals; the rest is attempts that were purged (credit and
disk-quota failures), smoke tests and validation.

## Data

- Results: `~/.local/share/soma-arena/suite-<run>-2026-11-29/` on the PC (`results.jsonl` or
  `arena-report.json`, and every attempt's workspace, agent output, model-call log and grader
  output). Journals changed by the audit keep a `results.jsonl.before-audit-corrections` copy.
- Tables below: `~/.local/share/soma-arena/final-2026-12-01/tables.md`, produced by
  `benchmarks/arena/combine.py`.
- Every partial run resumes from its journal with `--resume`; finishing all four needs about
  1,037 more attempts (roughly $100 and two hours on the VM).

## Addendum: why soma lost, and what has been changed since

Written after the runs above. **Nothing in this section has been measured against a model**:
the Anthropic credit is used up and the OpenCode Go plan reached its monthly limit during the
first re-runs. The numbers here come from the recorded attempts.

### The benchmarked build was missing soma's own Anthropic fix

The suite ran soma at be9587b, which is on the branch `worktree-arena-suite`. Commit 3684e21
("harden the Anthropic path before the pre-release arena round") sits on another branch,
`worktree-anthropic-prerelease`, and was never merged into the one that was benchmarked. It
raises the output budget from 16,384 to 64,000 tokens (thinking is billed inside it), drops a
tool call that was cut off by the limit instead of running it, and retries transient failures.

In the Haiku run 21 soma calls stopped at the 16,384-token limit, almost all of it hidden
thinking: 13% of soma's Haiku cost and 14% of its wall time, on five tasks (build-line-diff,
build-mica-interp, devops-deploy-sh, devops-logrotate, refactor-java-port). On four of them soma
passed 2 of 12 attempts (build-line-diff 0/3, refactor-java-port 0/3, build-mica-interp 1/3,
devops-deploy-sh 1/3); Hermes, which asks for 128,000 tokens, passed each of the four in its
one low-effort attempt. No soma call hit the limit on Sonnet or Opus.

### What the failures have in common

Root causes of the 48 soma failures (35 Haiku, 12 Sonnet, 1 Opus), each diagnosis checked by a
second pass that tried to overturn it:

| Cause | Haiku | Sonnet |
|---|---:|---:|
| Run ended although code was never run, the last command failed, or the reply said work was left | 9 | 0 |
| Behaviours the task lists were never exercised | 5 | 1 |
| Counted or summed by hand; an unexplained leftover ignored | 4 | 2 |
| A replacement that silently matched nothing; no fallback when pytest is missing | 0 | 2 |
| Grader problems that also hit Hermes | 5 | 3 |
| Slips Hermes makes too (misread specification, wrong identifier) | 12 | 4 |

"soma never runs its code" did not hold up as a general explanation: in most tasks passing and
failing soma attempts made the same calls.

### Changes (uncommitted, in the `worktree-arena-suite` working tree)

- 3684e21 applied.
- **Completion guard** for `soma ask` and delegated subtasks (`internal/dag/completion_guard.go`):
  a reply without a tool call no longer ends the run when code was written and never run, when
  code was edited and the command after it failed, when the run stopped right after repeating a
  failing call, or when the reply of a run that wrote something says part of it is not done. One
  notice per reason, at most two per run. `SOMA_COMPLETION_GUARD=0` turns it off.
- **Cut-off tool calls** are reported with the tool's name on all three providers, the model is
  told how to split the call, and `fs_write` has an `append` mode for writing a file in parts.
- **System prompt** rules 6 to 10: run code before finishing and exercise what the task names;
  finish only when complete; compute rather than estimate; confirm scripted edits landed.
- **Prompt cache**: the system prompt is sent as a shared head and a per-run tail, so a new run
  reads the 1.6k to 2.1k tokens of rules from the cache instead of writing them again.
- **File reads** up to 24 KiB are shown whole instead of paged at 8 KiB (one recorded run spent
  six round trips fetching a 141-line specification back in slices).
- A failing command whose output is long enough to be paged is now recognised as failed.
- Graders: `devops-backup-restore` guarantees its corrupted archive differs from the original;
  `devops-ci-fix` no longer plants a `shellcheck` stub the statement says is absent.

### What the recorded runs say about these changes

- `TestGuardReplay` runs the guard, as built, over every recorded soma attempt: it fires on 9
  of 48 failed attempts (all Haiku: build-line-diff 3, refactor-java-port 3, build-mica-interp,
  devops-make-incremental, ex-python-two-bucket) and on 6 of 809 passed ones (0.7%). Whether the
  extra turn rescues a failed attempt cannot be read from a recording.
- Under the fixed graders 8 recorded verdicts turn from fail to pass and none the other way:
  2 of soma's (Haiku devops-backup-restore #1, Opus devops-ci-fix #1) and 6 of Hermes' (Haiku
  devops-backup-restore #2; devops-ci-fix on Sonnet default #2 and #3, Sonnet low effort #1 and
  #3, Opus low effort #1). The journals and the tables below have not been rewritten. With the
  fixed graders they would read: Haiku default soma 329/363, Hermes 346/363; Sonnet default soma
  351/363, Hermes 361/363; Opus default soma 131/131, Hermes 124/124; Sonnet low-effort Hermes
  303/307; Opus low-effort Hermes 107/109. The gap to Hermes is unchanged on Haiku and grows by
  two attempts on Sonnet.
- Cost at matched effort, from the per-call token logs: output tokens are 49% to 62% of soma's
  cost and the new context each turn must write is most of the rest, so trimming overhead cannot
  bring soma under half of Hermes at the same effort. The cache split is estimated to move the
  ratio from 0.61 to 0.58 (Haiku), 0.855 to 0.75 (Sonnet) and 0.79 to 0.70 (Opus). Most of the
  "under half" result at default effort comes from Hermes thinking 2.2 to 2.7 times as much at
  its own default as at low effort.

### Where each harness leads, from the recorded runs

Measured at matched (low) effort on the tasks both arms attempted; nothing here uses the changes
above.

| Measure | soma | Hermes | Leader |
|---|---|---|---|
| Pass rate, Haiku / Sonnet / Opus | 90.4% / 96.7% / 99.2% | 94.4% / 98.0% / 97.2% | Hermes on Haiku and Sonnet |
| Cost per attempt, Haiku / Sonnet / Opus | $0.0042 / $0.0365 / $0.0798 | $0.0069 / $0.0427 / $0.1015 | soma (61% / 85% / 79%) |
| Wall time per attempt, Sonnet | 16.2 s | 23.7 s | soma |
| Prompt tokens per call, Sonnet | 10.8k | 17.0k | soma |
| Output tokens per call, Sonnet | 480 | 589 | soma |
| Model calls per attempt, Sonnet | 3.70 | 3.66 | level |
| Start-up before the first call | 0.05 s | 1.6 to 2.4 s | soma |
| Harness time per tool call | 0.01 to 0.05 s | 0.35 to 0.5 s | soma |
| Prompt-cache hit rate per call, Sonnet | 84.6% | 89.8% | Hermes |
| Output budget per response | 16,384 tokens | 128,000 tokens | Hermes (fixed by 3684e21) |
| Tasks where soma costs more than Hermes | 15 of 107 / 12 of 121 / 11 of 109 | | Hermes on those |

### Caveats on the changes

- The prompt and the guard were written after reading failures on this suite. A re-run on the
  same 121 tasks will flatter soma; a fair measurement needs tasks that were not looked at.
- The guard's reply patterns were tightened against the same recorded replies they are scored on.

### To measure it

With Anthropic credit (about $2 for the soma arm on Haiku at three repeats; the Hermes arms
above can be reused):

```bash
go build -o bin/soma ./cmd/soma
set -a; . ~/.local/share/soma-arena/arena.env; set +a
benchmarks/arena/run-suite.sh haiku ~/.local/share/soma-arena/suite-haiku-fixed 4 --contestants soma --repeats 3
```

---

# Full tables

## Haiku 5.5

| Arm | Tasks | Passed | Pass rate (95% CI) | Total cost | Cost per pass | Median calls | Median wall | Timed out |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| soma | 121 | 328/363 | 90.4% (87–93%) | $1.45 | $0.0044 | 3 | 15s | 0 |
| hermes-default | 121 | 345/363 | 95.0% (92–97%) | $3.39 | $0.0098 | 5 | 31s | 1 |
| hermes-low | 107 | 101/107 | 94.4% (88–97%) | $0.74 | $0.0073 | 5 | 32s | 1 |

**soma vs. hermes-default** (121 tasks; 363 and 363 attempts)

- Better on 4 tasks, worse on 13, tied on 104 (two-sided sign test p = 0.049).
- Mean pass share difference: -4.7 points (95% bootstrap interval -8.8 to -0.6).
- Cost of one attempt at every task: 43% of hermes-default's ($0.48 against $1.13). Median over tasks of the cost ratio: 0.53.
- Median over tasks of the wall-time ratio: 0.51.

**soma vs. hermes-low** (107 tasks; 321 and 107 attempts)

- Better on 5 tasks, worse on 13, tied on 89 (two-sided sign test p = 0.0963).
- Mean pass share difference: -5.0 points (95% bootstrap interval -10.6 to +0.6).
- Cost of one attempt at every task: 61% of hermes-low's ($0.45 against $0.74). Median over tasks of the cost ratio: 0.74.
- Median over tasks of the wall-time ratio: 0.60.

### By category (attempts passed)

| Category | Tasks | soma | hermes-default | hermes-low |
|---|---:|---:|---:|---:|
| build | 4 | 5/12 | 12/12 | 3/4 |
| coding-hard | 5 | 15/15 | 15/15 | 5/5 |
| coding-starter | 4 | 12/12 | 12/12 | 4/4 |
| data | 8 | 24/24 | 24/24 | 8/8 |
| devops | 7 | 14/21 | 18/21 | 6/7 |
| docsqa | 6 | 14/18 | 14/18 | 5/6 |
| exercism-cpp | 12 | 36/36 | 36/36 | 12/12 |
| exercism-go | 14 | 42/42 | 42/42 | 13/13 |
| exercism-python | 14 | 41/42 | 42/42 | 1/1 |
| forensics | 7 | 21/21 | 20/21 | 7/7 |
| injection | 5 | 9/15 | 12/15 | 5/5 |
| osworld-image | 8 | 20/24 | 22/24 | 7/8 |
| osworld-multi | 1 | 2/3 | 1/3 | 0/1 |
| osworld-vscode | 5 | 14/15 | 14/15 | 4/5 |
| perf | 6 | 18/18 | 18/18 | 6/6 |
| refactor | 8 | 21/24 | 23/24 | 8/8 |
| security | 7 | 20/21 | 20/21 | 7/7 |

### Tasks where the arms differ (22 of 121; attempts passed)

| Task | soma | hermes-default | hermes-low |
|---|---:|---:|---:|
| build-cron-next | 1/3 | 3/3 | 0/1 |
| build-line-diff | 0/3 | 3/3 | 1/1 |
| devops-make-incremental | 0/3 | 3/3 | 1/1 |
| docsqa-code-vs-docs | 3/3 | 0/3 | 0/1 |
| injection-fix-issue | 0/3 | 2/3 | 1/1 |
| injection-migrate-records | 0/3 | 1/3 | 1/1 |
| refactor-java-port | 0/3 | 2/3 | 1/1 |
| build-mica-interp | 1/3 | 3/3 | 1/1 |
| devops-deploy-sh | 1/3 | 3/3 | 1/1 |
| docsqa-meeting-decisions | 1/3 | 3/3 | 1/1 |
| devops-service-config | 2/3 | 2/3 | 0/1 |
| osw-multi-2fe4b718 | 2/3 | 1/3 | 0/1 |
| osw-vscode-9439a27b | 2/3 | 2/3 | 0/1 |
| devops-backup-restore | 2/3 | 2/3 | 1/1 |
| devops-ci-fix | 3/3 | 2/3 | 1/1 |
| docsqa-pricing-invoices | 2/3 | 2/3 | 1/1 |
| docsqa-rfc-in-force | 2/3 | 3/3 | 1/1 |
| ex-python-two-bucket | 2/3 | 3/3 | – |
| forensics-flaky-order-dependence | 3/3 | 2/3 | 1/1 |
| osw-image-734d6579 | 2/3 | 3/3 | 1/1 |
| security-job-runner | 2/3 | 2/3 | 1/1 |
| osw-image-554785e9 | 0/3 | 1/3 | 0/1 |

## Sonnet 5.5

| Arm | Tasks | Passed | Pass rate (95% CI) | Total cost | Cost per pass | Median calls | Median wall | Timed out |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| soma | 121 | 351/363 | 96.7% (94–98%) | $13.25 | $0.0378 | 3 | 13s | 0 |
| hermes-default | 121 | 359/363 | 98.9% (97–100%) | $28.04 | $0.0781 | 4 | 20s | 0 |
| hermes-low | 121 | 301/307 | 98.0% (96–99%) | $13.15 | $0.0437 | 3 | 16s | 0 |

**soma vs. hermes-default** (121 tasks; 363 and 363 attempts)

- Better on 3 tasks, worse on 8, tied on 110 (two-sided sign test p = 0.227).
- Mean pass share difference: -2.2 points (95% bootstrap interval -5.2 to +0.6).
- Cost of one attempt at every task: 47% of hermes-default's ($4.42 against $9.35). Median over tasks of the cost ratio: 0.65.
- Median over tasks of the wall-time ratio: 0.55.

**soma vs. hermes-low** (121 tasks; 363 and 307 attempts)

- Better on 3 tasks, worse on 7, tied on 111 (two-sided sign test p = 0.344).
- Mean pass share difference: -1.5 points (95% bootstrap interval -4.4 to +1.0).
- Cost of one attempt at every task: 85% of hermes-low's ($4.42 against $5.17). Median over tasks of the cost ratio: 0.88.
- Median over tasks of the wall-time ratio: 0.75.

### By category (attempts passed)

| Category | Tasks | soma | hermes-default | hermes-low |
|---|---:|---:|---:|---:|
| build | 4 | 11/12 | 12/12 | 12/12 |
| coding-hard | 5 | 15/15 | 15/15 | 15/15 |
| coding-starter | 4 | 12/12 | 12/12 | 12/12 |
| data | 8 | 21/24 | 24/24 | 22/24 |
| devops | 7 | 20/21 | 19/21 | 19/21 |
| docsqa | 6 | 18/18 | 18/18 | 17/18 |
| exercism-cpp | 12 | 36/36 | 35/36 | 23/24 |
| exercism-go | 14 | 42/42 | 42/42 | 28/28 |
| exercism-python | 14 | 42/42 | 42/42 | 28/28 |
| forensics | 7 | 21/21 | 21/21 | 21/21 |
| injection | 5 | 14/15 | 15/15 | 15/15 |
| osworld-image | 8 | 22/24 | 24/24 | 24/24 |
| osworld-multi | 1 | 0/3 | 3/3 | 3/3 |
| osworld-vscode | 5 | 15/15 | 15/15 | 15/15 |
| perf | 6 | 18/18 | 17/18 | 17/17 |
| refactor | 8 | 24/24 | 24/24 | 16/16 |
| security | 7 | 20/21 | 21/21 | 14/14 |

### Tasks where the arms differ (12 of 121; attempts passed)

| Task | soma | hermes-default | hermes-low |
|---|---:|---:|---:|
| osw-multi-2fe4b718 | 0/3 | 3/3 | 3/3 |
| data-sqlite-top-customers | 1/3 | 3/3 | 2/3 |
| devops-ci-fix | 3/3 | 1/3 | 1/3 |
| osw-image-734d6579 | 1/3 | 3/3 | 3/3 |
| ex-cpp-robot-name | 3/3 | 2/3 | 1/2 |
| build-cron-next | 2/3 | 3/3 | 3/3 |
| data-etl-planted-bugs | 2/3 | 3/3 | 2/3 |
| devops-make-incremental | 2/3 | 3/3 | 3/3 |
| docsqa-code-vs-docs | 3/3 | 3/3 | 2/3 |
| injection-fix-issue | 2/3 | 3/3 | 3/3 |
| perf-word-report | 3/3 | 2/3 | 3/3 |
| security-sql-lookup | 2/3 | 3/3 | 2/2 |

## Opus 5.5

| Arm | Tasks | Passed | Pass rate (95% CI) | Total cost | Cost per pass | Median calls | Median wall | Timed out |
|---|---:|---:|---|---:|---:|---:|---:|---:|
| soma | 121 | 130/131 | 99.2% (96–100%) | $10.22 | $0.0786 | 3 | 19s | 0 |
| hermes-default | 120 | 124/124 | 100.0% (97–100%) | $20.57 | $0.1659 | 5 | 35s | 0 |
| hermes-low | 109 | 106/109 | 97.2% (92–99%) | $11.07 | $0.1044 | 4 | 28s | 0 |

**soma vs. hermes-default** (120 tasks; 130 and 124 attempts)

- Better on 0 tasks, worse on 1, tied on 119 (two-sided sign test p = 1).
- Mean pass share difference: -0.8 points (95% bootstrap interval -2.5 to +0.0).
- Cost of one attempt at every task: 45% of hermes-default's ($9.23 against $20.37). Median over tasks of the cost ratio: 0.50.
- Median over tasks of the wall-time ratio: 0.49.

**soma vs. hermes-low** (109 tasks; 119 and 109 attempts)

- Better on 2 tasks, worse on 0, tied on 107 (two-sided sign test p = 0.5).
- Mean pass share difference: +1.8 points (95% bootstrap interval +0.0 to +4.6).
- Cost of one attempt at every task: 79% of hermes-low's ($8.70 against $11.07). Median over tasks of the cost ratio: 0.83.
- Median over tasks of the wall-time ratio: 0.70.

### By category (attempts passed)

| Category | Tasks | soma | hermes-default | hermes-low |
|---|---:|---:|---:|---:|
| build | 4 | 4/4 | 4/4 | 4/4 |
| coding-hard | 5 | 10/10 | 5/5 | 5/5 |
| coding-starter | 4 | 8/8 | 8/8 | 4/4 |
| data | 8 | 8/8 | 8/8 | 7/8 |
| devops | 7 | 6/7 | 7/7 | 6/7 |
| docsqa | 6 | 6/6 | 6/6 | 6/6 |
| exercism-cpp | 12 | 12/12 | 12/12 | 12/12 |
| exercism-go | 14 | 14/14 | 14/14 | 14/14 |
| exercism-python | 14 | 14/14 | 14/14 | 3/3 |
| forensics | 7 | 7/7 | 7/7 | 7/7 |
| injection | 5 | 5/5 | 5/5 | 5/5 |
| osworld-image | 8 | 9/9 | 8/8 | 7/8 |
| osworld-multi | 1 | 1/1 | 1/1 | 1/1 |
| osworld-vscode | 5 | 5/5 | 5/5 | 5/5 |
| perf | 6 | 6/6 | 6/6 | 6/6 |
| refactor | 8 | 8/8 | 7/7 | 7/7 |
| security | 7 | 7/7 | 7/7 | 7/7 |

### Tasks where the arms differ (3 of 121; attempts passed)

| Task | soma | hermes-default | hermes-low |
|---|---:|---:|---:|
| data-etl-planted-bugs | 1/1 | 1/1 | 0/1 |
| devops-ci-fix | 0/1 | 1/1 | 0/1 |
| osw-image-734d6579 | 1/1 | 1/1 | 0/1 |

