package trial

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/dag"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/vmem"
	"github.com/ra1ncandy/soma/internal/workspace"
)

// scripted plays a fixed list of tool calls, then finishes.
type scripted struct {
	mu    sync.Mutex
	turn  int
	calls []dag.ToolCallSpec
}

func (p *scripted) Generate(_ context.Context, _ dag.GenerateRequest) (*dag.GenerateResponse, error) {
	p.mu.Lock()
	defer p.mu.Unlock()
	p.turn++
	if p.turn <= len(p.calls) {
		c := p.calls[p.turn-1]
		return &dag.GenerateResponse{ToolCall: &c, StateHash: fmt.Sprintf("t%d", p.turn)}, nil
	}
	return &dag.GenerateResponse{Done: true, FinalSummary: "done", StateHash: "done"}, nil
}

// shRunner runs a check with /bin/sh directly (the tests need no sandbox backend).
func shRunner(ctx context.Context, dir, command string, timeout time.Duration) (int, string, error) {
	ctx, cancel := context.WithTimeout(ctx, timeout)
	defer cancel()
	cmd := exec.CommandContext(ctx, "/bin/sh", "-c", command)
	cmd.Dir = dir
	out, err := cmd.CombinedOutput()
	var ee *exec.ExitError
	switch {
	case err == nil:
		return 0, string(out), nil
	case errors.As(err, &ee):
		return ee.ExitCode(), string(out), nil
	default:
		return 0, "", err
	}
}

func writeFile(t *testing.T, dir, rel, content string) {
	t.Helper()
	p := filepath.Join(dir, rel)
	if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(p, []byte(content), 0o644); err != nil {
		t.Fatal(err)
	}
}

func jsonArgs(t *testing.T, v map[string]any) string {
	t.Helper()
	raw, err := json.Marshal(v)
	if err != nil {
		t.Fatal(err)
	}
	return string(raw)
}

