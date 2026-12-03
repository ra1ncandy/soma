// Package crashlog leaves a local report on disk when soma dies from a panic or
// a Go fatal error, including ones raised in goroutines. Nothing is sent over the
// network, and reports contain only: soma version, Go version, OS/arch, the
// registered subcommand name, and the Go runtime's own crash output (panic value
// and stack). Command-line arguments, goals, environment variables and file
// contents are never written by this package.
package crashlog

import (
	"fmt"
	"os"
	"path/filepath"
	"runtime"
	"runtime/debug"
	"sort"
	"strings"
	"time"
)

const (
	// KeepReports is how many reports Install keeps; older ones are pruned.
	KeepReports = 20
	// headerEnd terminates the header; whatever follows came from the Go runtime.
	headerEnd = "--- runtime crash output ---\n"
	// staleHeaderOnly is how long a header-only file (a process that died via
	// os.Exit without cleanup, or is still running) is kept before pruning.
	staleHeaderOnly = 7 * 24 * time.Hour
)

// Report is one crash report on disk.
type Report struct {
	Path    string
	ModTime time.Time
}

// DefaultDir is ~/.soma/crashes (empty if the home directory is unknown).
func DefaultDir() string {
	home, err := os.UserHomeDir()
	if err != nil || home == "" {
		return ""
	}
	return filepath.Join(home, ".soma", "crashes")
}

// Install arms crash reporting for this process, writing to dir. The returned
// function must be called on every normal exit: it disarms reporting and removes
// the (then empty) report file. If anything cannot be set up, Install quietly
// does nothing and returns a no-op; crash reporting must never break a command.
func Install(dir, version, command string) (cleanup func()) {
	noop := func() {}
	if dir == "" {
		return noop
	}
	if err := os.MkdirAll(dir, 0o700); err != nil {
		return noop
	}
	prune(dir, KeepReports-1)
	name := fmt.Sprintf("%s-%d.log", time.Now().UTC().Format("20060102T150405Z"), os.Getpid())
	path := filepath.Join(dir, name)
	f, err := os.OpenFile(path, os.O_CREATE|os.O_EXCL|os.O_WRONLY, 0o600)
	if err != nil {
		return noop
	}
	header := fmt.Sprintf("soma crash report\nsoma: %s\ngo: %s\nplatform: %s/%s\ncommand: %s\ntime: %s\n%s",
		version, runtime.Version(), runtime.GOOS, runtime.GOARCH, sanitize(command),
		time.Now().UTC().Format(time.RFC3339), headerEnd)
	if _, err := f.WriteString(header); err != nil {
		_ = f.Close()
		_ = os.Remove(path)
		return noop
	}
	if err := debug.SetCrashOutput(f, debug.CrashOptions{}); err != nil {
		_ = f.Close()
		_ = os.Remove(path)
		return noop
	}
	return func() {
		_ = debug.SetCrashOutput(nil, debug.CrashOptions{})
		_ = f.Close()
		_ = os.Remove(path)
	}
}

// sanitize keeps a command name to a safe single line of plain characters.
func sanitize(s string) string {
	s = strings.Map(func(r rune) rune {
		if r < 0x20 || r > 0x7e {
			return '_'
		}
		return r
	}, s)
	if len(s) > 80 {
		s = s[:80]
	}
	return s
}

// HasCrashOutput reports whether the file at path holds runtime crash output
// (as opposed to only the header of a process that exited some other way).
func HasCrashOutput(path string) bool {
	b, err := os.ReadFile(path)
	if err != nil {
		return false
	}
	i := strings.Index(string(b), headerEnd)
	return i >= 0 && len(strings.TrimSpace(string(b[i+len(headerEnd):]))) > 0
}

// List returns real crash reports (with crash output) modified at or after
// since, newest first.
func List(dir string, since time.Time) []Report {
	var out []Report
	for _, r := range all(dir) {
		if r.ModTime.Before(since) || !HasCrashOutput(r.Path) {
			continue
		}
		out = append(out, r)
	}
	return out
}

func all(dir string) []Report {
	if dir == "" {
		return nil
	}
	ents, err := os.ReadDir(dir)
	if err != nil {
		return nil
	}
	var out []Report
	for _, e := range ents {
		if e.IsDir() || !strings.HasSuffix(e.Name(), ".log") {
			continue
		}
		info, err := e.Info()
		if err != nil {
			continue
		}
		out = append(out, Report{Path: filepath.Join(dir, e.Name()), ModTime: info.ModTime()})
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ModTime.After(out[j].ModTime) })
	return out
}

// prune keeps the newest keep reports and drops header-only leftovers older
// than a week. Header-only files may belong to a still-running soma, so they are
// not removed sooner.
func prune(dir string, keep int) {
	reps := all(dir)
	kept := 0
	for _, r := range reps {
		if !HasCrashOutput(r.Path) && time.Since(r.ModTime) > staleHeaderOnly {
			_ = os.Remove(r.Path)
			continue
		}
		kept++
		if kept > keep {
			_ = os.Remove(r.Path)
		}
	}
}

// NoticeNewest returns the newest crash report not yet announced, and records
// that it has been announced, so the user is told once on the next soma run.
func NoticeNewest(dir string) (string, bool) {
	reps := List(dir, time.Now().Add(-7*24*time.Hour))
	if len(reps) == 0 {
		return "", false
	}
	marker := filepath.Join(dir, ".announced")
	if b, err := os.ReadFile(marker); err == nil && strings.TrimSpace(string(b)) == filepath.Base(reps[0].Path) {
		return "", false
	}
	_ = os.WriteFile(marker, []byte(filepath.Base(reps[0].Path)+"\n"), 0o600)
	return reps[0].Path, true
}
