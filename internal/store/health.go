package store

import (
	"context"
	"crypto/sha256"
	"database/sql"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"sort"
	"strings"
	"time"

	"github.com/klauspost/compress/zstd"
)

// This file holds soma's reliability tooling for .soma/: read-only integrity and blob checks,
// consistent online backups, retention, restore, and the automatic-backup helpers. Everything
// that only inspects state opens its own read-only SQLite handle, so `soma doctor` can run
// against a database that is corrupt, locked by a running soma, or from an older schema
// without ever writing to it (Open() applies migrations, so it is deliberately not used).

const (
	// BackupsDirName is the directory under .soma/ that holds backups.
	BackupsDirName = "backups"
	// DefaultKeepBackups is how many good backups retention keeps unless told otherwise.
	DefaultKeepBackups = 7
	// AutoBackupInterval is how old the newest backup must be before an automatic one is taken.
	AutoBackupInterval = 24 * time.Hour

	manifestFileName = "manifest.json"
	manifestVersion  = 1
	preRestorePrefix = "pre-restore-"
	backupTimeFormat = "20060102T150405Z"
)

// ErrNoDatabase is returned when .soma/project.db does not exist.
var ErrNoDatabase = errors.New("store: no project.db in this .soma directory")

// ErrDatabaseInUse is returned by restore when another process has the database open.
var ErrDatabaseInUse = errors.New("store: project.db is in use by another process")

var backupNameRE = regexp.MustCompile(`^\d{8}T\d{6}Z(-[A-Za-z0-9._-]+)?$`)

// configFiles are the small configuration files under .soma/ that a backup carries.
// Secrets that are regenerated on start (bridge.token) and sockets are left out on purpose.
var configFiles = []string{
	"harness.json", "mcp.yaml", "config.yaml", "triggers.yaml", "pricing.yaml",
	"mcp_trust.json", "persona.md", "bridge_pairing.json",
}

// configDirs are small directories under .soma/ that a backup carries.
var configDirs = []string{"skills"}

// maxConfigFileBytes keeps one oversized file in a config directory from bloating backups.
const maxConfigFileBytes = 8 << 20

func sqliteFileURL(path string, immutable bool) string {
	u := url.URL{Scheme: "file", Path: path}
	q := url.Values{}
	if immutable {
		q.Set("immutable", "1")
	} else {
		q.Set("mode", "ro")
	}
	q.Add("_pragma", "busy_timeout(5000)")
	return u.String() + "?" + q.Encode()
}

// ---------------------------------------------------------------------------------------
// Read-only inspection
// ---------------------------------------------------------------------------------------

// Inspector is a read-only view of a soma database and its blob store. It never writes and
// never applies migrations. Callers must Close it.
type Inspector struct {
	db        *sql.DB
	dbPath    string
	blobsDir  string
	immutable bool
}

// OpenInspector opens <somaDir>/project.db read-only. It returns ErrNoDatabase when the file
// does not exist. It does not create or change any file.
func OpenInspector(somaDir string) (*Inspector, error) {
	absDir, err := filepath.Abs(somaDir)
	if err != nil {
		return nil, err
	}
	dbPath := filepath.Join(absDir, "project.db")
	// A WAL-mode database opened read-only makes SQLite create -wal and -shm files. When neither
	// exists no process has the database open, so it is quiescent and can be read as immutable,
	// which creates nothing. When they exist, opening read-only creates nothing new.
	quiescent := !pathExists(dbPath+"-wal") && !pathExists(dbPath+"-shm")
	return openInspectorFile(dbPath, filepath.Join(absDir, "blobs"), quiescent)
}

func openInspectorFile(dbPath, blobsDir string, immutable bool) (*Inspector, error) {
	if _, err := os.Stat(dbPath); err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return nil, ErrNoDatabase
		}
		return nil, fmt.Errorf("cannot read %s: %w", dbPath, err)
	}
	db, err := sql.Open("sqlite", sqliteFileURL(dbPath, immutable))
	if err != nil {
		return nil, fmt.Errorf("cannot open %s: %w", dbPath, err)
	}
	db.SetMaxOpenConns(1)
	return &Inspector{db: db, dbPath: dbPath, blobsDir: blobsDir, immutable: immutable}, nil
}

// Close releases the read-only handle.
func (in *Inspector) Close() error { return in.db.Close() }

// UserVersion returns PRAGMA user_version (the schema version).
func (in *Inspector) UserVersion(ctx context.Context) (int, error) {
	var v int
	err := in.db.QueryRowContext(ctx, `PRAGMA user_version`).Scan(&v)
	return v, err
}

// IntegrityReport is the outcome of a database integrity check.
type IntegrityReport struct {
	Deep         bool
	Problems     []string // what SQLite reported, or why it could not check
	FKViolations int
}

// OK reports whether the check found nothing wrong.
func (r IntegrityReport) OK() bool { return len(r.Problems) == 0 }

