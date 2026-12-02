package dag

import (
	"fmt"
	"os"
	"path/filepath"
	"sync"
	"time"
)

// staleRunTmpAge is how old an abandoned run /tmp directory must be before a later run sweeps it.
const staleRunTmpAge = 24 * time.Hour

// runTmpDirs holds the host directories bound over /tmp inside the command sandbox. Every command
// of one run gets the same directory, so a script written by one call can be run by the next.
// Runs never share one: the key is the run id (the branch workspace when a call carries none).
// It is a pointer on the tool runner so delegated children, which copy the runner, share their
// parent's directories.
type runTmpDirs struct {
	mu   sync.Mutex
	dirs map[string]string
}

// runTmpInit guards the lazy creation of LocalToolRunner.tmp for runners built as struct literals.
var runTmpInit sync.Mutex

func (r *LocalToolRunner) tmpDirs() *runTmpDirs {
	runTmpInit.Lock()
	defer runTmpInit.Unlock()
	if r.tmp == nil {
		r.tmp = &runTmpDirs{dirs: map[string]string{}}
	}
	return r.tmp
}

// sandboxTmp returns the host directory to bind as /tmp for call's run, creating it on first use.
// It returns "" when the directory cannot be made, which leaves the sandbox with its empty
// per-command /tmp rather than failing the command.
func (r *LocalToolRunner) sandboxTmp(call ToolCall) string {
	if r.Sandbox == nil {
		return ""
	}
	key := call.RunID
	if key == "" {
		key = "ws:" + call.WorkspaceDir
	}
	t := r.tmpDirs()
	t.mu.Lock()
	defer t.mu.Unlock()
	if dir, ok := t.dirs[key]; ok {
		if _, err := os.Stat(dir); err == nil {
			// Keep a long run's directory from looking abandoned to the sweep below.
			now := time.Now()
			_ = os.Chtimes(dir, now, now)
			return dir
		}
	}
	parent := filepath.Join(os.TempDir(), fmt.Sprintf("soma-runtmp-%d", os.Getuid()))
	if err := os.MkdirAll(parent, 0o700); err != nil {
		return ""
	}
	// The parent has a predictable name in a shared directory. Another user could have made it
	// first, or made it a symlink, and the run directories inside it are bound into the sandbox, so
	// use it only when it is a real directory this user can lock down.
	if info, err := os.Lstat(parent); err != nil || !info.IsDir() || os.Chmod(parent, 0o700) != nil {
		return ""
	}
	// A process that exits without closing its runner (a one-shot CLI run) leaves its directory
	// behind; the next run clears the ones nobody can still be using.
	sweepStaleRunTmp(parent)
	dir, err := os.MkdirTemp(parent, "run-")
	if err != nil {
		return ""
	}
	t.dirs[key] = dir
	return dir
}

// removeRunTmp deletes every directory this runner created.
func (r *LocalToolRunner) removeRunTmp() {
	if r.tmp == nil {
		return
	}
	r.tmp.mu.Lock()
	defer r.tmp.mu.Unlock()
	for key, dir := range r.tmp.dirs {
		_ = os.RemoveAll(dir)
		delete(r.tmp.dirs, key)
	}
}

func sweepStaleRunTmp(parent string) {
	entries, err := os.ReadDir(parent)
	if err != nil {
		return
	}
	for _, e := range entries {
		info, err := e.Info()
		if err == nil && time.Since(info.ModTime()) > staleRunTmpAge {
			_ = os.RemoveAll(filepath.Join(parent, e.Name()))
		}
	}
}
