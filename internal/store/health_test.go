package store

import (
	"context"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// seedHealthStore opens a store, adds a run with two pages backed by real blobs, and returns
// the store plus the two blob hashes.
func seedHealthStore(t *testing.T) (*Store, string, string) {
	t.Helper()
	t.Setenv("SOMA_AUTO_BACKUP", "") // make sure a developer's env does not leak in
	ctx := context.Background()
	st := openTestStore(t)
	if err := st.CreateRun(ctx, Run{ID: "run_1", Title: "kept", WorkspacePath: "/tmp/ws", WorkspaceKind: "git", GoalSpec: "goal"}); err != nil {
		t.Fatalf("CreateRun: %v", err)
	}
	h1, _, err := st.Blobs().Put([]byte("first blob payload"))
	if err != nil {
		t.Fatal(err)
	}
	h2, _, err := st.Blobs().Put([]byte("second blob payload"))
	if err != nil {
		t.Fatal(err)
	}
	for i, h := range []string{h1, h2} {
		if err := st.PutPage(ctx, Page{ID: fmt.Sprintf("page_%d", i), RunID: "run_1", ContentHash: h, BlobPath: "blobs/x",
			ContentType: "log", TrustTier: "trusted_repo", ByteSize: 1, LineCount: 1, PreviewText: "p"}); err != nil {
			t.Fatalf("PutPage: %v", err)
		}
	}
	return st, h1, h2
}

func stepClock(start time.Time) func() time.Time {
	cur := start
	return func() time.Time { cur = cur.Add(time.Hour); return cur }
}

func TestBackupRestoreRoundTripWhileStoreIsOpen(t *testing.T) {
	ctx := context.Background()
	st, _, _ := seedHealthStore(t)
	somaDir := st.SomaDir()
	if err := os.WriteFile(filepath.Join(somaDir, "harness.json"), []byte(`{"provider":{}}`), 0o600); err != nil {
		t.Fatal(err)
	}

	// Keep a writer busy while the backup runs: the single-writer pool must not deadlock it.
	stop := make(chan struct{})
	done := make(chan struct{})
	go func() {
		defer close(done)
		for i := 0; ; i++ {
			select {
			case <-stop:
				return
			default:
			}
			_ = st.CreateRun(ctx, Run{ID: fmt.Sprintf("bg_%d", i), Title: "bg", WorkspacePath: "/x", GoalSpec: "g"})
		}
	}()
	res, err := st.Backup(ctx, BackupOptions{Reason: "manual", SomaVersion: "test"})
	close(stop)
	<-done
	if err != nil {
		t.Fatalf("Backup: %v", err)
	}
	if !res.Verification.OK() {
		t.Fatalf("fresh backup does not verify: %v", res.Verification.Problems)
	}
	m := res.Info.Manifest
	if m.SchemaVersion != SchemaVersion() || m.SomaVersion != "test" {
		t.Fatalf("manifest = %+v", m)
	}
	var sawConfig bool
	for _, f := range m.Files {
		if f.Path == "config/harness.json" && f.SHA256 != "" {
			sawConfig = true
		}
	}
	if !sawConfig {
		t.Fatalf("harness.json missing from manifest: %+v", m.Files)
	}

	// Change the live state after the backup, then restore.
	if _, err := st.writer.ExecContext(ctx, `DELETE FROM runs WHERE id = 'run_1'`); err != nil {
		t.Fatal(err)
	}
	if _, err := RestoreBackup(ctx, somaDir, res.Info.Name, RestoreOptions{}); err == nil || !errors.Is(err, ErrDatabaseInUse) {
		t.Fatalf("restore while the store is open should be refused with ErrDatabaseInUse, got %v", err)
	}
	if err := st.Close(); err != nil {
		t.Fatal(err)
	}
	rr, err := RestoreBackup(ctx, somaDir, res.Info.Name, RestoreOptions{})
	if err != nil {
		t.Fatalf("RestoreBackup: %v", err)
	}
	// The pre-restore database is moved aside, not deleted.
	if _, err := os.Stat(filepath.Join(rr.PreRestoreDir, "project.db")); err != nil {
		t.Fatalf("old database was not moved aside: %v", err)
	}
	if !strings.Contains(filepath.Base(rr.PreRestoreDir), "pre-restore-") {
		t.Fatalf("unexpected aside dir %s", rr.PreRestoreDir)
	}
	st2, err := Open(somaDir)
	if err != nil {
		t.Fatalf("reopen after restore: %v", err)
	}
	defer func() { _ = st2.Close() }()
	if _, err := st2.GetRun(ctx, "run_1"); err != nil {
		t.Fatalf("run_1 should be back after restore: %v", err)
	}
	// And the moved-aside copy still has the state as it was before the restore (run_1 deleted).
	aside, err := openInspectorFile(filepath.Join(rr.PreRestoreDir, "project.db"), "", true)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = aside.Close() }()
	var n int
	if err := aside.db.QueryRow(`SELECT count(*) FROM runs WHERE id='run_1'`).Scan(&n); err != nil || n != 0 {
		t.Fatalf("aside copy: n=%d err=%v", n, err)
	}
	// A backup does not count pre-restore directories.
	list, _ := ListBackups(somaDir)
	if len(list) != 1 {
		t.Fatalf("ListBackups = %d entries, want 1", len(list))
	}
}

