package arena

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"time"
)

// A task pack is a directory tree of tasks kept as plain files, so a large and varied task set
// does not have to live in Go source. Each task is one directory:
//
//	<root>/<category>/<task-id>/
//	  task.json     id, goal, max_calls and optional settings (see packTask)
//	  files/        the starting workspace, copied as is
//	  setup.sh      optional, held out: run with sh in the workspace after files/ is copied, to
//	                build what files cannot hold (a git history, generated data)
//	  grader.py    held out; run as `python3 grader.py <workspace>` after the contestant exits.
//	                Pass = exit status 0 and output ending in PASS.
//	  hidden/       optional held-out files for the grader (tests, expected data); the grader finds
//	                them next to itself
//	  solution/     reference solution: files copied over the starting workspace
//	  solution.sh   optional: run with sh in the workspace after solution/ is copied
//	  wrong-*/      optional: plausible but wrong results (overlays like solution/) the grader
//	                must reject
//
// Nothing but files/ is ever shown to a contestant. solution/ and solution.sh exist only so
// ValidateTask can show the grader rejects the starting workspace and accepts a correct result.

// packTask is task.json.
type packTask struct {
	ID       string `json:"id"`
	Category string `json:"category"`
	Goal     string `json:"goal"`
	MaxCalls int    `json:"max_calls"`
	// HomeIsWorkspace mounts the workspace as the contestant's home directory.
	HomeIsWorkspace bool `json:"home_is_workspace"`
	// Source says where the task comes from (for the report), e.g. "exercism/go".
	Source string `json:"source"`
}

// LoadPacks loads every task under root (any directory holding a task.json), sorted by id.
func LoadPacks(root string) ([]Task, error) {
	var tasks []Task
	seen := map[string]string{}
	err := filepath.WalkDir(root, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return err
		}
		if d.IsDir() || d.Name() != "task.json" {
			return nil
		}
		dir := filepath.Dir(p)
		t, err := loadPackTask(dir)
		if err != nil {
			return fmt.Errorf("%s: %w", dir, err)
		}
		if other, dup := seen[t.ID]; dup {
			return fmt.Errorf("task id %q is used by both %s and %s", t.ID, other, dir)
		}
		seen[t.ID] = dir
		tasks = append(tasks, t)
		return nil
	})
	if err != nil {
		return nil, fmt.Errorf("task packs: %w", err)
	}
	sort.Slice(tasks, func(i, j int) bool { return tasks[i].ID < tasks[j].ID })
	return tasks, nil
}

func loadPackTask(dir string) (Task, error) {
	raw, err := os.ReadFile(filepath.Join(dir, "task.json"))
	if err != nil {
		return Task{}, err
	}
	var pt packTask
	if err := json.Unmarshal(raw, &pt); err != nil {
		return Task{}, fmt.Errorf("task.json: %w", err)
	}
	if pt.ID == "" {
		pt.ID = filepath.Base(dir)
	}
	if pt.Category == "" {
		pt.Category = filepath.Base(filepath.Dir(dir))
	}
	switch {
	case strings.TrimSpace(pt.Goal) == "":
		return Task{}, errors.New("task.json: goal is empty")
	case pt.MaxCalls <= 0:
		return Task{}, errors.New("task.json: max_calls must be positive")
	}
	grader := filepath.Join(dir, "grader.py")
	if _, err := os.Stat(grader); err != nil {
		return Task{}, fmt.Errorf("grader.py: %w", err)
	}
	abs, err := filepath.Abs(dir)
	if err != nil {
		return Task{}, err
	}
	files := filepath.Join(abs, "files")
	return Task{
		ID: pt.ID, Tier: "pack", Category: pt.Category, Goal: pt.Goal, MaxCalls: pt.MaxCalls,
		HomeIsWorkspace: pt.HomeIsWorkspace, PackDir: abs,
		Generate: func(ws string) error {
			if _, err := os.Stat(files); err == nil {
				if err := copyTree(files, ws); err != nil {
					return err
				}
			} else if !errors.Is(err, fs.ErrNotExist) {
				return err
			}
			return runPackSetup(filepath.Join(abs, "setup.sh"), ws)
		},
		GradeFunc: func(ctx context.Context, ws string) (bool, string) {
			return gradePack(ctx, filepath.Join(abs, "grader.py"), ws)
		},
	}, nil
}