func TestBuildAndVerifyReplayTasks(t *testing.T) {
	if _, err := exec.LookPath("sh"); err != nil {
		t.Skip("needs /bin/sh")
	}
	ctx := context.Background()
	project := t.TempDir()
	writeFile(t, project, "script.sh", "if then\n") // a syntax error the run will fix
	writeFile(t, project, "other.sh", "echo fine\n")
	st, err := store.Open(filepath.Join(project, ".soma"))
	if err != nil {
		t.Fatalf("store.Open: %v", err)
	}
	defer func() { _ = st.Close() }()
	if err := st.UpsertAccount(ctx, store.Account{ID: "acc", Provider: "test", ModelID: "model-test", BillingMode: "subscription", MaxConcurrent: 2}); err != nil {
		t.Fatal(err)
	}
	run := func(goal string, calls []dag.ToolCallSpec) store.Branch {
		t.Helper()
		ex := dag.NewExecutor(st, &scripted{calls: calls}, dag.NewUnsandboxedToolRunner(vmem.NewManager(st)), compiler.WorkerProfile())
		_, brID, err := ex.StartRun(ctx, dag.RunRequest{WorkspacePath: project, GoalSpec: goal, AccountIDs: []string{"acc"}, WorkspaceStrategy: "copy_snapshot"})
		if err != nil {
			t.Fatal(err)
		}
		res, err := ex.ExecuteBranch(ctx, brID, 10)
		if err != nil || res.Status != dag.StatusCompleted {
			t.Fatalf("run: %+v %v", res, err)
		}
		br, err := st.GetBranch(ctx, brID)
		if err != nil {
			t.Fatal(err)
		}
		return br
	}

	const check = "sh -n script.sh && sh tests/test_script.sh"
	fixed := run("Fix the syntax error in script.sh and add a test", []dag.ToolCallSpec{
		{Name: "fs_write", ArgsJSON: jsonArgs(t, map[string]any{"path": "script.sh", "content": "echo ok\n"})},
		{Name: "fs_write", ArgsJSON: jsonArgs(t, map[string]any{"path": "tests/test_script.sh", "content": "sh script.sh | grep -q ok\n"})},
		{Name: "exec", ArgsJSON: jsonArgs(t, map[string]any{"command": check})},
	})
	// A run whose check passes before the change too: it edits notes and syntax-checks a file
	// that was never broken.
	weak := run("Add a note", []dag.ToolCallSpec{
		{Name: "fs_write", ArgsJSON: jsonArgs(t, map[string]any{"path": "NOTES.md", "content": "note\n"})},
		{Name: "exec", ArgsJSON: jsonArgs(t, map[string]any{"command": "sh -n other.sh"})},
	})
	// A run with no recognised check at all.
	run("Add another note", []dag.ToolCallSpec{
		{Name: "fs_write", ArgsJSON: jsonArgs(t, map[string]any{"path": "MORE.md", "content": "more\n"})},
	})

	// Nothing was accepted yet, and soma applying on its own is not acceptance.
	if err := workspace.RecordApplied(ctx, st, weak, store.OutcomeSourceAuto, weak.Status, workspace.MergeReport{}); err != nil {
		t.Fatal(err)
	}
	rep, err := Build(ctx, st, BuildOptions{})
	if err != nil {
		t.Fatalf("Build: %v", err)
	}
	if len(rep.Built) != 0 || rep.Skipped[SkipNotAccepted] != 3 {
		t.Fatalf("before any acceptance: built %d, skipped %v", len(rep.Built), rep.Skipped)
	}

	// The operator applies the fix in the dashboard.
	if err := workspace.RecordApplied(ctx, st, fixed, store.OutcomeSourceWeb, fixed.Status, workspace.MergeReport{}); err != nil {
		t.Fatal(err)
	}
	rep, err = Build(ctx, st, BuildOptions{})
	if err != nil {
		t.Fatalf("Build: %v", err)
	}
	if len(rep.Built) != 1 {
		t.Fatalf("built %d tasks, want 1 (skipped %v)", len(rep.Built), rep.Skipped)
	}
	task := rep.Built[0]
	if task.SourceBranchID != fixed.ID || task.CheckCommand != check || task.Acceptance != "applied:web" ||
		task.PinnedJSON != `["tests/test_script.sh"]` || task.Status != store.ReplayTaskUnverified || !strings.Contains(task.Goal, "syntax error") {
		t.Fatalf("unexpected task %+v", task)
	}
	if again, _ := Build(ctx, st, BuildOptions{}); len(again.Built) != 0 || again.Skipped[SkipExists] != 1 {
		t.Fatalf("a second build must add nothing: built %d, skipped %v", len(again.Built), again.Skipped)
	}

	got, bl, err := Verify(ctx, st, task.ID, shRunner, time.Minute)
	if err != nil {
		t.Fatalf("Verify: %v", err)
	}
	if got.Status != store.ReplayTaskReady || !bl.Discriminating || bl.BaseExit == 0 || bl.AcceptedExit != 0 || len(bl.MissingPinned) != 0 {
		t.Fatalf("task should be ready: status %s baseline %+v", got.Status, bl)
	}
	stored, _ := st.GetReplayTask(ctx, task.ID)
	if stored.Status != store.ReplayTaskReady || stored.VerifiedAt == 0 || !strings.Contains(stored.BaselineJSON, `"discriminating":true`) {
		t.Fatalf("verification not stored: %+v", stored)
	}
	if left, _ := os.ReadDir(filepath.Join(st.SomaDir(), "replay-tmp")); len(left) != 0 {
		t.Fatalf("Verify left %d temporary trees behind", len(left))
	}

	// Unreviewed runs are taken only on request, and a check that passes on the starting tree
	// is rejected when verified.
	rep, err = Build(ctx, st, BuildOptions{IncludeUnreviewed: true})
	if err != nil {
		t.Fatalf("Build: %v", err)
	}
	if len(rep.Built) != 1 || rep.Built[0].SourceBranchID != weak.ID || rep.Built[0].Acceptance != AcceptedUnreviewed || rep.Skipped[SkipNoCheck] != 1 {
		t.Fatalf("unreviewed build: built %+v, skipped %v", rep.Built, rep.Skipped)
	}
	got, bl, err = Verify(ctx, st, rep.Built[0].ID, shRunner, time.Minute)
	if err != nil {
		t.Fatalf("Verify: %v", err)
	}
	if got.Status != store.ReplayTaskRejected || bl.Discriminating || !strings.Contains(bl.Reason, "also passes on the starting tree") {
		t.Fatalf("weak task should be rejected: status %s baseline %+v", got.Status, bl)
	}

	// A runner that cannot start the command fails the verification instead of deciding it.
	broken := func(context.Context, string, string, time.Duration) (int, string, error) {
		return 0, "", errors.New("no sandbox backend")
	}
	if _, _, err := Verify(ctx, st, task.ID, broken, time.Minute); err == nil {
		t.Fatal("Verify must fail when the check cannot be run")
	}
	if after, _ := st.GetReplayTask(ctx, task.ID); after.Status != store.ReplayTaskReady {
		t.Fatalf("a failed verification changed the task's status to %s", after.Status)
	}
}

func TestIsTestFile(t *testing.T) {
	yes := []string{"tests/test_calc.py", "pkg/calc_test.go", "src/app.test.ts", "spec/models/user_spec.rb", "src/FooTest.java", "a/__tests__/x.js", "test_x.py", "Lib.Tests/FooTests.cs"}
	no := []string{"calc.py", "pkg/calc.go", "README.md", "contest.py", "src/latest.go", "attestation.go"}
	for _, p := range yes {
		if !IsTestFile(p) {
			t.Errorf("%q should be a test file", p)
		}
	}
	for _, p := range no {
		if IsTestFile(p) {
			t.Errorf("%q should not be a test file", p)
		}
	}
}