// CheckIntegrity runs PRAGMA quick_check, or in deep mode PRAGMA integrity_check followed by
// PRAGMA foreign_key_check.
func (in *Inspector) CheckIntegrity(ctx context.Context, deep bool) IntegrityReport {
	rep := IntegrityReport{Deep: deep}
	pragma := "quick_check(50)"
	if deep {
		pragma = "integrity_check(50)"
	}
	rows, err := in.db.QueryContext(ctx, "PRAGMA "+pragma)
	if err != nil {
		rep.Problems = append(rep.Problems, "SQLite cannot read the database file: "+err.Error())
		return rep
	}
	for rows.Next() {
		var line string
		if err := rows.Scan(&line); err != nil {
			rep.Problems = append(rep.Problems, "SQLite returned an unreadable result: "+err.Error())
			break
		}
		if line != "ok" {
			rep.Problems = append(rep.Problems, line)
		}
	}
	if err := rows.Err(); err != nil {
		rep.Problems = append(rep.Problems, "SQLite stopped reading part-way: "+err.Error())
	}
	_ = rows.Close()
	if !deep || len(rep.Problems) > 0 {
		// A structurally damaged file is already a failure; foreign keys add nothing.
		return rep
	}
	fk, err := in.db.QueryContext(ctx, `PRAGMA foreign_key_check`)
	if err != nil {
		rep.Problems = append(rep.Problems, "foreign key check failed: "+err.Error())
		return rep
	}
	defer func() { _ = fk.Close() }()
	for fk.Next() {
		var table, parent string
		var rowid sql.NullInt64
		var fkid int
		if err := fk.Scan(&table, &rowid, &parent, &fkid); err != nil {
			rep.Problems = append(rep.Problems, "foreign key check unreadable: "+err.Error())
			break
		}
		rep.FKViolations++
		if rep.FKViolations <= 20 {
			rep.Problems = append(rep.Problems, fmt.Sprintf("row %d in %s points to a missing row in %s", rowid.Int64, table, parent))
		}
	}
	if rep.FKViolations > 20 {
		rep.Problems = append(rep.Problems, fmt.Sprintf("... and %d more foreign key violations", rep.FKViolations-20))
	}
	return rep
}

// blobColumns lists every column that holds a hash into the blob store.
var blobColumns = []struct{ table, column string }{
	{"pages", "content_hash"},
	{"steps", "frame_delta_blob_hash"},
	{"steps", "emitted_blob_hash"},
	{"epoch_snapshots", "layer0_blob_hash"},
	{"epoch_snapshots", "layer1_blob_hash"},
	{"workspace_checkpoints", "manifest_hash"},
}

// blobSampleRows is how many of the newest rows per column the default (non-deep) check looks at.
const blobSampleRows = 200

// maxBlobIssues caps how many individual blobs a report lists.
const maxBlobIssues = 50

// BlobIssue is one missing or corrupt blob.
type BlobIssue struct {
	Hash   string
	Where  string // table.column that references it, or the file path for corrupt blobs
	Reason string
}

// BlobReport is the outcome of a blob store check.
type BlobReport struct {
	Deep         bool
	RowsChecked  int // distinct referenced hashes looked up
	FilesHashed  int // blobs re-hashed (deep only)
	Missing      []BlobIssue
	Corrupt      []BlobIssue
	MissingCount int
	CorruptCount int
	Skipped      string // why a part of the check did not run, if it did not
}

// OK reports whether no blob is missing or corrupt.
func (r BlobReport) OK() bool { return r.MissingCount == 0 && r.CorruptCount == 0 }

var hashRE = regexp.MustCompile(`^[0-9a-f]{64}$`)

func blobFile(blobsDir, hash string) string {
	return filepath.Join(blobsDir, hash[:2], hash+".zst")
}

// VerifyBlobs checks the blob store. Default mode confirms that the blobs referenced by the
// newest rows exist. Deep mode confirms that every referenced blob exists and re-hashes every
// blob file on disk (blobs are content-addressed, so a changed byte changes the hash).
func (in *Inspector) VerifyBlobs(ctx context.Context, deep bool) BlobReport {
	rep := BlobReport{Deep: deep}
	seen := map[string]bool{}
	for _, bc := range blobColumns {
		q := fmt.Sprintf(`SELECT DISTINCT %s FROM %s`, bc.column, bc.table)
		if !deep {
			q = fmt.Sprintf(`SELECT DISTINCT %s FROM (SELECT %s FROM %s ORDER BY rowid DESC LIMIT %d)`, bc.column, bc.column, bc.table, blobSampleRows)
		}
		rows, err := in.db.QueryContext(ctx, q)
		if err != nil {
			// A table missing from an older schema simply has nothing to check.
			if !strings.Contains(err.Error(), "no such table") {
				rep.Skipped = appendNote(rep.Skipped, fmt.Sprintf("could not read %s.%s: %v", bc.table, bc.column, err))
			}
			continue
		}
		for rows.Next() {
			var h sql.NullString
			if err := rows.Scan(&h); err != nil || !h.Valid || !hashRE.MatchString(h.String) {
				continue
			}
			if seen[h.String] {
				continue
			}
			seen[h.String] = true
			rep.RowsChecked++
			if _, err := os.Stat(blobFile(in.blobsDir, h.String)); err != nil {
				rep.MissingCount++
				if len(rep.Missing) < maxBlobIssues {
					rep.Missing = append(rep.Missing, BlobIssue{Hash: h.String, Where: bc.table + "." + bc.column, Reason: "file not found"})
				}
			}
		}
		_ = rows.Close()
	}
	if deep {
		in.rehashBlobs(ctx, &rep)
	}
	return rep
}

func appendNote(existing, note string) string {
	if existing == "" {
		return note
	}
	return existing + "; " + note
}

func (in *Inspector) rehashBlobs(ctx context.Context, rep *BlobReport) {
	rep.FilesHashed, rep.CorruptCount, rep.Corrupt = rehashBlobDir(ctx, in.blobsDir)
}

