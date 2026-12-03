package cli

import (
	"bufio"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"runtime"
	"strings"
	"time"

	"github.com/spf13/cobra"

	"github.com/ra1ncandy/soma/internal/crashlog"

	"github.com/ra1ncandy/soma/internal/sandbox"
	"github.com/ra1ncandy/soma/internal/store"
)

// errCheckFailed makes `soma doctor` exit non-zero. The report has already been printed, so
// the command silences cobra's own error line.
var errCheckFailed = errors.New("one or more checks failed")

const (
	statusOK   = "ok"
	statusWarn = "warn"
	statusFail = "fail"

	// stuckBranchAge is how long a branch may stay "running" without any update before doctor
	// reports it. Steps update the branch row, so an hour of silence is a dead or hung run.
	stuckBranchAge = time.Hour
	// staleBackupAge is when the newest backup is old enough to warn about.
	staleBackupAge = 72 * time.Hour
)

// doctorCheck is one line of the doctor report. For warn and fail, Message is one plain
// sentence that says what is wrong and the command or action that fixes it.
type doctorCheck struct {
	Name    string   `json:"name"`
	Status  string   `json:"status"`
	Message string   `json:"message"`
	Details []string `json:"details,omitempty"`
}

type doctorReport struct {
	Dir    string        `json:"dir"`
	Deep   bool          `json:"deep"`
	OK     bool          `json:"ok"`
	Checks []doctorCheck `json:"checks"`
}

// doctorSandboxProbe reports the active sandbox backend; tests replace it.
var doctorSandboxProbe = func() (string, bool) {
	if b := sandbox.NewManager().ActiveBackend(); b != nil {
		return b.Name(), true
	}
	return "", false
}