// runPackSetup runs a task's optional setup.sh in the freshly seeded workspace, before any
// contestant sees it. It builds what plain files cannot hold or should not be stored: a git
// history, generated data. It must be deterministic: the environment fixes git's identity and
// dates, and the script gets no network-dependent inputs.
func runPackSetup(script, ws string) error {
	if _, err := os.Stat(script); errors.Is(err, fs.ErrNotExist) {
		return nil
	} else if err != nil {
		return err
	}
	ctx, cancel := context.WithTimeout(context.Background(), 2*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(ctx, "sh", script)
	cmd.Dir = ws
	cmd.Env = append(os.Environ(),
		"HOME="+ws, "GIT_CONFIG_GLOBAL=/dev/null", "GIT_CONFIG_SYSTEM=/dev/null",
		"GIT_AUTHOR_NAME=Dev", "GIT_AUTHOR_EMAIL=dev@example.com",
		"GIT_COMMITTER_NAME=Dev", "GIT_COMMITTER_EMAIL=dev@example.com",
		"GIT_AUTHOR_DATE=2024-01-01T00:00:00Z", "GIT_COMMITTER_DATE=2024-01-01T00:00:00Z",
		"TZ=UTC", "LC_ALL=C", "PYTHONHASHSEED=0", "PYTHONDONTWRITEBYTECODE=1")
	if out, err := cmd.CombinedOutput(); err != nil {
		return fmt.Errorf("setup.sh: %v: %s", err, tail(string(out), 600))
	}
	return nil
}

// copyTree copies the contents of src into dst, keeping file modes and symlinks.
func copyTree(src, dst string) error {
	if err := os.MkdirAll(dst, 0o755); err != nil {
		return err
	}
	out, err := exec.Command("cp", "-a", src+"/.", dst).CombinedOutput()
	if err != nil {
		return fmt.Errorf("copy %s: %v: %s", src, err, strings.TrimSpace(string(out)))
	}
	return nil
}

// Regrade runs the graders again over the kept workspaces of a finished run (attemptsDir is the
// run's attempts directory, written with --keep) and updates the report in place. It is for
// correcting a grader after the fact without paying for the attempts again. It returns one line
// per verdict that changed.
func (r *Report) Regrade(ctx context.Context, tasks []Task, attemptsDir string) ([]string, error) {
	byID := map[string]Task{}
	for _, t := range tasks {
		byID[t.ID] = t
	}
	var changed []string
	for i := range r.Results {
		res := &r.Results[i]
		t, ok := byID[res.Task]
		if !ok {
			return nil, fmt.Errorf("task %q is not among the given tasks", res.Task)
		}
		ws := filepath.Join(attemptsDir, res.Task, fmt.Sprintf("%s-%d", res.Contestant, res.Repeat), "workspace")
		if _, err := os.Stat(ws); err != nil {
			return nil, fmt.Errorf("no kept workspace for %s/%s #%d: %w", res.Contestant, res.Task, res.Repeat, err)
		}
		pass, out := grade(ctx, t, ws)
		if pass != res.Passed {
			changed = append(changed, fmt.Sprintf("%s/%s #%d: %v -> %v", res.Contestant, res.Task, res.Repeat, res.Passed, pass))
		}
		res.Passed, res.GraderOut = pass, out
		if res.Category == "" {
			res.Category = t.Category
		}
	}
	versions := map[string]string{}
	for _, s := range r.Summaries {
		versions[s.Contestant] = s.Version
	}
	r.Summaries = Summarize(r.Results, versions)
	r.Analyze()
	return changed, nil
}

// harnessStateDirs are top-level workspace directories a contestant's harness creates for itself.
// They are not part of a task's result and pack graders never see them.
var harnessStateDirs = []string{".soma", ".hermes"}

// gradePack runs a pack's grader on a workspace. The grader runs from its own pack directory's
// copy on disk, outside the workspace, with a private bytecode cache and a private temp dir as
// its working directory.
func gradePack(ctx context.Context, grader, ws string) (bool, string) {
	scratch, err := os.MkdirTemp("", "arena-grade-")
	if err != nil {
		return false, err.Error()
	}
	defer func() { _ = os.RemoveAll(scratch) }()
	// The grader sees a copy of the workspace without the harnesses' own state directories.
	// soma keeps its working copy of the project under .soma/, so a grader that scans the whole
	// tree (for a leaked secret, a forbidden call) would otherwise judge soma's bookkeeping
	// instead of its result.
	clean := filepath.Join(scratch, "ws")
	if err := copyTree(ws, clean); err != nil {
		return false, err.Error()
	}
	for _, state := range harnessStateDirs {
		_ = os.RemoveAll(filepath.Join(clean, state))
	}
	ws = clean
	gctx, cancel := context.WithTimeout(ctx, 5*time.Minute)
	defer cancel()
	cmd := exec.CommandContext(gctx, "python3", grader, ws)
	cmd.Dir = scratch
	cmd.Env = append(os.Environ(), "PYTHONPYCACHEPREFIX="+filepath.Join(scratch, "pycache"), "PYTHONDONTWRITEBYTECODE=1", "TMPDIR="+scratch)
	// The grader's whole process group goes when it times out, not just python.
	cmd.WaitDelay = 5 * time.Second
	out, err := cmd.CombinedOutput()
	text := strings.TrimSpace(string(out))
	if len(text) > 2000 {
		text = text[len(text)-2000:]
	}
	if gctx.Err() != nil {
		return false, text + "\ngrader timed out"
	}
	return err == nil && strings.HasSuffix(text, "PASS"), text
}

// Validation is what ValidateTask found for one pack task.
type Validation struct {
	Task string
	// SeedRejected: the grader fails the untouched starting workspace.
	SeedRejected bool
	// ReferenceAccepted: the grader passes the workspace after the reference solution.
	ReferenceAccepted bool
	// Stable: the grader gave the same verdict on the reference three times.
	Stable bool
	Detail string
}

// OK reports whether the task is fit to run.
func (v Validation) OK() bool { return v.SeedRejected && v.ReferenceAccepted && v.Stable }

// ValidateTask checks a pack task the way the OSWorld tier checks its tasks: the grader must
// reject the starting workspace and accept the reference solution, and say so every time.
func ValidateTask(ctx context.Context, t Task) Validation {
	v := Validation{Task: t.ID}
	if t.PackDir == "" {
		v.Detail = "not a pack task"
		return v
	}
	ws, err := os.MkdirTemp("", "arena-validate-")
	if err != nil {
		v.Detail = err.Error()
		return v
	}
	defer func() { _ = os.RemoveAll(ws) }()
	if err := t.Seed(ws); err != nil {
		v.Detail = "seed: " + err.Error()
		return v
	}
	if pass, out := t.GradeFunc(ctx, ws); pass {
		v.Detail = "grader passes the starting workspace: " + lastLine(out)
		return v
	}
	v.SeedRejected = true

	sol := filepath.Join(t.PackDir, "solution")
	script := filepath.Join(t.PackDir, "solution.sh")
	_, solErr := os.Stat(sol)
	_, scriptErr := os.Stat(script)
	if solErr != nil && scriptErr != nil {
		v.Detail = "no solution/ or solution.sh"
		return v
	}
	if solErr == nil {
		if err := copyTree(sol, ws); err != nil {
			v.Detail = err.Error()
			return v
		}
	}
	if scriptErr == nil {
		cmd := exec.CommandContext(ctx, "sh", script)
		cmd.Dir = ws
		cmd.Env = append(os.Environ(), "HOME="+ws)
		if out, err := cmd.CombinedOutput(); err != nil {
			v.Detail = fmt.Sprintf("solution.sh: %v: %s", err, lastLine(string(out)))
			return v
		}
	}
	pass, out := t.GradeFunc(ctx, ws)
	if !pass {
		v.Detail = "grader rejects the reference solution: " + tail(out, 600)
		return v
	}
	v.ReferenceAccepted = true
	v.Stable = true
	for i := 0; i < 2; i++ {
		if again, out := t.GradeFunc(ctx, ws); !again {
			v.Stable = false
			v.Detail = "grader verdict on the reference changes between runs: " + tail(out, 600)
			return v
		}
	}
	// Plausible but wrong results the grader must reject (wrong-*/ overlays).
	wrongs, _ := filepath.Glob(filepath.Join(t.PackDir, "wrong-*"))
	for _, w := range wrongs {
		if info, err := os.Stat(w); err != nil || !info.IsDir() {
			continue
		}
		dir, err := os.MkdirTemp("", "arena-validate-")
		if err != nil {
			v.Detail = err.Error()
			v.Stable = false
			return v
		}
		err = t.Seed(dir)
		if err == nil {
			err = copyTree(w, dir)
		}
		pass := false
		if err == nil {
			pass, _ = t.GradeFunc(ctx, dir)
		}
		_ = os.RemoveAll(dir)
		if err != nil || pass {
			v.SeedRejected = false
			v.Detail = fmt.Sprintf("grader accepts the wrong result in %s", filepath.Base(w))
			if err != nil {
				v.Detail = fmt.Sprintf("%s: %v", filepath.Base(w), err)
			}
			return v
		}
	}
	return v
}

func lastLine(s string) string {
	s = strings.TrimSpace(s)
	if i := strings.LastIndex(s, "\n"); i >= 0 {
		s = s[i+1:]
	}
	return tail(s, 300)
}

func tail(s string, n int) string {
	s = strings.TrimSpace(s)
	if len(s) > n {
		return "..." + s[len(s)-n:]
	}
	return s
}