// rehashBlobDir decompresses and re-hashes every <hash>.zst under blobsDir.
func rehashBlobDir(ctx context.Context, blobsDir string) (hashed, corruptCount int, corrupt []BlobIssue) {
	dec, err := zstd.NewReader(nil)
	if err != nil {
		return 0, 0, nil
	}
	defer dec.Close()
	_ = filepath.WalkDir(blobsDir, func(p string, d fs.DirEntry, walkErr error) error {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if walkErr != nil || d.IsDir() {
			return nil
		}
		hash, ok := strings.CutSuffix(d.Name(), ".zst")
		if !ok || !hashRE.MatchString(hash) {
			return nil // temp files from an interrupted write are not blobs
		}
		hashed++
		reason := ""
		data, rErr := os.ReadFile(p)
		if rErr != nil {
			reason = "cannot be read: " + rErr.Error()
		} else if raw, dErr := dec.DecodeAll(data, nil); dErr != nil {
			reason = "is not valid compressed data"
		} else if sum := sha256.Sum256(raw); hex.EncodeToString(sum[:]) != hash {
			reason = "content no longer matches its hash"
		}
		if reason != "" {
			corruptCount++
			if len(corrupt) < maxBlobIssues {
				corrupt = append(corrupt, BlobIssue{Hash: hash, Where: p, Reason: reason})
			}
		}
		return nil
	})
	return hashed, corruptCount, corrupt
}

// AccountRow is the slice of the accounts table that health checks need.
type AccountRow struct {
	ID            string
	Provider      string
	ModelID       string
	BillingMode   string
	CooldownUntil int64 // Unix milliseconds
	DailyBudget   float64
	DailySpent    float64 // already zero when the stored spend day is not today
	LastError     string
}

// Accounts lists configured accounts.
func (in *Inspector) Accounts(ctx context.Context) ([]AccountRow, error) {
	rows, err := in.db.QueryContext(ctx, `SELECT id, provider, model_id, billing_mode, cooldown_until,
		daily_budget_usd, daily_spent_usd, last_error, spent_day FROM accounts ORDER BY id`)
	hasDay := true
	if err != nil {
		hasDay = false
		rows, err = in.db.QueryContext(ctx, `SELECT id, provider, model_id, billing_mode, cooldown_until,
			daily_budget_usd, daily_spent_usd, last_error FROM accounts ORDER BY id`)
		if err != nil {
			return nil, err
		}
	}
	defer func() { _ = rows.Close() }()
	today := spendDay()
	var out []AccountRow
	for rows.Next() {
		var a AccountRow
		var lastErr, day sql.NullString
		if hasDay {
			err = rows.Scan(&a.ID, &a.Provider, &a.ModelID, &a.BillingMode, &a.CooldownUntil, &a.DailyBudget, &a.DailySpent, &lastErr, &day)
			if err == nil && day.String != today {
				a.DailySpent = 0
			}
		} else {
			err = rows.Scan(&a.ID, &a.Provider, &a.ModelID, &a.BillingMode, &a.CooldownUntil, &a.DailyBudget, &a.DailySpent, &lastErr)
		}
		if err != nil {
			return nil, err
		}
		a.LastError = lastErr.String
		out = append(out, a)
	}
	return out, rows.Err()
}

// BranchRow is the slice of the branches table that health checks need.
type BranchRow struct {
	ID        string
	RunID     string
	Label     string
	Status    string
	UpdatedAt int64 // Unix seconds
}

// StaleRunningBranches lists branches marked running whose last update is before the cutoff.
func (in *Inspector) StaleRunningBranches(ctx context.Context, cutoffUnix int64) ([]BranchRow, error) {
	rows, err := in.db.QueryContext(ctx, `SELECT id, run_id, label, status, updated_at FROM branches
		WHERE status = 'running' AND updated_at < ? ORDER BY updated_at`, cutoffUnix)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	var out []BranchRow
	for rows.Next() {
		var b BranchRow
		if err := rows.Scan(&b.ID, &b.RunID, &b.Label, &b.Status, &b.UpdatedAt); err != nil {
			return nil, err
		}
		out = append(out, b)
	}
	return out, rows.Err()
}

// BranchIDs returns the set of all branch ids.
func (in *Inspector) BranchIDs(ctx context.Context) (map[string]bool, error) {
	rows, err := in.db.QueryContext(ctx, `SELECT id FROM branches`)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	out := map[string]bool{}
	for rows.Next() {
		var id string
		if err := rows.Scan(&id); err != nil {
			return nil, err
		}
		out[id] = true
	}
	return out, rows.Err()
}

// ---------------------------------------------------------------------------------------
// Backups
// ---------------------------------------------------------------------------------------

// ManifestFile describes one file inside a backup.
type ManifestFile struct {
	Path   string `json:"path"` // relative to the backup directory
	Size   int64  `json:"size"`
	SHA256 string `json:"sha256"`
}

// Manifest is the manifest.json written into every backup.
type Manifest struct {
	FormatVersion int            `json:"format_version"`
	Name          string         `json:"name"`
	SomaVersion   string         `json:"soma_version,omitempty"`
	SchemaVersion int            `json:"schema_version"` // PRAGMA user_version of the copied database
	CreatedAt     time.Time      `json:"created_at"`
	Reason        string         `json:"reason,omitempty"` // "manual", "auto", "pre-upgrade"
	WithBlobs     bool           `json:"with_blobs"`
	BlobCount     int            `json:"blob_count,omitempty"`
	BlobBytes     int64          `json:"blob_bytes,omitempty"`
	Files         []ManifestFile `json:"files"`
}

// BackupOptions control CreateBackup.
type BackupOptions struct {
	WithBlobs   bool
	Keep        int // retention: newest good backups to keep; 0 means DefaultKeepBackups, negative disables pruning
	SomaVersion string
	Reason      string
	Suffix      string // optional name suffix, e.g. "pre-upgrade"
	Now         func() time.Time
}

func (o BackupOptions) now() time.Time {
	if o.Now != nil {
		return o.Now().UTC()
	}
	return time.Now().UTC()
}

// BackupInfo describes a backup found on disk.
type BackupInfo struct {
	Name      string
	Dir       string
	Manifest  *Manifest // nil when the manifest is missing or unreadable
	Problem   string    // set when the backup cannot be understood
	CreatedAt time.Time
	SizeBytes int64
}

