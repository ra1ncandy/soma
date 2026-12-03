package cli

import (
	"bytes"
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/json"
	"errors"
	"io/fs"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/ra1ncandy/soma/internal/store"
)

func withSandbox(t *testing.T, ok bool) {
	t.Helper()
	old := doctorSandboxProbe
	doctorSandboxProbe = func() (string, bool) { return "test-sandbox", ok }
	t.Cleanup(func() { doctorSandboxProbe = old })
}

// healthyProject creates a project dir whose .soma has a database with one account and one run.
func healthyProject(t *testing.T) string {
	t.Helper()
	t.Setenv("SOMA_AUTO_BACKUP", "")
	dir := t.TempDir()
	st, err := store.Open(filepath.Join(dir, ".soma"))
	if err != nil {
		t.Fatal(err)
	}
	ctx := context.Background()
	if err := st.UpsertAccount(ctx, store.Account{ID: "main", Provider: "openai", ModelID: "m", BillingMode: "metered", DailyBudgetUSD: 10}); err != nil {
		t.Fatal(err)
	}
	if err := st.CreateRun(ctx, store.Run{ID: "run_1", Title: "t", WorkspacePath: dir, GoalSpec: "g"}); err != nil {
		t.Fatal(err)
	}
	if err := st.CreateBranch(ctx, store.Branch{ID: "b_1", RunID: "run_1", Label: "main"}); err != nil {
		t.Fatal(err)
	}
	if err := st.Close(); err != nil {
		t.Fatal(err)
	}
	return dir
}

func runCLI(t *testing.T, args ...string) (string, error) {
	t.Helper()
	cmd := NewRootCmd()
	var out bytes.Buffer
	cmd.SetOut(&out)
	cmd.SetErr(&out)
	cmd.SetIn(strings.NewReader(""))
	cmd.SetArgs(args)
	err := cmd.Execute()
	return out.String(), err
}

func snapshotTree(t *testing.T, root string) map[string]string {
	t.Helper()
	snap := map[string]string{}
	_ = filepath.WalkDir(root, func(p string, d fs.DirEntry, err error) error {
		if err != nil {
			return nil
		}
		rel, _ := filepath.Rel(root, p)
		if d.IsDir() {
			snap[rel] = "dir"
			return nil
		}
		b, _ := os.ReadFile(p)
		sum := sha256.Sum256(b)
		snap[rel] = string(sum[:])
		return nil
	})
	return snap
}

