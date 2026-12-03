package crashlog

import (
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// TestHelperProcess is the child: it is only active when SOMA_CRASHLOG_HELPER is set.
func TestHelperProcess(t *testing.T) {
	mode := os.Getenv("SOMA_CRASHLOG_HELPER")
	if mode == "" {
		t.Skip("helper only")
	}
	cleanup := Install(os.Getenv("SOMA_CRASHLOG_DIR"), "vTEST", "web")
	if mode == "ok" {
		cleanup()
		return
	}
	done := make(chan struct{})
	go func() {
		panic("boom in goroutine")
	}()
	<-done
}

func runHelper(t *testing.T, mode, dir string, args ...string) {
	t.Helper()
	cmd := exec.Command(os.Args[0], append([]string{"-test.run=^TestHelperProcess$"}, args...)...)
	cmd.Env = append(os.Environ(), "SOMA_CRASHLOG_HELPER="+mode, "SOMA_CRASHLOG_DIR="+dir, "SOMA_SECRET_ENV=hunter2-env")
	_ = cmd.Run()
}

func TestGoroutinePanicLeavesReport(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "crashes")
	// Secret-looking arguments must never reach the report.
	runHelper(t, "panic", dir, "run", "--goal=super-secret-goal-text")

	reps := List(dir, time.Now().Add(-time.Hour))
	if len(reps) != 1 {
		t.Fatalf("want 1 report, got %d", len(reps))
	}
	b, err := os.ReadFile(reps[0].Path)
	if err != nil {
		t.Fatal(err)
	}
	s := string(b)
	for _, want := range []string{"soma: vTEST", "go: go", "platform: ", "command: web", "boom in goroutine", "goroutine "} {
		if !strings.Contains(s, want) {
			t.Errorf("report missing %q:\n%s", want, s)
		}
	}
	for _, secret := range []string{"super-secret-goal-text", "hunter2-env", "--goal"} {
		if strings.Contains(s, secret) {
			t.Errorf("report leaks %q", secret)
		}
	}
	if fi, _ := os.Stat(reps[0].Path); fi.Mode().Perm() != 0o600 {
		t.Errorf("report mode %v, want 0600", fi.Mode().Perm())
	}
	if p, ok := NoticeNewest(dir); !ok || p != reps[0].Path {
		t.Errorf("first notice = %q,%v", p, ok)
	}
	if _, ok := NoticeNewest(dir); ok {
		t.Error("second notice should be suppressed")
	}
}

func TestNormalExitLeavesNothing(t *testing.T) {
	dir := filepath.Join(t.TempDir(), "crashes")
	runHelper(t, "ok", dir)
	ents, err := os.ReadDir(dir)
	if err != nil {
		t.Fatal(err)
	}
	if len(ents) != 0 {
		t.Fatalf("normal exit left %d file(s)", len(ents))
	}
}

func TestPruneKeepsNewest(t *testing.T) {
	dir := t.TempDir()
	base := time.Now().Add(-time.Hour)
	for i := 0; i < 30; i++ {
		p := filepath.Join(dir, fmt.Sprintf("r%02d.log", i))
		if err := os.WriteFile(p, []byte("h\n"+headerEnd+"panic: x\n"), 0o600); err != nil {
			t.Fatal(err)
		}
		mt := base.Add(time.Duration(i) * time.Minute)
		_ = os.Chtimes(p, mt, mt)
	}
	// A header-only leftover older than a week goes too.
	old := filepath.Join(dir, "old.log")
	_ = os.WriteFile(old, []byte("h\n"+headerEnd), 0o600)
	ot := time.Now().Add(-10 * 24 * time.Hour)
	_ = os.Chtimes(old, ot, ot)

	cleanup := Install(dir, "vTEST", "x")
	defer cleanup()
	ents, _ := os.ReadDir(dir)
	n := 0
	for _, e := range ents {
		if strings.HasSuffix(e.Name(), ".log") {
			n++
		}
	}
	// 19 kept old reports + this process's own file.
	if n != KeepReports {
		t.Fatalf("have %d reports, want %d", n, KeepReports)
	}
	if _, err := os.Stat(filepath.Join(dir, "r29.log")); err != nil {
		t.Error("newest report was pruned")
	}
	if _, err := os.Stat(filepath.Join(dir, "r00.log")); err == nil {
		t.Error("oldest report was kept")
	}
}

func TestSanitize(t *testing.T) {
	if got := sanitize("a\nb\x00é"); strings.ContainsAny(got, "\n\x00é") {
		t.Errorf("sanitize left unsafe chars: %q", got)
	}
}