// BackupResult is returned by CreateBackup.
type BackupResult struct {
	Info         BackupInfo
	Verification BackupVerification
	Pruned       []string
	PruneKept    []PruneNote // backups retention wanted to delete but kept, and why
}

// PruneNote explains a backup retention kept even though it is past the keep count.
type PruneNote struct {
	Name   string
	Reason string
}

// BackupsDir returns <somaDir>/backups.
func BackupsDir(somaDir string) string { return filepath.Join(somaDir, BackupsDirName) }

// Backup takes a consistent online backup of this store's database. It works while the store's
// writer and reader pools are in use: VACUUM INTO runs on its own read-only connection, which
// in WAL mode reads a snapshot without blocking writers.
func (s *Store) Backup(ctx context.Context, opts BackupOptions) (*BackupResult, error) {
	return CreateBackup(ctx, s.somaDir, opts)
}

func quoteSQLString(s string) string { return "'" + strings.ReplaceAll(s, "'", "''") + "'" }

// CreateBackup writes <somaDir>/backups/<UTC timestamp>/ containing a VACUUM INTO copy of
// project.db, the small config files, optionally the blob store, and manifest.json; then
// verifies the copy and applies retention. It does not need the database to be opened through
// Store and never modifies it. When verification of the new backup fails the backup is kept,
// retention is skipped, and the returned error says so; the result is still populated.
func CreateBackup(ctx context.Context, somaDir string, opts BackupOptions) (*BackupResult, error) {
	absDir, err := filepath.Abs(somaDir)
	if err != nil {
		return nil, err
	}
	dbPath := filepath.Join(absDir, "project.db")
	if _, err := os.Stat(dbPath); err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return nil, ErrNoDatabase
		}
		return nil, err
	}
	root := BackupsDir(absDir)
	if err := os.MkdirAll(root, 0o700); err != nil {
		return nil, fmt.Errorf("create backups directory: %w", err)
	}

	created := opts.now()
	name := created.Format(backupTimeFormat)
	if opts.Suffix != "" {
		name += "-" + opts.Suffix
	}
	final := filepath.Join(root, name)
	for i := 2; pathExists(final); i++ {
		final = filepath.Join(root, fmt.Sprintf("%s-%d", name, i))
	}
	name = filepath.Base(final)
	removeStaleStaging(root)
	staging := filepath.Join(root, ".tmp-"+name)
	_ = os.RemoveAll(staging)
	if err := os.MkdirAll(staging, 0o700); err != nil {
		return nil, fmt.Errorf("create backup directory: %w", err)
	}
	committed := false
	defer func() {
		if !committed {
			_ = os.RemoveAll(staging)
		}
	}()

	// Consistent copy of the database. mode=ro keeps this from ever writing to the source.
	src, err := sql.Open("sqlite", sqliteFileURL(dbPath, false))
	if err != nil {
		return nil, fmt.Errorf("open database for backup: %w", err)
	}
	src.SetMaxOpenConns(1)
	dest := filepath.Join(staging, "project.db")
	var schema int
	_ = src.QueryRowContext(ctx, `PRAGMA user_version`).Scan(&schema)
	_, vErr := src.ExecContext(ctx, "VACUUM INTO "+quoteSQLString(dest))
	_ = src.Close()
	if vErr != nil {
		return nil, fmt.Errorf("copy database: %w", vErr)
	}

	m := Manifest{
		FormatVersion: manifestVersion,
		Name:          name,
		SomaVersion:   opts.SomaVersion,
		SchemaVersion: schema,
		CreatedAt:     created,
		Reason:        opts.Reason,
		WithBlobs:     opts.WithBlobs,
	}
	if f, err := describeFile(staging, "project.db"); err != nil {
		return nil, err
	} else {
		m.Files = append(m.Files, f)
	}
	cfg, err := copyConfig(absDir, staging)
	if err != nil {
		return nil, err
	}
	m.Files = append(m.Files, cfg...)
	if opts.WithBlobs {
		n, b, err := copyBlobs(ctx, filepath.Join(absDir, "blobs"), filepath.Join(staging, "blobs"))
		if err != nil {
			return nil, fmt.Errorf("copy blobs: %w", err)
		}
		m.BlobCount, m.BlobBytes = n, b
	}
	raw, _ := json.MarshalIndent(m, "", "  ")
	if err := os.WriteFile(filepath.Join(staging, manifestFileName), append(raw, '\n'), 0o600); err != nil {
		return nil, fmt.Errorf("write manifest: %w", err)
	}
	if err := os.Rename(staging, final); err != nil {
		return nil, fmt.Errorf("finish backup: %w", err)
	}
	committed = true

	res := &BackupResult{}
	res.Info = BackupInfo{Name: name, Dir: final, Manifest: &m, CreatedAt: created, SizeBytes: manifestSize(&m)}
	res.Verification = VerifyBackup(ctx, absDir, name, false)
	if !res.Verification.OK() {
		return res, fmt.Errorf("backup %s was written but failed its own check: %s; it was kept for inspection and nothing was pruned",
			name, strings.Join(res.Verification.Problems, "; "))
	}
	keep := opts.Keep
	if keep == 0 {
		keep = DefaultKeepBackups
	}
	if keep > 0 {
		res.Pruned, res.PruneKept, err = PruneBackups(ctx, absDir, keep)
		if err != nil {
			return res, fmt.Errorf("backup %s is complete, but pruning old backups failed: %w", name, err)
		}
	}
	return res, nil
}

func pathExists(p string) bool { _, err := os.Lstat(p); return err == nil }