func TestDoctorHealthyProjectExitsZeroAndChangesNothing(t *testing.T) {
	withSandbox(t, true)
	dir := healthyProject(t)
	before := snapshotTree(t, dir)

	out, err := runCLI(t, "doctor", "--dir", dir, "--deep")
	if err != nil {
		t.Fatalf("doctor on a healthy project returned %v\n%s", err, out)
	}
	if strings.Contains(out, " fail ") {
		t.Fatalf("unexpected failure:\n%s", out)
	}
	for _, want := range []string{"database", "schema", "blobs", "sandbox", "accounts", "branches", "workspaces", "backups"} {
		if !strings.Contains(out, want) {
			t.Errorf("report is missing the %q check:\n%s", want, out)
		}
	}
	// A project with no backup gets a warning that names the fixing command, but still exits 0.
	if !strings.Contains(out, "soma backup create") {
		t.Errorf("expected a backup warning naming `soma backup create`:\n%s", out)
	}
	after := snapshotTree(t, dir)
	var keys []string
	for k := range after {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	for _, k := range keys {
		if before[k] != after[k] {
			t.Errorf("doctor changed or created %s", k)
		}
	}
	if len(before) != len(after) {
		t.Errorf("doctor changed the file set: before %d entries, after %d", len(before), len(after))
	}
}

func TestDoctorExitsNonZeroWhenACheckFails(t *testing.T) {
	withSandbox(t, true)
	dir := healthyProject(t)
	db := filepath.Join(dir, ".soma", "project.db")
	f, err := os.OpenFile(db, os.O_WRONLY, 0)
	if err != nil {
		t.Fatal(err)
	}
	_, _ = f.WriteAt([]byte("not a sqlite file, not even close............."), 0)
	_ = f.Close()

	out, err := runCLI(t, "doctor", "--dir", dir)
	if !errors.Is(err, errCheckFailed) {
		t.Fatalf("expected errCheckFailed for a corrupt database, got %v\n%s", err, out)
	}
	if !strings.Contains(out, "fail") || !strings.Contains(out, "project.db is damaged") {
		t.Fatalf("corruption not reported plainly:\n%s", out)
	}
	if strings.Contains(out, "goroutine") || strings.Contains(out, ".go:") {
		t.Fatalf("report looks like a stack trace:\n%s", out)
	}

	// Sandbox failure alone also fails the run.
	good := healthyProject(t)
	withSandbox(t, false)
	out, err = runCLI(t, "doctor", "--dir", good, "--json")
	if !errors.Is(err, errCheckFailed) {
		t.Fatalf("missing sandbox should fail doctor, got %v", err)
	}
	var rep doctorReport
	if jErr := json.Unmarshal([]byte(out), &rep); jErr != nil {
		t.Fatalf("--json output is not JSON: %v\n%s", jErr, out)
	}
	if rep.OK {
		t.Fatal("report says OK despite a failed check")
	}
}

func TestDoctorReportsOrphanWorkspacesAndStuckBranchesWithoutTouchingThem(t *testing.T) {
	withSandbox(t, true)
	dir := healthyProject(t)
	orphan := filepath.Join(dir, ".soma", "workspaces", "b_gone")
	if err := os.MkdirAll(orphan, 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(orphan, "file.txt"), []byte("keep me"), 0o644); err != nil {
		t.Fatal(err)
	}
	// Make b_1 look stuck: running, last updated two hours ago.
	st, err := store.Open(filepath.Join(dir, ".soma"))
	if err != nil {
		t.Fatal(err)
	}
	if err := st.UpdateBranchStatus(context.Background(), "b_1", "running", "", 0); err != nil {
		t.Fatal(err)
	}
	_ = st.Close()
	rawDB := filepath.Join(dir, ".soma", "project.db")
	if err := setBranchUpdatedAt(t, rawDB, "b_1", time.Now().Add(-2*time.Hour).Unix()); err != nil {
		t.Fatal(err)
	}

	out, err := runCLI(t, "doctor", "--dir", dir)
	if err != nil {
		t.Fatalf("warnings must not fail doctor: %v\n%s", err, out)
	}
	if !strings.Contains(out, "belong to no branch") || !strings.Contains(out, "b_gone") {
		t.Errorf("orphan workspace not reported:\n%s", out)
	}
	if !strings.Contains(out, "soma resume b_1") {
		t.Errorf("stuck branch not reported with its fix:\n%s", out)
	}
	if b, err := os.ReadFile(filepath.Join(orphan, "file.txt")); err != nil || string(b) != "keep me" {
		t.Fatal("doctor modified an orphan workspace")
	}
}

func setBranchUpdatedAt(t *testing.T, dbPath, id string, ts int64) error {
	t.Helper()
	st, err := store.Open(filepath.Dir(dbPath))
	if err != nil {
		return err
	}
	defer func() { _ = st.Close() }()
	return st.WithWriteTx(context.Background(), func(conn *sql.Conn) error {
		_, err := conn.ExecContext(context.Background(), `UPDATE branches SET updated_at = ? WHERE id = ?`, ts, id)
		return err
	})
}

func TestDoctorWithoutAProjectDoesNotCreateOne(t *testing.T) {
	withSandbox(t, true)
	dir := t.TempDir()
	out, err := runCLI(t, "doctor", "--dir", dir)
	if err != nil {
		t.Fatalf("an empty directory only warns: %v\n%s", err, out)
	}
	if _, sErr := os.Stat(filepath.Join(dir, ".soma")); !errors.Is(sErr, fs.ErrNotExist) {
		t.Fatal("doctor created a .soma directory")
	}
}

func TestBackupCommandsEndToEnd(t *testing.T) {
	withSandbox(t, true)
	dir := healthyProject(t)

	out, err := runCLI(t, "backup", "create", "--dir", dir, "--with-blobs", "--keep", "2")
	if err != nil {
		t.Fatalf("backup create: %v\n%s", err, out)
	}
	list, _ := store.ListBackups(filepath.Join(dir, ".soma"))
	if len(list) != 1 {
		t.Fatalf("want 1 backup, got %d", len(list))
	}
	name := list[0].Name

	if out, err = runCLI(t, "backup", "list", "--dir", dir); err != nil || !strings.Contains(out, name) {
		t.Fatalf("backup list: %v\n%s", err, out)
	}
	if out, err = runCLI(t, "backup", "verify", name, "--dir", dir, "--deep"); err != nil || !strings.Contains(out, "intact") {
		t.Fatalf("backup verify: %v\n%s", err, out)
	}

	// Without --yes the command asks; an empty answer cancels and changes nothing.
	if out, err = runCLI(t, "backup", "restore", name, "--dir", dir); err != nil || !strings.Contains(out, "Cancelled") {
		t.Fatalf("restore without confirmation should cancel: %v\n%s", err, out)
	}
	if out, err = runCLI(t, "backup", "restore", "latest", "--dir", dir, "--yes"); err != nil {
		t.Fatalf("restore: %v\n%s", err, out)
	}
	if !strings.Contains(out, "pre-restore-") {
		t.Fatalf("restore output should say where the old database went:\n%s", out)
	}
	if _, err := os.Stat(filepath.Join(dir, ".soma", "project.db")); err != nil {
		t.Fatal(err)
	}

	// Corrupt the backup: verify exits non-zero and restore refuses.
	if err := os.WriteFile(filepath.Join(dir, ".soma", "backups", name, "project.db"), []byte("junk"), 0o600); err != nil {
		t.Fatal(err)
	}
	out, err = runCLI(t, "backup", "verify", name, "--dir", dir)
	if !errors.Is(err, errCheckFailed) || !strings.Contains(out, "NOT intact") {
		t.Fatalf("verify of a corrupt backup: %v\n%s", err, out)
	}
	if _, err = runCLI(t, "backup", "restore", name, "--dir", dir, "--yes"); err == nil {
		t.Fatal("restore of a corrupt backup must fail")
	}
}

type syncBuffer struct {
	mu sync.Mutex
	b  bytes.Buffer
}

func (s *syncBuffer) Write(p []byte) (int, error) {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.b.Write(p)
}

func (s *syncBuffer) String() string {
	s.mu.Lock()
	defer s.mu.Unlock()
	return s.b.String()
}

func TestStartAutoBackupIsBackgroundAndHonoursOptOut(t *testing.T) {
	dir := healthyProject(t)
	somaDir := filepath.Join(dir, ".soma")

	t.Setenv("SOMA_AUTO_BACKUP", "off")
	startAutoBackup(somaDir, &syncBuffer{})
	time.Sleep(100 * time.Millisecond)
	if l, _ := store.ListBackups(somaDir); len(l) != 0 {
		t.Fatalf("SOMA_AUTO_BACKUP=off still made a backup")
	}

	t.Setenv("SOMA_AUTO_BACKUP", "")
	var log syncBuffer
	startAutoBackup(somaDir, &log)
	deadline := time.Now().Add(10 * time.Second)
	for time.Now().Before(deadline) {
		if l, _ := store.ListBackups(somaDir); len(l) == 1 && strings.Contains(log.String(), "automatic backup") {
			return
		}
		time.Sleep(20 * time.Millisecond)
	}
	t.Fatalf("no automatic backup appeared; log=%q", log.String())
}

func TestDoctorCrashReportsListsRecentReportsOnly(t *testing.T) {
	dir := t.TempDir()
	if c := doctorCrashReports(dir, time.Now()); c.Status != statusOK || !strings.Contains(c.Message, dir) {
		t.Fatalf("empty directory: %+v", c)
	}

	body := "soma crash report\n--- runtime crash output ---\npanic: x\n"
	fresh := filepath.Join(dir, "20260101T000000Z-1.log")
	stale := filepath.Join(dir, "20200101T000000Z-2.log")
	headerOnly := filepath.Join(dir, "20260102T000000Z-3.log")
	for _, p := range []string{fresh, stale} {
		if err := os.WriteFile(p, []byte(body), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	if err := os.WriteFile(headerOnly, []byte("soma crash report\n--- runtime crash output ---\n"), 0o600); err != nil {
		t.Fatal(err)
	}
	old := time.Now().Add(-30 * 24 * time.Hour)
	_ = os.Chtimes(stale, old, old)

	c := doctorCrashReports(dir, time.Now())
	listed := strings.Join(c.Details, "\n")
	if c.Status != statusWarn || !strings.Contains(c.Message, dir) || !strings.Contains(listed, fresh) {
		t.Errorf("a fresh report must be a warning naming the directory: %+v", c)
	}
	if strings.Contains(listed, stale) || strings.Contains(listed, headerOnly) {
		t.Errorf("an old report or one without a crash was listed: %q", listed)
	}
}