func newDoctorCmd() *cobra.Command {
	var dir string
	var deep, asJSON bool
	cmd := &cobra.Command{
		Use:   "doctor",
		Short: "Check the health of a soma project (read-only; never changes anything)",
		Long: `Check the database, blob store, schema version, sandbox, model accounts, stuck
branches, orphaned workspaces and backups of a project, and print one line per check.

doctor only reads: it opens the database read-only, never applies migrations, never deletes
anything and has no --fix mode. Every problem it reports names the command that fixes it.

--deep runs SQLite's full integrity_check and foreign_key_check and re-hashes every blob;
this can take a while on a large project.

Exit status is 0 when no check failed (warnings are fine) and 1 when a check failed.`,
		Args:          cobra.NoArgs,
		SilenceErrors: true,
		RunE: func(cmd *cobra.Command, _ []string) error {
			absDir, err := filepath.Abs(dir)
			if err != nil {
				return err
			}
			rep := runDoctor(cmd.Context(), absDir, deep)
			out := cmd.OutOrStdout()
			if asJSON {
				enc := json.NewEncoder(out)
				enc.SetIndent("", "  ")
				if err := enc.Encode(rep); err != nil {
					return err
				}
			} else {
				printDoctorReport(out, rep)
			}
			if !rep.OK {
				return errCheckFailed
			}
			return nil
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	cmd.Flags().BoolVar(&deep, "deep", false, "Run the full integrity check and re-hash every blob (slower)")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Print the report as JSON")
	return cmd
}

func printDoctorReport(out io.Writer, rep doctorReport) {
	fmt.Fprintf(out, "soma doctor: %s\n", filepath.Join(rep.Dir, ".soma"))
	width := 0
	for _, c := range rep.Checks {
		if len(c.Name) > width {
			width = len(c.Name)
		}
	}
	var warns, fails int
	for _, c := range rep.Checks {
		switch c.Status {
		case statusWarn:
			warns++
		case statusFail:
			fails++
		}
		fmt.Fprintf(out, "  %-4s  %-*s  %s\n", c.Status, width, c.Name, c.Message)
	}
	switch {
	case fails > 0:
		fmt.Fprintf(out, "%d check(s) failed, %d warning(s).\n", fails, warns)
	case warns > 0:
		fmt.Fprintf(out, "No check failed; %d warning(s).\n", warns)
	default:
		fmt.Fprintln(out, "All checks passed.")
	}
}

func runDoctor(ctx context.Context, absDir string, deep bool) doctorReport {
	somaDir := filepath.Join(absDir, ".soma")
	rep := doctorReport{Dir: absDir, Deep: deep}
	add := func(c doctorCheck) { rep.Checks = append(rep.Checks, c) }

	insp, dbCheck, schemaCheck := doctorDatabase(ctx, somaDir, deep)
	add(dbCheck)
	add(schemaCheck)
	if insp != nil {
		defer func() { _ = insp.Close() }()
	}
	add(doctorBlobs(ctx, somaDir, insp, deep))
	add(doctorSandbox())
	add(doctorAccounts(ctx, somaDir, insp))
	add(doctorStuckBranches(ctx, insp))
	add(doctorWorkspaces(ctx, somaDir, insp))
	add(doctorBackups(somaDir))
	add(doctorCrashReports(crashlog.DefaultDir(), time.Now()))

	rep.OK = true
	for _, c := range rep.Checks {
		if c.Status == statusFail {
			rep.OK = false
		}
	}
	return rep
}

func hasBackup(somaDir string) bool {
	b, err := store.NewestBackup(somaDir)
	return err == nil && b != nil
}

// restoreAdvice names the way out of a damaged database, depending on whether a backup exists.
func restoreAdvice(somaDir string) string {
	if hasBackup(somaDir) {
		return "stop soma and run `soma backup restore latest` (your current files are kept under .soma/backups/pre-restore-*)"
	}
	return "there is no backup, so stop soma, copy .soma/project.db somewhere safe, and try `sqlite3 project.db .recover | sqlite3 recovered.db` on the copy"
}

func doctorDatabase(ctx context.Context, somaDir string, deep bool) (*store.Inspector, doctorCheck, doctorCheck) {
	db := doctorCheck{Name: "database"}
	schema := doctorCheck{Name: "schema"}
	insp, err := store.OpenInspector(somaDir)
	if errors.Is(err, store.ErrNoDatabase) {
		db.Status = statusWarn
		db.Message = "There is no .soma/project.db here yet, so there is nothing to check; run `soma init --dir <project>` or point --dir at the project folder that holds .soma."
		schema.Status = statusWarn
		schema.Message = "No database to read a schema version from."
		return nil, db, schema
	}
	if err != nil {
		db.Status = statusFail
		db.Message = fmt.Sprintf("project.db cannot be opened (%v); check the file permissions on .soma/project.db, or %s.", err, restoreAdvice(somaDir))
		schema.Status = statusWarn
		schema.Message = "Schema version unknown because the database cannot be opened."
		return nil, db, schema
	}

	rep := insp.CheckIntegrity(ctx, deep)
	mode := "quick_check"
	if deep {
		mode = "integrity_check and foreign_key_check"
	}
	if rep.OK() {
		db.Status = statusOK
		db.Message = "opens read-only and passes " + mode
	} else {
		db.Status = statusFail
		db.Details = rep.Problems
		db.Message = fmt.Sprintf("project.db is damaged (%s); %s.", trimSentence(rep.Problems[0]), restoreAdvice(somaDir))
		schema.Status = statusWarn
		schema.Message = "Schema version not checked because the database is damaged."
		return insp, db, schema
	}

	v, err := insp.UserVersion(ctx)
	want := store.SchemaVersion()
	switch {
	case err != nil:
		schema.Status = statusFail
		schema.Message = "The schema version cannot be read (" + trimSentence(err.Error()) + "); run `soma doctor --deep` for detail."
	case v == want:
		schema.Status = statusOK
		schema.Message = fmt.Sprintf("version %d (current)", v)
	case v < want:
		schema.Status = statusWarn
		schema.Message = fmt.Sprintf("The database is at schema version %d and this soma expects %d; it upgrades itself, after taking a backup, the next time any soma command opens the project (for example `soma status`).", v, want)
	default:
		schema.Status = statusFail
		schema.Message = fmt.Sprintf("The database is at schema version %d, newer than this soma (%d) understands; install a newer soma, or restore an older backup with `soma backup restore <name>`.", v, want)
	}
	return insp, db, schema
}

func trimSentence(s string) string {
	s = strings.TrimSpace(strings.ReplaceAll(s, "\n", " "))
	s = strings.TrimRight(s, ".")
	if len(s) > 140 {
		s = s[:140] + "..."
	}
	return s
}

func doctorBlobs(ctx context.Context, somaDir string, insp *store.Inspector, deep bool) doctorCheck {
	c := doctorCheck{Name: "blobs"}
	if insp == nil {
		c.Status = statusWarn
		c.Message = "Blobs were not checked because the database could not be read."
		return c
	}
	rep := insp.VerifyBlobs(ctx, deep)
	for _, m := range rep.Missing {
		c.Details = append(c.Details, fmt.Sprintf("missing %s (referenced by %s)", m.Hash, m.Where))
	}
	for _, m := range rep.Corrupt {
		c.Details = append(c.Details, fmt.Sprintf("corrupt %s (%s)", m.Hash, m.Reason))
	}
	fixBlobs := "restore a backup made with `soma backup create --with-blobs` using `soma backup restore <name>` (this also rolls the database back to that backup), or accept that the affected steps cannot be replayed"
	switch {
	case rep.CorruptCount > 0 || rep.MissingCount > 0:
		c.Status = statusFail
		var parts []string
		if rep.MissingCount > 0 {
			parts = append(parts, fmt.Sprintf("%d referenced blob(s) are missing from .soma/blobs", rep.MissingCount))
		}
		if rep.CorruptCount > 0 {
			parts = append(parts, fmt.Sprintf("%d blob(s) fail their sha256 check", rep.CorruptCount))
		}
		c.Message = fmt.Sprintf("%s; %s.", strings.Join(parts, " and "), fixBlobs)
	case rep.Skipped != "":
		c.Status = statusWarn
		c.Message = "Part of the blob check could not run (" + trimSentence(rep.Skipped) + "); run `soma doctor --deep` for detail."
	case deep:
		c.Status = statusOK
		c.Message = fmt.Sprintf("%d blob file(s) re-hashed, %d referenced hash(es) present", rep.FilesHashed, rep.RowsChecked)
	default:
		c.Status = statusOK
		c.Message = fmt.Sprintf("%d recently referenced blob(s) present (run with --deep to re-hash every blob)", rep.RowsChecked)
	}
	return c
}

func doctorSandbox() doctorCheck {
	c := doctorCheck{Name: "sandbox"}
	if name, ok := doctorSandboxProbe(); ok {
		c.Status = statusOK
		c.Message = "backend available: " + name
		return c
	}
	c.Status = statusFail
	switch runtime.GOOS {
	case "linux":
		c.Message = "No sandbox backend is available, so agent shell tools refuse to run; install bubblewrap (for example `sudo apt install bubblewrap` or `sudo pacman -S bubblewrap`) and rerun `soma doctor`."
	case "darwin":
		c.Message = "No sandbox backend is available, so agent shell tools refuse to run; /usr/bin/sandbox-exec (Seatbelt) is missing or blocked on this Mac."
	default:
		c.Message = "No sandbox backend exists for this operating system, so agent shell tools refuse to run; run soma inside WSL2 on Windows."
	}
	return c
}

func doctorAccounts(ctx context.Context, somaDir string, insp *store.Inspector) doctorCheck {
	c := doctorCheck{Name: "accounts"}
	if insp == nil {
		c.Status = statusWarn
		c.Message = "Accounts were not checked because the database could not be read."
		return c
	}
	accounts, err := insp.Accounts(ctx)
	if err != nil {
		c.Status = statusWarn
		c.Message = "The accounts table could not be read (" + trimSentence(err.Error()) + "); run `soma doctor --deep`."
		return c
	}
	if len(accounts) == 0 {
		c.Status = statusWarn
		if os.Getenv("SOMA_API_BASE") != "" {
			c.Message = "No model account is stored yet, though SOMA_API_BASE is set; the first `soma ask` or `soma web` run records one, or add one now with `soma account add --id main --provider <name> --model <model> --mode metered`."
		} else {
			c.Message = "No model account is configured, so tasks cannot call a model; add one in `soma web` under Settings, or run `soma account add --id main --provider <name> --model <model> --mode metered`."
		}
		return c
	}
	nowMs := time.Now().UnixMilli()
	var cooling, over []string
	for _, a := range accounts {
		if a.CooldownUntil > nowMs {
			mins := (a.CooldownUntil - nowMs + 59_999) / 60_000
			cooling = append(cooling, fmt.Sprintf("%s (%d min left)", a.ID, mins))
		}
		if a.DailyBudget > 0 && a.DailySpent >= a.DailyBudget {
			over = append(over, fmt.Sprintf("%s ($%.2f of $%.2f)", a.ID, a.DailySpent, a.DailyBudget))
		}
	}
	switch {
	case len(over) > 0:
		c.Status = statusWarn
		c.Message = fmt.Sprintf("Account(s) over their daily budget today: %s; raise it with `soma account add --id <id> --provider <p> --model <m> --mode metered --daily-budget <usd>` or wait for the day to roll over.", strings.Join(over, ", "))
	case len(cooling) > 0:
		c.Status = statusWarn
		c.Message = fmt.Sprintf("Account(s) cooling down after provider errors: %s; they become usable again on their own, or add another with `soma account add`.", strings.Join(cooling, ", "))
	default:
		c.Status = statusOK
		c.Message = fmt.Sprintf("%d account(s) configured, none in cooldown or over budget", len(accounts))
	}
	return c
}

func doctorStuckBranches(ctx context.Context, insp *store.Inspector) doctorCheck {
	c := doctorCheck{Name: "branches"}
	if insp == nil {
		c.Status = statusWarn
		c.Message = "Branches were not checked because the database could not be read."
		return c
	}
	stuck, err := insp.StaleRunningBranches(ctx, time.Now().Add(-stuckBranchAge).Unix())
	if err != nil {
		c.Status = statusWarn
		c.Message = "The branches table could not be read (" + trimSentence(err.Error()) + ")."
		return c
	}
	if len(stuck) == 0 {
		c.Status = statusOK
		c.Message = "no branch is stuck in a running state"
		return c
	}
	first := stuck[0].ID
	ids := make([]string, 0, len(stuck))
	for _, b := range stuck {
		ids = append(ids, b.ID)
		c.Details = append(c.Details, fmt.Sprintf("%s (%s) last updated %s", b.ID, b.Label, time.Unix(b.UpdatedAt, 0).UTC().Format(time.RFC3339)))
	}
	if len(ids) > 3 {
		ids = append(ids[:3], fmt.Sprintf("and %d more", len(stuck)-3))
	}
	c.Status = statusWarn
	c.Message = fmt.Sprintf("%d branch(es) are marked running but have not changed for over an hour (%s); if no soma process is working on them, continue each with `soma resume %s` (use the other ids the same way).", len(stuck), strings.Join(ids, ", "), first)
	return c
}

func doctorWorkspaces(ctx context.Context, somaDir string, insp *store.Inspector) doctorCheck {
	c := doctorCheck{Name: "workspaces"}
	root := filepath.Join(somaDir, "workspaces")
	entries, err := os.ReadDir(root)
	if err != nil {
		if errors.Is(err, fs.ErrNotExist) {
			c.Status = statusOK
			c.Message = "no workspaces directory"
		} else {
			c.Status = statusWarn
			c.Message = "The workspaces directory cannot be read (" + trimSentence(err.Error()) + "); check its permissions."
		}
		return c
	}
	if insp == nil {
		c.Status = statusWarn
		c.Message = "Workspaces were not checked because the database could not be read."
		return c
	}
	known, err := insp.BranchIDs(ctx)
	if err != nil {
		c.Status = statusWarn
		c.Message = "The branches table could not be read (" + trimSentence(err.Error()) + ")."
		return c
	}
	var orphans []string
	var bytes int64
	total := 0
	for _, e := range entries {
		if !e.IsDir() {
			continue
		}
		total++
		if known[e.Name()] {
			continue
		}
		p := filepath.Join(root, e.Name())
		orphans = append(orphans, p)
		bytes += dirSize(p)
		c.Details = append(c.Details, p)
	}
	if len(orphans) == 0 {
		c.Status = statusOK
		c.Message = fmt.Sprintf("%d workspace(s), all belong to a branch", total)
		return c
	}
	c.Status = statusWarn
	c.Message = fmt.Sprintf("%d workspace folder(s) using %s belong to no branch (their task was deleted); `soma web` collects old ones automatically, or remove one yourself with `rm -r %s` after checking nothing in it is needed.",
		len(orphans), humanBytes(bytes), orphans[0])
	return c
}

func dirSize(root string) int64 {
	var n int64
	_ = filepath.WalkDir(root, func(_ string, d fs.DirEntry, err error) error {
		if err != nil || d.IsDir() {
			return nil
		}
		if info, iErr := d.Info(); iErr == nil {
			n += info.Size()
		}
		return nil
	})
	return n
}

// doctorCrashReports lists the crash reports soma left in dir during the last 7 days. They are
// written by internal/crashlog when a command dies from a panic, and never leave this machine.
func doctorCrashReports(dir string, now time.Time) doctorCheck {
	c := doctorCheck{Name: "crash reports", Status: statusOK}
	if dir == "" {
		c.Message = "the home directory is unknown, so no crash reports are kept"
		return c
	}
	reps := crashlog.List(dir, now.Add(-7*24*time.Hour))
	if len(reps) == 0 {
		c.Message = "none in the last 7 days (" + dir + ")"
		return c
	}
	c.Status = statusWarn
	c.Message = fmt.Sprintf("soma crashed %d time(s) in the last 7 days; the reports are in %s. Read one and attach it when you file an issue (nothing is uploaded).", len(reps), dir)
	for _, r := range reps {
		c.Details = append(c.Details, r.ModTime.UTC().Format("2006-01-02 15:04Z")+"  "+r.Path)
	}
	return c
}

func doctorBackups(somaDir string) doctorCheck {
	c := doctorCheck{Name: "backups"}
	list, err := store.ListBackups(somaDir)
	if err != nil {
		c.Status = statusWarn
		c.Message = "The backups directory cannot be read (" + trimSentence(err.Error()) + "); check .soma/backups permissions."
		return c
	}
	if len(list) == 0 {
		c.Status = statusWarn
		c.Message = "No backup exists yet; create one with `soma backup create` (soma web and soma daemon also take one daily unless SOMA_AUTO_BACKUP=off)."
		return c
	}
	newest, _ := store.NewestBackup(somaDir)
	age := time.Since(newest.CreatedAt)
	var damaged []string
	for _, b := range list {
		if b.Manifest == nil {
			damaged = append(damaged, b.Name)
		}
	}
	switch {
	case len(damaged) > 0:
		c.Status = statusWarn
		c.Message = fmt.Sprintf("Backup %s has no readable manifest; check it with `soma backup verify %s` and delete the folder if it is not needed.", damaged[0], damaged[0])
	case age > staleBackupAge:
		c.Status = statusWarn
		c.Message = fmt.Sprintf("The newest backup is %s old; create a fresh one with `soma backup create`.", humanAge(age))
	default:
		c.Status = statusOK
		c.Message = fmt.Sprintf("newest backup %s is %s old (%d kept)", newest.Name, humanAge(age), len(list))
	}
	return c
}

func humanAge(d time.Duration) string {
	switch {
	case d < time.Minute:
		return "under a minute"
	case d < time.Hour:
		return fmt.Sprintf("%d min", int(d.Minutes()))
	case d < 48*time.Hour:
		return fmt.Sprintf("%d h", int(d.Hours()))
	default:
		return fmt.Sprintf("%d days", int(d.Hours()/24))
	}
}

func humanBytes(n int64) string {
	const unit = 1024
	if n < unit {
		return fmt.Sprintf("%d B", n)
	}
	div, exp := int64(unit), 0
	for m := n / unit; m >= unit; m /= unit {
		div *= unit
		exp++
	}
	return fmt.Sprintf("%.1f %ciB", float64(n)/float64(div), "KMGTPE"[exp])
}

// ---------------------------------------------------------------------------------------
// soma backup
// ---------------------------------------------------------------------------------------

func requireSomaDir(absDir string) (string, error) {
	somaDir := filepath.Join(absDir, ".soma")
	if fi, err := os.Stat(somaDir); err != nil || !fi.IsDir() {
		return "", fmt.Errorf("no .soma directory in %s; use --dir to point at the project folder", absDir)
	}
	return somaDir, nil
}

func newBackupCmd() *cobra.Command {
	root := &cobra.Command{
		Use:   "backup",
		Short: "Back up, verify and restore soma's state (.soma/project.db and config)",
		Long: `Backups live in .soma/backups/<UTC timestamp>/ and hold a consistent copy of
project.db (taken with SQLite's online VACUUM INTO, safe while soma is running), the small
config files from .soma (harness.json, mcp.yaml, triggers.yaml, skills and so on) and a
manifest.json with sizes and sha256 checksums. The blob store is large and content-addressed,
so it is only included with --with-blobs. Workspaces are never included.

soma web and soma daemon start take a backup in the background when the newest is older
than 24 hours; set SOMA_AUTO_BACKUP=off to disable that.`,
	}
	root.AddCommand(newBackupCreateCmd(), newBackupListCmd(), newBackupVerifyCmd(), newBackupRestoreCmd())
	return root
}

func newBackupCreateCmd() *cobra.Command {
	var dir string
	var withBlobs bool
	var keep int
	cmd := &cobra.Command{
		Use:   "create",
		Short: "Take a backup now and verify it",
		Args:  cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			absDir, err := filepath.Abs(dir)
			if err != nil {
				return err
			}
			somaDir, err := requireSomaDir(absDir)
			if err != nil {
				return err
			}
			if keep < 1 {
				return errors.New("--keep must be at least 1")
			}
			out := cmd.OutOrStdout()
			res, err := store.CreateBackup(cmd.Context(), somaDir, store.BackupOptions{
				WithBlobs: withBlobs, Keep: keep, SomaVersion: CurrentVersion(), Reason: "manual",
			})
			if res != nil {
				fmt.Fprintf(out, "Backup %s\n  location: %s\n  size:     %s (database + config%s)\n",
					res.Info.Name, res.Info.Dir, humanBytes(res.Info.SizeBytes), map[bool]string{true: " + blobs", false: ""}[withBlobs])
				if res.Verification.OK() {
					fmt.Fprintln(out, "  check:    ok (files match their checksums; database passes quick_check)")
				}
				printPruneResult(out, res)
			}
			if err != nil {
				if errors.Is(err, store.ErrNoDatabase) {
					return errors.New("there is no .soma/project.db to back up yet")
				}
				return err
			}
			return nil
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	cmd.Flags().BoolVar(&withBlobs, "with-blobs", false, "Also copy the blob store (can be large)")
	cmd.Flags().IntVar(&keep, "keep", store.DefaultKeepBackups, "Keep this many newest good backups and delete older ones")
	return cmd
}

func printPruneResult(out io.Writer, res *store.BackupResult) {
	if len(res.Pruned) > 0 {
		fmt.Fprintf(out, "  removed %d old backup(s): %s\n", len(res.Pruned), strings.Join(res.Pruned, ", "))
	}
	for _, n := range res.PruneKept {
		fmt.Fprintf(out, "  kept %s although it is past the retention limit: %s\n", n.Name, n.Reason)
	}
}

func newBackupListCmd() *cobra.Command {
	var dir string
	cmd := &cobra.Command{
		Use:   "list",
		Short: "List backups, newest last",
		Args:  cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			absDir, err := filepath.Abs(dir)
			if err != nil {
				return err
			}
			somaDir, err := requireSomaDir(absDir)
			if err != nil {
				return err
			}
			list, err := store.ListBackups(somaDir)
			if err != nil {
				return err
			}
			out := cmd.OutOrStdout()
			if len(list) == 0 {
				fmt.Fprintln(out, "No backups yet. Create one with: soma backup create")
				return nil
			}
			fmt.Fprintf(out, "%-26s  %-20s  %-10s  %-6s  %-6s  %s\n", "NAME", "CREATED (UTC)", "SIZE", "BLOBS", "SCHEMA", "NOTE")
			for _, b := range list {
				if b.Manifest == nil {
					fmt.Fprintf(out, "%-26s  %-20s  %-10s  %-6s  %-6s  %s\n", b.Name, b.CreatedAt.Format("2006-01-02 15:04:05"), "?", "?", "?", "DAMAGED: "+b.Problem)
					continue
				}
				note := b.Manifest.Reason
				if v := store.VerifyBackup(cmd.Context(), somaDir, b.Name, false); !v.OK() {
					note = "DAMAGED: " + v.Problems[0]
				}
				blobs := "no"
				if b.Manifest.WithBlobs {
					blobs = "yes"
				}
				fmt.Fprintf(out, "%-26s  %-20s  %-10s  %-6s  %-6d  %s\n", b.Name, b.CreatedAt.Format("2006-01-02 15:04:05"),
					humanBytes(b.SizeBytes), blobs, b.Manifest.SchemaVersion, note)
			}
			return nil
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	return cmd
}

func newBackupVerifyCmd() *cobra.Command {
	var dir string
	var deep bool
	cmd := &cobra.Command{
		Use:   "verify <name|latest>",
		Short: "Check a backup's checksums and database integrity",
		Long: `Verify checks that every file in the backup matches the size and sha256 in its
manifest and that the database copy passes SQLite's quick_check. With --deep it runs the full
integrity_check and foreign_key_check and re-hashes every blob stored in the backup.
Exit status is 1 when the backup is damaged.`,
		Args:          cobra.ExactArgs(1),
		SilenceErrors: true,
		RunE: func(cmd *cobra.Command, args []string) error {
			absDir, err := filepath.Abs(dir)
			if err != nil {
				return err
			}
			somaDir, err := requireSomaDir(absDir)
			if err != nil {
				return err
			}
			v := store.VerifyBackup(cmd.Context(), somaDir, args[0], deep)
			out := cmd.OutOrStdout()
			if v.OK() {
				mode := "quick check"
				if deep {
					mode = "deep check"
				}
				fmt.Fprintf(out, "Backup %s is intact (%s passed).\n", v.Name, mode)
				return nil
			}
			fmt.Fprintf(out, "Backup %s is NOT intact:\n", v.Name)
			for _, p := range v.Problems {
				fmt.Fprintf(out, "  - %s\n", p)
			}
			fmt.Fprintln(out, "Do not restore it. Use an older backup (`soma backup list`) or take a new one with `soma backup create`.")
			return errCheckFailed
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	cmd.Flags().BoolVar(&deep, "deep", false, "Run the full integrity check and re-hash blobs")
	return cmd
}

func newBackupRestoreCmd() *cobra.Command {
	var dir string
	var yes, withConfig bool
	cmd := &cobra.Command{
		Use:   "restore <name|latest>",
		Short: "Replace project.db with a backup (the current one is kept)",
		Long: `Restore verifies the backup first, then moves the current project.db (and its -wal
and -shm files) into .soma/backups/pre-restore-<timestamp>/ - nothing is deleted - and copies
the backup's database into place. If the backup includes blobs, missing or corrupt blobs in
.soma/blobs are restored from it. Add --with-config to also restore harness.json, skills and
the other config files (the current ones are copied into the pre-restore folder first).

Stop soma web, soma daemon and any running task before restoring: restore refuses to run
while another process has project.db open.`,
		Args: cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			absDir, err := filepath.Abs(dir)
			if err != nil {
				return err
			}
			somaDir, err := requireSomaDir(absDir)
			if err != nil {
				return err
			}
			b, err := store.ResolveBackup(somaDir, args[0])
			if err != nil {
				return err
			}
			out := cmd.OutOrStdout()
			if !yes {
				fmt.Fprintf(out, "Restore backup %s (created %s) into %s?\n", b.Name, b.CreatedAt.Format("2006-01-02 15:04:05 UTC"), somaDir)
				fmt.Fprintln(out, "The current project.db will be moved to .soma/backups/pre-restore-<timestamp>/, not deleted.")
				fmt.Fprint(out, "Type 'yes' to continue: ")
				line, _ := bufio.NewReader(cmd.InOrStdin()).ReadString('\n')
				if a := strings.ToLower(strings.TrimSpace(line)); a != "yes" && a != "y" {
					fmt.Fprintln(out, "Cancelled; nothing was changed.")
					return nil
				}
			}
			res, err := store.RestoreBackup(cmd.Context(), somaDir, b.Name, store.RestoreOptions{WithConfig: withConfig})
			if err != nil {
				return err
			}
			fmt.Fprintf(out, "Restored backup %s.\n  previous database kept in: %s\n", res.Backup, res.PreRestoreDir)
			if res.BlobsRestored > 0 {
				fmt.Fprintf(out, "  blobs restored: %d\n", res.BlobsRestored)
			}
			if len(res.ConfigRestored) > 0 {
				fmt.Fprintf(out, "  config restored: %s\n", strings.Join(res.ConfigRestored, ", "))
			}
			fmt.Fprintln(out, "Start soma again; run `soma doctor` to confirm.")
			return nil
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	cmd.Flags().BoolVar(&yes, "yes", false, "Do not ask for confirmation")
	cmd.Flags().BoolVar(&withConfig, "with-config", false, "Also restore harness.json, skills and other config files from the backup")
	return cmd
}

// startAutoBackup takes a backup in the background when the newest one is older than 24 hours.
// It never blocks or fails startup: errors become a single log line on w (stderr).
func startAutoBackup(somaDir string, w io.Writer) {
	if store.AutoBackupDisabled() {
		return
	}
	go func() {
		defer func() {
			if r := recover(); r != nil {
				fmt.Fprintf(w, "soma: automatic backup skipped (%v)\n", r)
			}
		}()
		name, err := store.MaybeAutoBackup(context.Background(), somaDir, CurrentVersion())
		switch {
		case err != nil:
			fmt.Fprintf(w, "soma: automatic backup problem: %v\n", err)
		case name != "":
			fmt.Fprintf(w, "soma: automatic backup %s saved in %s\n", name, store.BackupsDir(somaDir))
		}
	}()
}