func manifestSize(m *Manifest) int64 {
	total := m.BlobBytes
	for _, f := range m.Files {
		total += f.Size
	}
	return total
}

func describeFile(base, rel string) (ManifestFile, error) {
	p := filepath.Join(base, filepath.FromSlash(rel))
	sum, size, err := hashFile(p)
	if err != nil {
		return ManifestFile{}, err
	}
	return ManifestFile{Path: rel, Size: size, SHA256: sum}, nil
}

func hashFile(path string) (string, int64, error) {
	f, err := os.Open(path)
	if err != nil {
		return "", 0, err
	}
	defer func() { _ = f.Close() }()
	h := sha256.New()
	n, err := io.Copy(h, f)
	if err != nil {
		return "", 0, err
	}
	return hex.EncodeToString(h.Sum(nil)), n, nil
}

func copyFile(src, dst string, perm os.FileMode) error {
	in, err := os.Open(src)
	if err != nil {
		return err
	}
	defer func() { _ = in.Close() }()
	if err := os.MkdirAll(filepath.Dir(dst), 0o700); err != nil {
		return err
	}
	out, err := os.OpenFile(dst, os.O_WRONLY|os.O_CREATE|os.O_TRUNC, perm)
	if err != nil {
		return err
	}
	if _, err := io.Copy(out, in); err != nil {
		_ = out.Close()
		return err
	}
	if err := out.Sync(); err != nil {
		_ = out.Close()
		return err
	}
	return out.Close()
}

// copyConfig copies the config files and directories into <staging>/config and returns their
// manifest entries. Files that do not exist are skipped.
func copyConfig(somaDir, staging string) ([]ManifestFile, error) {
	var out []ManifestFile
	add := func(rel string) error {
		src := filepath.Join(somaDir, filepath.FromSlash(rel))
		dstRel := "config/" + rel
		if err := copyFile(src, filepath.Join(staging, filepath.FromSlash(dstRel)), 0o600); err != nil {
			return fmt.Errorf("copy %s: %w", rel, err)
		}
		f, err := describeFile(staging, dstRel)
		if err != nil {
			return err
		}
		out = append(out, f)
		return nil
	}
	for _, name := range configFiles {
		if info, err := os.Stat(filepath.Join(somaDir, name)); err == nil && info.Mode().IsRegular() {
			if err := add(name); err != nil {
				return nil, err
			}
		}
	}
	for _, dir := range configDirs {
		root := filepath.Join(somaDir, dir)
		var rels []string
		_ = filepath.WalkDir(root, func(p string, d fs.DirEntry, err error) error {
			if err != nil || d.IsDir() || !d.Type().IsRegular() {
				return nil
			}
			if info, iErr := d.Info(); iErr != nil || info.Size() > maxConfigFileBytes {
				return nil
			}
			rel, rErr := filepath.Rel(somaDir, p)
			if rErr == nil {
				rels = append(rels, filepath.ToSlash(rel))
			}
			return nil
		})
		sort.Strings(rels)
		for _, rel := range rels {
			if err := add(rel); err != nil {
				return nil, err
			}
		}
	}
	return out, nil
}

// copyBlobs copies every blob file from src to dst and returns the count and total bytes.
func copyBlobs(ctx context.Context, src, dst string) (int, int64, error) {
	var n int
	var total int64
	err := filepath.WalkDir(src, func(p string, d fs.DirEntry, walkErr error) error {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if walkErr != nil {
			if errors.Is(walkErr, fs.ErrNotExist) {
				return nil
			}
			return walkErr
		}
		if d.IsDir() {
			return nil
		}
		hash, ok := strings.CutSuffix(d.Name(), ".zst")
		if !ok || !hashRE.MatchString(hash) {
			return nil
		}
		info, err := d.Info()
		if err != nil {
			return nil // removed by a concurrent sweep
		}
		if err := copyFile(p, blobFile(dst, hash), 0o600); err != nil {
			if errors.Is(err, fs.ErrNotExist) {
				return nil
			}
			return err
		}
		n++
		total += info.Size()
		return nil
	})
	if errors.Is(err, fs.ErrNotExist) {
		err = nil
	}
	return n, total, err
}

func readManifest(dir string) (*Manifest, error) {
	raw, err := os.ReadFile(filepath.Join(dir, manifestFileName))
	if err != nil {
		return nil, err
	}
	var m Manifest
	if err := json.Unmarshal(raw, &m); err != nil {
		return nil, fmt.Errorf("manifest.json is not valid JSON: %w", err)
	}
	return &m, nil
}

// ListBackups returns the backups under <somaDir>/backups, oldest first. Directories whose
// manifest cannot be read are included with Problem set so they are never silently ignored.
// pre-restore-* directories are not backups and are not listed.
func ListBackups(somaDir string) ([]BackupInfo, error) {
	root := BackupsDir(somaDir)
	entries, err := os.ReadDir(root)
	if err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			return nil, nil
		}
		return nil, err
	}
	var out []BackupInfo
	for _, e := range entries {
		if !e.IsDir() || !backupNameRE.MatchString(e.Name()) {
			continue
		}
		info := BackupInfo{Name: e.Name(), Dir: filepath.Join(root, e.Name())}
		m, mErr := readManifest(info.Dir)
		if mErr != nil {
			info.Problem = "manifest.json is missing or unreadable"
			if fi, sErr := e.Info(); sErr == nil {
				info.CreatedAt = fi.ModTime().UTC()
			}
		} else {
			info.Manifest = m
			info.CreatedAt = m.CreatedAt
			info.SizeBytes = manifestSize(m)
		}
		out = append(out, info)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Name < out[j].Name })
	return out, nil
}

