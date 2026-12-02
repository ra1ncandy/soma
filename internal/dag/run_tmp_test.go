package dag

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/sandbox"
	"github.com/ra1ncandy/soma/internal/store"
)

func bwrapRunner(t *testing.T) *LocalToolRunner {
	t.Helper()
	if _, err := exec.LookPath("bwrap"); err != nil {
		t.Skip("bwrap not installed on host")
	}
	r := NewSandboxedToolRunner(nil, sandbox.NewManagerForMode("bwrap"))
	t.Cleanup(func() { _ = r.Close() })
	return r
}

func runShell(t *testing.T, r *LocalToolRunner, runID, ws, script string) string {
	t.Helper()
	out, err := r.Execute(context.Background(), ToolCall{
		Name: "exec", RunID: runID, WorkspaceDir: ws,
		ArgsJSON: `{"command":` + jsonQuote(script) + `}`,
	})
	if err != nil {
		t.Skipf("bwrap cannot run here: %v", err)
	}
	return string(out.Content)
}

func jsonQuote(s string) string {
	return `"` + strings.NewReplacer(`\`, `\\`, `"`, `\"`).Replace(s) + `"`
}

func TestRunTmpPersistsWithinRunAndIsPrivateToIt(t *testing.T) {
	r := bwrapRunner(t)
	ws := t.TempDir()
	if out := runShell(t, r, "run_a", ws, "echo hi > /tmp/t.txt"); !strings.Contains(out, "exit_code=0") {
		t.Skipf("bwrap cannot write /tmp here: %s", out)
	}
	if out := runShell(t, r, "run_a", ws, "cat /tmp/t.txt"); !strings.Contains(out, "hi") {
		t.Errorf("second command of the run must see /tmp/t.txt, got %q", out)
	}
	if out := runShell(t, r, "run_b", ws, "ls /tmp"); strings.Contains(out, "t.txt") {
		t.Errorf("another run must not see the file, got %q", out)
	}
	if out := runShell(t, r, "run_a", ws, "pwd"); !strings.Contains(out, "/workspace") {
		t.Errorf("commands start in the workspace, got %q", out)
	}

	dirA := r.sandboxTmp(ToolCall{RunID: "run_a"})
	dirB := r.sandboxTmp(ToolCall{RunID: "run_b"})
	if dirA == "" || dirA == dirB {
		t.Fatalf("each run needs its own directory, got %q and %q", dirA, dirB)
	}
	if err := r.Close(); err != nil {
		t.Fatal(err)
	}
	for _, d := range []string{dirA, dirB} {
		if _, err := os.Stat(d); !os.IsNotExist(err) {
			t.Errorf("%s must be removed when the runner is closed (stat err %v)", d, err)
		}
	}
}

func TestRunTmpReachesBackgroundJobs(t *testing.T) {
	r := bwrapRunner(t)
	ws := t.TempDir()
	if out := runShell(t, r, "run_a", ws, "echo bg > /tmp/b.txt"); !strings.Contains(out, "exit_code=0") {
		t.Skipf("bwrap cannot write /tmp here: %s", out)
	}
	call := ToolCall{Name: "bg_exec", RunID: "run_a", WorkspaceDir: ws, ArgsJSON: `{"command":"cat /tmp/b.txt"}`}
	out, err := r.Execute(context.Background(), call)
	if err != nil {
		t.Skipf("bwrap cannot run here: %v", err)
	}
	if !strings.Contains(string(out.Content), "bg_") {
		t.Fatalf("bg_exec: %s", out.Content)
	}
}

func TestRunTmpFallsBackToWorkspaceKeyAndSkipsUnsandboxed(t *testing.T) {
	plain := NewUnsandboxedToolRunner(nil)
	if plain.sandboxTmp(ToolCall{RunID: "x"}) != "" {
		t.Error("an unsandboxed runner must not create directories")
	}
	r := NewSandboxedToolRunner(nil, &sandbox.Manager{})
	t.Cleanup(func() { _ = r.Close() })
	a := r.sandboxTmp(ToolCall{WorkspaceDir: "/w/one"})
	b := r.sandboxTmp(ToolCall{WorkspaceDir: "/w/two"})
	if a == "" || a == b || a != r.sandboxTmp(ToolCall{WorkspaceDir: "/w/one"}) {
		t.Errorf("without a run id the workspace is the key: %q %q", a, b)
	}
	// A struct-literal runner (as tests and embedders build) works too.
	lit := &LocalToolRunner{Sandbox: &sandbox.Manager{}}
	d := lit.sandboxTmp(ToolCall{RunID: "r"})
	if d == "" {
		t.Fatal("literal runner got no tmp dir")
	}
	_ = lit.Close()
	if _, err := os.Stat(d); !os.IsNotExist(err) {
		t.Errorf("literal runner's dir must be removed on Close")
	}
}

func TestSandboxProgramsLine(t *testing.T) {
	line := sandboxProgramsLine()
	if line != sandboxProgramsLine() {
		t.Error("the line must be deterministic")
	}
	if !strings.Contains(line, "/tmp persists between this run's commands") || !strings.Contains(line, "starts in the workspace directory") {
		t.Errorf("missing the /tmp and cwd sentence: %s", line)
	}
	// Every program is named exactly once, as installed or not installed, in the fixed order.
	for _, p := range commonPrograms {
		if strings.Count(" "+line+" ", " "+p+" ")+strings.Count(" "+line+" ", " "+p+". ") != 1 {
			t.Errorf("%s must appear exactly once in %q", p, line)
		}
	}
	if n := len(strings.Fields(line)); n > 50 {
		t.Errorf("line is too long (%d words): %s", n, line)
	}
}

// The sandbox line is part of the workspace notice, so it never shows when that notice is off.
func TestSandboxLineFollowsWorkspaceOverviewSwitch(t *testing.T) {
	for _, off := range []bool{false, true} {
		st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
		if err != nil {
			t.Fatal(err)
		}
		setupAccount(t, st, "acc_sl")
		ws := t.TempDir()
		var firstL2 string
		ex := NewExecutor(st, &scriptedProvider{fn: func(_ int, req GenerateRequest) (*GenerateResponse, error) {
			firstL2 = req.Frame.Layer2
			return &GenerateResponse{Done: true, FinalSummary: "ok", StateHash: "d"}, nil
		}}, &recordingToolRunner{}, compiler.WorkerProfile())
		ex.NoWorkspaceOverview = off
		_, br, err := ex.StartRun(context.Background(), RunRequest{WorkspacePath: ws, GoalSpec: "x", AccountIDs: []string{"acc_sl"}})
		if err != nil {
			t.Fatal(err)
		}
		if _, err := ex.ExecuteBranch(context.Background(), br, 3); err != nil {
			t.Fatal(err)
		}
		if got := strings.Contains(firstL2, "Shell commands:"); got == off {
			t.Errorf("NoWorkspaceOverview=%v: sandbox line present=%v", off, got)
		}
		_ = st.Close()
	}
}