func TestCorruptDatabaseIsReported(t *testing.T) {
	ctx := context.Background()
	st, _, _ := seedHealthStore(t)
	somaDir := st.SomaDir()
	res, err := st.Backup(ctx, BackupOptions{})
	if err != nil {
		t.Fatal(err)
	}
	if err := st.Close(); err != nil {
		t.Fatal(err)
	}

	dbPath := filepath.Join(somaDir, "project.db")
	good, err := OpenInspector(somaDir)
	if err != nil {
		t.Fatal(err)
	}
	if rep := good.CheckIntegrity(ctx, true); !rep.OK() {
		t.Fatalf("healthy database reported problems: %v", rep.Problems)
	}
	_ = good.Close()

	// Overwrite the SQLite header of the live database.
	f, err := os.OpenFile(dbPath, os.O_WRONLY, 0)
	if err != nil {
		t.Fatal(err)
	}
	if _, err := f.WriteAt([]byte("this is definitely not a sqlite database header"), 0); err != nil {
		t.Fatal(err)
	}
	_ = f.Close()
	bad, err := OpenInspector(somaDir)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = bad.Close() }()
	for _, deep := range []bool{false, true} {
		rep := bad.CheckIntegrity(ctx, deep)
		if rep.OK() {
			t.Fatalf("corrupt database passed the integrity check (deep=%v)", deep)
		}
	}

	// Corrupt the backup's database copy: verify must fail (checksum, then integrity).
	bp := filepath.Join(res.Info.Dir, "project.db")
	raw, _ := os.ReadFile(bp)
	copy(raw[:32], []byte("garbage garbage garbage garbage "))
	if err := os.WriteFile(bp, raw, 0o600); err != nil {
		t.Fatal(err)
	}
	v := VerifyBackup(ctx, somaDir, res.Info.Name, false)
	if v.OK() {
		t.Fatal("VerifyBackup passed a corrupted backup")
	}
	if !strings.Contains(strings.Join(v.Problems, "|"), "sha256") {
		t.Fatalf("expected a checksum problem, got %v", v.Problems)
	}
	// Restore refuses it and leaves the live database alone.
	if _, err := RestoreBackup(ctx, somaDir, res.Info.Name, RestoreOptions{}); err == nil || !strings.Contains(err.Error(), "nothing was changed") {
		t.Fatalf("restore of a corrupt backup should refuse, got %v", err)
	}
	if !pathExists(dbPath) {
		t.Fatal("live database disappeared")
	}
}