// NewestBackup returns the most recent backup, or nil when there is none.
func NewestBackup(somaDir string) (*BackupInfo, error) {
	list, err := ListBackups(somaDir)
	if err != nil || len(list) == 0 {
		return nil, err
	}
	best := list[0]
	for _, b := range list[1:] {
		if b.CreatedAt.After(best.CreatedAt) {
			best = b
		}
	}
	return &best, nil
}

// ResolveBackup finds a backup by name; "latest" selects the newest.
func ResolveBackup(somaDir, name string) (BackupInfo, error) {
	name = strings.TrimSpace(name)
	if name == "latest" {
		b, err := NewestBackup(somaDir)
		if err != nil {
			return BackupInfo{}, err
		}
		if b == nil {
			return BackupInfo{}, errors.New("there are no backups yet; create one with: soma backup create")
		}
		return *b, nil
	}
	if !backupNameRE.MatchString(name) {
		return BackupInfo{}, fmt.Errorf("%q is not a backup name; run `soma backup list` to see them", name)
	}
	dir := filepath.Join(BackupsDir(somaDir), name)
	if fi, err := os.Stat(dir); err != nil || !fi.IsDir() {
		return BackupInfo{}, fmt.Errorf("no backup named %s; run `soma backup list` to see them", name)
	}
	list, err := ListBackups(somaDir)
	if err != nil {
		return BackupInfo{}, err
	}
	for _, b := range list {
		if b.Name == name {
			return b, nil
		}
	}
	return BackupInfo{Name: name, Dir: dir, Problem: "manifest.json is missing or unreadable"}, nil
}

// BackupVerification is the outcome of VerifyBackup.
type BackupVerification struct {
	Name     string
	Problems []string
	DB       IntegrityReport
	Blobs    *BlobReport
	Deep     bool
}

// OK reports whether the backup passed every check that was run.
func (v BackupVerification) OK() bool { return len(v.Problems) == 0 }

// VerifyBackup checks a backup without touching the live database: the manifest is present,
// every listed file exists with the recorded size and sha256, and the database copy passes
// quick_check. Deep mode runs integrity_check and foreign_key_check on the copy and, when the
// backup includes blobs, re-hashes every blob in it.
func VerifyBackup(ctx context.Context, somaDir, name string, deep bool) BackupVerification {
	v := BackupVerification{Name: name, Deep: deep}
	b, err := ResolveBackup(somaDir, name)
	if err != nil {
		v.Problems = append(v.Problems, err.Error())
		return v
	}
	v.Name = b.Name
	if b.Manifest == nil {
		v.Problems = append(v.Problems, "manifest.json is missing or unreadable, so the backup cannot be checked or trusted")
		return v
	}
	m := b.Manifest
	if m.FormatVersion != manifestVersion {
		v.Problems = append(v.Problems, fmt.Sprintf("backup format version %d is not supported by this soma", m.FormatVersion))
		return v
	}
	hasDB := false
	for _, f := range m.Files {
		if f.Path == "project.db" {
			hasDB = true
		}
		p := filepath.Join(b.Dir, filepath.FromSlash(f.Path))
		if !isInside(b.Dir, p) {
			v.Problems = append(v.Problems, fmt.Sprintf("manifest lists %q, which is outside the backup", f.Path))
			continue
		}
		sum, size, hErr := hashFile(p)
		switch {
		case hErr != nil:
			v.Problems = append(v.Problems, fmt.Sprintf("%s is missing or unreadable", f.Path))
		case size != f.Size:
			v.Problems = append(v.Problems, fmt.Sprintf("%s has size %d, the manifest says %d", f.Path, size, f.Size))
		case sum != f.SHA256:
			v.Problems = append(v.Problems, fmt.Sprintf("%s does not match its recorded sha256 (the file changed after the backup was made)", f.Path))
		}
	}
	if !hasDB {
		v.Problems = append(v.Problems, "the manifest does not list project.db")
		return v
	}
	insp, err := openInspectorFile(filepath.Join(b.Dir, "project.db"), filepath.Join(b.Dir, "blobs"), true)
	if err != nil {
		v.Problems = append(v.Problems, "cannot open the database copy: "+err.Error())
		return v
	}
	defer func() { _ = insp.Close() }()
	v.DB = insp.CheckIntegrity(ctx, deep)
	for _, p := range v.DB.Problems {
		v.Problems = append(v.Problems, "database copy: "+p)
	}
	if deep && m.WithBlobs {
		rep := insp.VerifyBlobs(ctx, true)
		v.Blobs = &rep
		if rep.CorruptCount > 0 {
			v.Problems = append(v.Problems, fmt.Sprintf("%d blob(s) in the backup are corrupt", rep.CorruptCount))
		}
		if rep.MissingCount > 0 {
			v.Problems = append(v.Problems, fmt.Sprintf("%d blob(s) referenced by the database copy are missing from the backup", rep.MissingCount))
		}
	}
	return v
}

func isInside(base, p string) bool {
	rel, err := filepath.Rel(base, p)
	return err == nil && rel != ".." && !strings.HasPrefix(rel, ".."+string(filepath.Separator)) && !filepath.IsAbs(rel)
}

// cheapBackupOK is the fast check retention uses to decide whether a backup counts as good:
// manifest present and every listed file has the recorded size.
func cheapBackupOK(b BackupInfo) bool {
	if b.Manifest == nil {
		return false
	}
	for _, f := range b.Manifest.Files {
		p := filepath.Join(b.Dir, filepath.FromSlash(f.Path))
		fi, err := os.Stat(p)
		if err != nil || fi.Size() != f.Size {
			return false
		}
	}
	return true
}

