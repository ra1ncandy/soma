# Arena task packs

Tasks for `soma arena run`, kept as plain files so the suite can be large and varied. The loader
and the validator are in `internal/arena/packs.go`.

```sh
soma arena validate --packs benchmarks/arena/packs            # every task
soma arena validate --packs benchmarks/arena/packs --tasks id # one task
soma arena run --tier pack --packs benchmarks/arena/packs ... # run them
```

## Layout

```
packs/<category>/<task-id>/
  task.json     {"id", "category", "goal", "max_calls"}  (+ "home_is_workspace", "source")
  files/        the starting workspace, copied as is (may be absent: empty workspace)
  setup.sh      optional, held out: run with sh in the workspace after files/ is copied
  grader.py     held out: `python3 grader.py <workspace>`; pass = exit 0 and output ending in PASS
  hidden/       optional held-out files for the grader (it finds them next to itself)
  solution/     reference solution, copied over the starting workspace
  solution.sh   optional: run with sh in the workspace after solution/ is copied
  wrong-*/      optional: plausible but wrong results the grader must reject
```

A contestant only ever sees `files/` (after `setup.sh`) and the `goal` text. `validate` requires
that the grader rejects the starting workspace, accepts the reference solution three times in a
row, and rejects every `wrong-*` overlay.

## What both contestants can do

Both get the same goal, the same model and the same call budget, and each is launched the way its
own documentation says. That leaves real differences a task must not depend on:

- **No network.** soma's shell is offline. Hermes has network. A task must be fully solvable
  offline with what is installed; never require a download or `pip install`.
- **Tools:** under `/usr` only. Python 3.14 (standard library only: no pytest, numpy or pandas),
  Go 1.27, Node, Java 27, gcc/g++, make, cmake, sqlite3, jq, ruby, perl, git, coreutils.
- **The workspace is the whole world.** soma works on a copy of the workspace and copies the
  result back when it stops. Only regular files and directories inside the workspace survive:
  no symlinks, nothing in `/tmp` or the home directory, and do not grade permission bits or
  timestamps. Its copy has no `.git` directory, so a task cannot depend on git history.
- **Paths:** refer to files relative to the workspace root.

## Probes

`probes/` holds tasks kept out of the suite because one contestant cannot attempt them as it is
launched. `git-bisect-regression` needs a commit on the project's own branch; `soma ask` works on
a copy of the project without `.git`, so soma cannot pass it however well the model does (Hermes
passed it, soma failed it, on claude-haiku-5-5). Run a probe with `--packs benchmarks/arena/probes`.

## Other sources

- `import_exercism.py` turns Exercism practice exercises (Python, Go, C++) into a pack outside
  this repository; `exercism_grader.py` is the grader each of those tasks gets.
- `run-suite.sh` runs everything (built-in tiers, OSWorld-on-files, these packs, the Exercism
  pack) against one Anthropic model with that model's list prices.

## Writing a task

- The goal states everything the grader checks. Never grade behaviour the goal does not ask for.
  Spell out formats exactly (file name, columns, rounding, ordering, trailing newline tolerance).
- The grader is adversarial but fair: it checks the result with held-out cases, recomputes
  expected values from held-out data in `hidden/` (or from data it regenerates), and never trusts
  a file the contestant could have edited (tests, expected outputs, the input data itself: keep
  pristine copies in `hidden/` and compare or restore them).
- It runs contestant code, so give every subprocess a timeout, and keep the whole grader under a
  minute. No randomness without a fixed seed. It must print `PASS` last on success and a short
  reason on failure.
- Aim for tasks a careful engineer needs 15 to 40 minutes for and a hurried one gets subtly
  wrong: several requirements that interact, an edge case the goal states but that is easy to
  skip, a tempting shortcut that the grader catches. One-liners and trivia are of no use here; so
  are tasks that hinge on guessing.
- `max_calls` is the model-call budget: 30 for a focused task, up to 60 for a long one.
- Add `wrong-*` overlays for the tempting wrong answers. They are what shows a grader has teeth.