func TestBlobVerification(t *testing.T) {
	ctx := context.Background()
	st, h1, h2 := seedHealthStore(t)
	somaDir := st.SomaDir()
	if err := st.Close(); err != nil {
		t.Fatal(err)
	}
	in, err := OpenInspector(somaDir)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = in.Close() }()
	if rep := in.VerifyBlobs(ctx, true); !rep.OK() || rep.FilesHashed != 2 {
		t.Fatalf("healthy blobs: %+v", rep)
	}

	// h1: overwrite with junk -> corrupt. h2: delete -> missing.
	if err := os.WriteFile(blobFile(filepath.Join(somaDir, "blobs"), h1), []byte("not zstd at all"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.Remove(blobFile(filepath.Join(somaDir, "blobs"), h2)); err != nil {
		t.Fatal(err)
	}

	quick := in.VerifyBlobs(ctx, false)
	if quick.MissingCount != 1 || quick.Missing[0].Hash != h2 || quick.CorruptCount != 0 {
		t.Fatalf("default check should report only the missing blob: %+v", quick)
	}
	deep := in.VerifyBlobs(ctx, true)
	if deep.MissingCount != 1 || deep.CorruptCount != 1 || deep.Corrupt[0].Hash != h1 {
		t.Fatalf("deep check should report one missing and one corrupt blob: %+v", deep)
	}
	if deep.OK() {
		t.Fatal("deep report with problems claims OK")
	}
}

func TestRetentionKeepsNewestAndNeverDropsDamaged(t *testing.T) {
	ctx := context.Background()
	st, _, _ := seedHealthStore(t)
	somaDir := st.SomaDir()
	now := stepClock(time.Date(2026, 1, 1, 0, 0, 0, 0, time.UTC))
	var names []string
	for i := 0; i < 5; i++ {
		res, err := st.Backup(ctx, BackupOptions{Keep: -1, Now: now})
		if err != nil {
			t.Fatal(err)
		}
		names = append(names, res.Info.Name)
	}
	// Damage the oldest backup's database copy; retention must keep it and say so.
	bad := filepath.Join(BackupsDir(somaDir), names[0], "project.db")
	if err := os.WriteFile(bad, []byte("damaged"), 0o600); err != nil {
		t.Fatal(err)
	}
	res, err := st.Backup(ctx, BackupOptions{Keep: 3, Now: now})
	if err != nil {
		t.Fatal(err)
	}
	list, _ := ListBackups(somaDir)
	var have []string
	for _, b := range list {
		have = append(have, b.Name)
	}
	// 3 good ones (newest) + the damaged one that was kept. names[1..3] were good but older.
	if len(list) != 4 {
		t.Fatalf("after Keep=3 expected 3 good + 1 damaged, got %v", have)
	}
	if have[0] != names[0] {
		t.Fatalf("damaged backup %s was deleted or reordered: %v", names[0], have)
	}
	if len(res.Pruned) != 2 { // 6 backups: 3 newest good kept, the damaged oldest kept, 2 good ones pruned
		t.Fatalf("pruned = %v, want 2", res.Pruned)
	}
	found := false
	for _, n := range res.PruneKept {
		if n.Name == names[0] {
			found = true
		}
	}
	if !found {
		t.Fatalf("retention did not report the damaged backup: %+v", res.PruneKept)
	}
}

func TestRetentionKeepCount(t *testing.T) {
	ctx := context.Background()
	st, _, _ := seedHealthStore(t)
	now := stepClock(time.Date(2026, 2, 1, 0, 0, 0, 0, time.UTC))
	for i := 0; i < 6; i++ {
		if _, err := st.Backup(ctx, BackupOptions{Keep: 2, Now: now}); err != nil {
			t.Fatal(err)
		}
	}
	list, _ := ListBackups(st.SomaDir())
	if len(list) != 2 {
		t.Fatalf("Keep=2 left %d backups", len(list))
	}
	if !list[1].CreatedAt.After(list[0].CreatedAt) {
		t.Fatalf("not ordered oldest-first: %v %v", list[0].CreatedAt, list[1].CreatedAt)
	}
}

func TestBackupWithBlobsAndRestoreRecoversMissingBlob(t *testing.T) {
	ctx := context.Background()
	st, h1, _ := seedHealthStore(t)
	somaDir := st.SomaDir()
	res, err := st.Backup(ctx, BackupOptions{WithBlobs: true})
	if err != nil {
		t.Fatal(err)
	}
	if res.Info.Manifest.BlobCount != 2 {
		t.Fatalf("blob count = %d", res.Info.Manifest.BlobCount)
	}
	if v := VerifyBackup(ctx, somaDir, res.Info.Name, true); !v.OK() || v.Blobs == nil || v.Blobs.FilesHashed != 2 {
		t.Fatalf("deep verify of backup with blobs: %+v", v)
	}
	_ = st.Close()
	if err := os.Remove(blobFile(filepath.Join(somaDir, "blobs"), h1)); err != nil {
		t.Fatal(err)
	}
	rr, err := RestoreBackup(ctx, somaDir, res.Info.Name, RestoreOptions{})
	if err != nil {
		t.Fatal(err)
	}
	if rr.BlobsRestored != 1 {
		t.Fatalf("BlobsRestored = %d, want 1", rr.BlobsRestored)
	}
	if !pathExists(blobFile(filepath.Join(somaDir, "blobs"), h1)) {
		t.Fatal("missing blob was not restored")
	}
}

func TestInspectorNeverWrites(t *testing.T) {
	ctx := context.Background()
	st, _, _ := seedHealthStore(t)
	somaDir := st.SomaDir()
	_ = st.Close()
	before, _, _ := hashFile(filepath.Join(somaDir, "project.db"))
	in, err := OpenInspector(somaDir)
	if err != nil {
		t.Fatal(err)
	}
	in.CheckIntegrity(ctx, true)
	in.VerifyBlobs(ctx, true)
	if _, err := in.Accounts(ctx); err != nil {
		t.Fatal(err)
	}
	_ = in.Close()
	after, _, _ := hashFile(filepath.Join(somaDir, "project.db"))
	if before != after {
		t.Fatal("inspecting the database changed project.db")
	}
	if _, err := OpenInspector(filepath.Join(t.TempDir(), ".soma")); !errors.Is(err, ErrNoDatabase) {
		t.Fatalf("missing database: got %v", err)
	}
}

func TestBackupBeforeSchemaUpgrade(t *testing.T) {
	ctx := context.Background()
	st, _, _ := seedHealthStore(t)
	somaDir := st.SomaDir()
	// Pretend the database predates the last versioned migration.
	if _, err := st.writer.ExecContext(ctx, `PRAGMA user_version = 1`); err != nil {
		t.Fatal(err)
	}
	_ = st.Close()
	st2, err := Open(somaDir)
	if err != nil {
		t.Fatal(err)
	}
	_ = st2.Close()
	list, _ := ListBackups(somaDir)
	if len(list) != 1 || !strings.HasSuffix(list[0].Name, "-pre-v2") || list[0].Manifest.SchemaVersion != 1 {
		t.Fatalf("expected one pre-upgrade backup holding schema 1, got %+v", list)
	}
	// Opening an up-to-date database makes no further backup; SOMA_AUTO_BACKUP=off disables it.
	st3, _ := Open(somaDir)
	_ = st3.Close()
	if l2, _ := ListBackups(somaDir); len(l2) != 1 {
		t.Fatalf("up-to-date open created a backup: %d", len(l2))
	}
	t.Setenv("SOMA_AUTO_BACKUP", "off")
	if name, err := MaybeAutoBackup(ctx, somaDir, "x"); name != "" || err != nil {
		t.Fatalf("auto backup ran while disabled: %q %v", name, err)
	}
}

func TestMaybeAutoBackupHonoursAge(t *testing.T) {
	ctx := context.Background()
	st, _, _ := seedHealthStore(t)
	somaDir := st.SomaDir()
	name, err := MaybeAutoBackup(ctx, somaDir, "v")
	if err != nil || name == "" {
		t.Fatalf("first auto backup: %q %v", name, err)
	}
	if again, _ := MaybeAutoBackup(ctx, somaDir, "v"); again != "" {
		t.Fatalf("second auto backup within 24h should be skipped, got %q", again)
	}
}