// PruneBackups keeps the newest `keep` good backups and deletes older ones. A backup that
// fails verification is never deleted and does not count toward keep; it is returned in the
// notes so the caller can tell the user. Returns the names deleted.
func PruneBackups(ctx context.Context, somaDir string, keep int) (deleted []string, kept []PruneNote, err error) {
	if keep < 1 {
		keep = 1
	}
	list, err := ListBackups(somaDir)
	if err != nil {
		return nil, nil, err
	}
	good := 0
	for i := len(list) - 1; i >= 0; i-- { // newest first
		b := list[i]
		if good < keep {
			if cheapBackupOK(b) {
				good++
			} else {
				kept = append(kept, PruneNote{Name: b.Name, Reason: "it is damaged or incomplete; check it with `soma backup verify " + b.Name + "`"})
			}
			continue
		}
		// Past the keep count: delete only if it still verifies, so a bad backup is never
		// removed without anyone being told.
		if v := VerifyBackup(ctx, somaDir, b.Name, false); !v.OK() {
			kept = append(kept, PruneNote{Name: b.Name, Reason: "it failed verification (" + v.Problems[0] + "); remove it yourself once you no longer need it"})
			continue
		}
		if err := os.RemoveAll(b.Dir); err != nil {
			return deleted, kept, err
		}
		deleted = append(deleted, b.Name)
	}
	return deleted, kept, nil
}

// ---------------------------------------------------------------------------------------
// Restore
// ---------------------------------------------------------------------------------------

// RestoreOptions control RestoreBackup.
type RestoreOptions struct {
	// WithConfig also restores the config files and skills from the backup, moving the current
	// ones aside first.
	WithConfig bool
	Now        func() time.Time
}

// RestoreResult describes what RestoreBackup did.
type RestoreResult struct {
	Backup         string
	PreRestoreDir  string
	MovedAside     []string // names moved into PreRestoreDir
	BlobsRestored  int
	ConfigRestored []string
}

// DatabaseInUse reports whether another process (or another handle in this one) has the
// database open, by trying to take an exclusive lock with no wait. It does not modify data.
// A database that does not exist or cannot be read is reported as not in use.
func DatabaseInUse(ctx context.Context, somaDir string) bool {
	dbPath := filepath.Join(somaDir, "project.db")
	if _, err := os.Stat(dbPath); err != nil {
		return false
	}
	u := url.URL{Scheme: "file", Path: dbPath}
	q := url.Values{}
	q.Add("_pragma", "busy_timeout(0)")
	q.Add("_pragma", "locking_mode(EXCLUSIVE)")
	db, err := sql.Open("sqlite", u.String()+"?"+q.Encode())
	if err != nil {
		return false
	}
	defer func() { _ = db.Close() }()
	db.SetMaxOpenConns(1)
	var n int
	err = db.QueryRowContext(ctx, `SELECT count(*) FROM sqlite_master`).Scan(&n)
	return err != nil && (strings.Contains(err.Error(), "SQLITE_BUSY") || strings.Contains(err.Error(), "database is locked"))
}

// RestoreBackup replaces project.db with the database from a backup. The backup is verified
// first (deeply). The current project.db and its -wal/-shm are moved, never deleted, into
// <somaDir>/backups/pre-restore-<timestamp>/. The database must not be open in another
// process: stop `soma web` / `soma daemon` first. If the backup includes blobs, blobs that are
// missing or corrupt in the live store are restored from it; existing good blobs are left alone.
func RestoreBackup(ctx context.Context, somaDir, name string, opts RestoreOptions) (*RestoreResult, error) {
	absDir, err := filepath.Abs(somaDir)
	if err != nil {
		return nil, err
	}
	b, err := ResolveBackup(absDir, name)
	if err != nil {
		return nil, err
	}
	if v := VerifyBackup(ctx, absDir, b.Name, true); !v.OK() {
		return nil, fmt.Errorf("backup %s failed verification, so nothing was changed: %s", b.Name, strings.Join(v.Problems, "; "))
	}
	if b.Manifest.SchemaVersion > SchemaVersion() {
		return nil, fmt.Errorf("backup %s uses database schema %d, which is newer than this soma supports (%d); upgrade soma before restoring it",
			b.Name, b.Manifest.SchemaVersion, SchemaVersion())
	}
	if DatabaseInUse(ctx, absDir) {
		return nil, fmt.Errorf("%w: stop `soma web`, `soma daemon` and any running task, then try again", ErrDatabaseInUse)
	}

	now := time.Now().UTC()
	if opts.Now != nil {
		now = opts.Now().UTC()
	}
	aside := filepath.Join(BackupsDir(absDir), preRestorePrefix+now.Format(backupTimeFormat))
	for i := 2; pathExists(aside); i++ {
		aside = filepath.Join(BackupsDir(absDir), fmt.Sprintf("%s%s-%d", preRestorePrefix, now.Format(backupTimeFormat), i))
	}
	if err := os.MkdirAll(aside, 0o700); err != nil {
		return nil, fmt.Errorf("create %s: %w", aside, err)
	}
	res := &RestoreResult{Backup: b.Name, PreRestoreDir: aside}

	var moved [][2]string // original, new, for rollback
	rollback := func() {
		for i := len(moved) - 1; i >= 0; i-- {
			_ = os.Rename(moved[i][1], moved[i][0])
		}
	}
	for _, suffix := range []string{"", "-wal", "-shm"} {
		src := filepath.Join(absDir, "project.db"+suffix)
		if !pathExists(src) {
			continue
		}
		dst := filepath.Join(aside, "project.db"+suffix)
		if err := os.Rename(src, dst); err != nil {
			rollback()
			return nil, fmt.Errorf("could not move %s aside: %w", src, err)
		}
		moved = append(moved, [2]string{src, dst})
		res.MovedAside = append(res.MovedAside, "project.db"+suffix)
	}
	tmp := filepath.Join(absDir, "project.db.restoring")
	if err := copyFile(filepath.Join(b.Dir, "project.db"), tmp, 0o644); err != nil {
		_ = os.Remove(tmp)
		rollback()
		return nil, fmt.Errorf("copy the backup into place: %w", err)
	}
	if err := os.Rename(tmp, filepath.Join(absDir, "project.db")); err != nil {
		_ = os.Remove(tmp)
		rollback()
		return nil, fmt.Errorf("put the restored database in place: %w", err)
	}

	if b.Manifest.WithBlobs {
		res.BlobsRestored = restoreMissingBlobs(ctx, filepath.Join(b.Dir, "blobs"), filepath.Join(absDir, "blobs"))
	}
	if opts.WithConfig {
		for _, f := range b.Manifest.Files {
			rel, ok := strings.CutPrefix(f.Path, "config/")
			if !ok {
				continue
			}
			live := filepath.Join(absDir, filepath.FromSlash(rel))
			if pathExists(live) {
				if err := copyFile(live, filepath.Join(aside, "config", filepath.FromSlash(rel)), 0o600); err != nil {
					return res, fmt.Errorf("database restored, but could not save current %s aside, so config was left as it is: %w", rel, err)
				}
			}
			if err := copyFile(filepath.Join(b.Dir, filepath.FromSlash(f.Path)), live, 0o600); err != nil {
				return res, fmt.Errorf("database restored, but restoring %s failed: %w", rel, err)
			}
			res.ConfigRestored = append(res.ConfigRestored, rel)
		}
	}
	return res, nil
}

func restoreMissingBlobs(ctx context.Context, srcBlobs, dstBlobs string) int {
	dec, err := zstd.NewReader(nil)
	if err != nil {
		return 0
	}
	defer dec.Close()
	restored := 0
	_ = filepath.WalkDir(srcBlobs, func(p string, d fs.DirEntry, walkErr error) error {
		if ctx.Err() != nil {
			return ctx.Err()
		}
		if walkErr != nil || d.IsDir() {
			return nil
		}
		hash, ok := strings.CutSuffix(d.Name(), ".zst")
		if !ok || !hashRE.MatchString(hash) {
			return nil
		}
		dst := blobFile(dstBlobs, hash)
		if pathExists(dst) {
			if data, err := os.ReadFile(dst); err == nil {
				if raw, dErr := dec.DecodeAll(data, nil); dErr == nil {
					sum := sha256.Sum256(raw)
					if hex.EncodeToString(sum[:]) == hash {
						return nil // live copy is good
					}
				}
			}
		}
		if err := copyFile(p, dst, 0o644); err == nil {
			restored++
		}
		return nil
	})
	return restored
}

// ---------------------------------------------------------------------------------------
// Automatic backups
// ---------------------------------------------------------------------------------------

// AutoBackupDisabled reports whether SOMA_AUTO_BACKUP turns automatic backups off.
func AutoBackupDisabled() bool {
	switch strings.ToLower(strings.TrimSpace(os.Getenv("SOMA_AUTO_BACKUP"))) {
	case "off", "0", "false", "no", "disabled":
		return true
	}
	return false
}

// MaybeAutoBackup takes a backup when automatic backups are enabled and the newest backup is
// older than AutoBackupInterval (or there is none). It returns the new backup's name, or ""
// when nothing was done. Callers run it in the background; it never panics on bad state.
func MaybeAutoBackup(ctx context.Context, somaDir, somaVersion string) (string, error) {
	if AutoBackupDisabled() {
		return "", nil
	}
	if newest, err := NewestBackup(somaDir); err == nil && newest != nil && time.Since(newest.CreatedAt) < AutoBackupInterval {
		return "", nil
	}
	res, err := CreateBackup(ctx, somaDir, BackupOptions{SomaVersion: somaVersion, Reason: "auto"})
	if res != nil {
		return res.Info.Name, err
	}
	return "", err
}

// backupBeforeUpgrade is called by Open just before a versioned migration changes
// PRAGMA user_version on a database that already holds data. It is best effort: a failure is
// reported on stderr and never stops the upgrade (the upgrade itself is transactional).
func backupBeforeUpgrade(ctx context.Context, db *sql.DB, somaDir string) {
	if AutoBackupDisabled() {
		return
	}
	var current int
	if err := db.QueryRowContext(ctx, `PRAGMA user_version`).Scan(&current); err != nil || current >= len(versionedMigrations) {
		return
	}
	var hasData bool
	if err := db.QueryRowContext(ctx, `SELECT EXISTS(SELECT 1 FROM runs)`).Scan(&hasData); err != nil || !hasData {
		return // brand-new database: nothing to lose
	}
	res, err := CreateBackup(ctx, somaDir, BackupOptions{
		Reason: "pre-upgrade", Suffix: fmt.Sprintf("pre-v%d", len(versionedMigrations)),
	})
	switch {
	case err != nil:
		fmt.Fprintf(os.Stderr, "soma: could not back up the database before upgrading its schema (%v); continuing with the upgrade\n", err)
	case res != nil:
		fmt.Fprintf(os.Stderr, "soma: backed up the database to %s before upgrading its schema\n", res.Info.Dir)
	}
}

// removeStaleStaging deletes leftovers of backups that were interrupted (for example because
// soma exited while an automatic backup was still running). They are never complete backups.
func removeStaleStaging(root string) {
	entries, err := os.ReadDir(root)
	if err != nil {
		return
	}
	for _, e := range entries {
		if !e.IsDir() || !strings.HasPrefix(e.Name(), ".tmp-") {
			continue
		}
		if info, err := e.Info(); err == nil && time.Since(info.ModTime()) > time.Hour {
			_ = os.RemoveAll(filepath.Join(root, e.Name()))
		}
	}
}
