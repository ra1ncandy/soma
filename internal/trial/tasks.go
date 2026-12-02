// Package trial builds and checks replay tasks: frozen copies of work the operator accepted, each
// with its starting tree, its goal and a command that fails before the change and passes after
// it (RFC-0003 §4.2). Together they are a project's own benchmark. Building and verifying them
// costs no model calls.
package trial

import (
	"context"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"github.com/ra1ncandy/soma/internal/dag"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/workspace"
)

// Acceptance reasons recorded on a task.
const (
	AcceptedApplied    = "applied"    // an operator applied the branch (web button or /apply)
	AcceptedOracle     = "oracle"     // an external contract oracle passed
	AcceptedUnreviewed = "unreviewed" // nobody reviewed it; only with BuildOptions.IncludeUnreviewed
)

// BuildOptions controls which runs may become tasks.
type BuildOptions struct {
	// IncludeUnreviewed also takes completed runs nobody accepted, such as `soma ask` runs
	// that applied on their own. Their checks are the run's own, unreviewed work, so tasks built
	// this way measure less; it exists to see how much of a history could yield tasks at all.
	IncludeUnreviewed bool
}

// BuildReport says what Build did and why it passed over the rest.
type BuildReport struct {
	Considered int
	Built      []store.ReplayTask
	// Skipped counts branches by the reason no task was built from them.
	Skipped map[string]int
}

// Skip reasons.
const (
	SkipExists      = "already has a task"
	SkipNotDone     = "run did not complete"
	SkipNotAccepted = "not accepted by an operator or an oracle"
	SkipNoCheck     = "no recognised test or build passed after the last change"
	SkipNoTrees     = "no workspace checkpoints (older run, or workspace too large)"
	SkipNoChange    = "the run changed no files"
)

// Build scans finished branches and stores a replay task for each accepted one that has a
// usable check. It runs nothing: a task starts unverified until Verify has run its check.
func Build(ctx context.Context, st *store.Store, opts BuildOptions) (BuildReport, error) {
	rep := BuildReport{Skipped: map[string]int{}}
	runs, err := st.ListRuns(ctx)
	if err != nil {
		return rep, err
	}
	for _, run := range runs {
		branches, err := st.ListBranches(ctx, run.ID)
		if err != nil {
			return rep, err
		}
		for _, br := range branches {
			rep.Considered++
			task, skip, err := buildOne(ctx, st, run, br, opts)
			if err != nil {
				return rep, fmt.Errorf("branch %s: %w", br.ID, err)
			}
			if skip != "" {
				rep.Skipped[skip]++
				continue
			}
			added, err := st.AddReplayTask(ctx, task)
			if err != nil {
				return rep, err
			}
			if added {
				rep.Built = append(rep.Built, task)
			} else {
				rep.Skipped[SkipExists]++
			}
		}
	}
	return rep, nil
}

func buildOne(ctx context.Context, st *store.Store, run store.Run, br store.Branch, opts BuildOptions) (store.ReplayTask, string, error) {
	if has, err := st.HasReplayTaskForBranch(ctx, br.ID); err != nil {
		return store.ReplayTask{}, "", err
	} else if has {
		return store.ReplayTask{}, SkipExists, nil
	}
	if br.Status != string(dag.StatusCompleted) {
		return store.ReplayTask{}, SkipNotDone, nil
	}
	att, err := dag.Attest(ctx, st, br.ID)
	if err != nil {
		return store.ReplayTask{}, "", err
	}
	acceptance, err := acceptanceOf(ctx, st, br.ID, att, opts)
	if err != nil {
		return store.ReplayTask{}, "", err
	}
	if acceptance == "" {
		return store.ReplayTask{}, SkipNotAccepted, nil
	}
	if att.Status == dag.AttestNoChanges {
		return store.ReplayTask{}, SkipNoChange, nil
	}
	if att.Check == nil || !att.Check.Recognised || att.Check.ExitMasked || att.Check.ExitCode != 0 {
		return store.ReplayTask{}, SkipNoCheck, nil
	}
	start, sErr := st.GetCheckpoint(ctx, br.ID, "")
	latest, lErr := st.LatestCheckpoint(ctx, br.ID)
	if sErr != nil || lErr != nil {
		return store.ReplayTask{}, SkipNoTrees, nil
	}
	if start.ManifestHash == latest.ManifestHash {
		return store.ReplayTask{}, SkipNoChange, nil
	}
	base, bErr := workspace.LoadCheckpoint(st.Blobs(), start.ManifestHash)
	accepted, aErr := workspace.LoadCheckpoint(st.Blobs(), latest.ManifestHash)
	if bErr != nil || aErr != nil {
		return store.ReplayTask{}, SkipNoTrees, nil
	}
	var pinned []string
	for _, p := range workspace.ChangedPaths(base, accepted) {
		if _, kept := accepted[p]; kept && IsTestFile(p) {
			pinned = append(pinned, p)
		}
	}
	sort.Strings(pinned)
	pinnedJSON, _ := json.Marshal(pinned)
	if pinned == nil {
		pinnedJSON = []byte("[]")
	}
	sum := sha256.Sum256([]byte(br.ID))
	return store.ReplayTask{
		ID:               "rt_" + hex.EncodeToString(sum[:6]),
		Scope:            dag.WorkspaceScopeKey(run.WorkspacePath),
		SourceRunID:      run.ID,
		SourceBranchID:   br.ID,
		Goal:             run.GoalSpec,
		BaseManifest:     start.ManifestHash,
		AcceptedManifest: latest.ManifestHash,
		CheckCommand:     att.Check.Command,
		PinnedJSON:       string(pinnedJSON),
		Acceptance:       acceptance,
		Status:           store.ReplayTaskUnverified,
	}, "", nil
}

// acceptanceOf says why a branch counts as accepted, or "" when it does not. An operator's
// apply and a passing external oracle count; soma applying on its own does not.
func acceptanceOf(ctx context.Context, st *store.Store, branchID string, att dag.Attestation, opts BuildOptions) (string, error) {
	outs, err := st.ListOutcomes(ctx, branchID)
	if err != nil {
		return "", err
	}
	for _, o := range outs {
		if o.Signal == store.OutcomeApplied && (o.Source == store.OutcomeSourceWeb || o.Source == store.OutcomeSourceREPL) {
			return AcceptedApplied + ":" + o.Source, nil
		}
	}
	if att.Status == dag.AttestVerified {
		return AcceptedOracle, nil
	}
	if opts.IncludeUnreviewed {
		return AcceptedUnreviewed, nil
	}
	return "", nil
}

// IsTestFile reports whether a workspace path looks like a test by the common conventions: a
// tests directory, or a test_ / _test / _spec / .test. / .spec. / FooTest name.
func IsTestFile(p string) bool {
	slash := filepath.ToSlash(p)
	for _, dir := range strings.Split(strings.ToLower(path.Dir(slash)), "/") {
		switch dir {
		case "test", "tests", "__tests__", "spec", "specs":
			return true
		}
	}
	base := path.Base(slash)
	lower := strings.ToLower(base)
	stem := strings.TrimSuffix(base, path.Ext(base))
	lstem := strings.ToLower(stem)
	return strings.HasPrefix(lower, "test_") || strings.HasSuffix(lstem, "_test") || strings.HasSuffix(lstem, "_spec") ||
		strings.Contains(lower, ".test.") || strings.Contains(lower, ".spec.") ||
		strings.HasSuffix(stem, "Test") || strings.HasSuffix(stem, "Tests")
}

// Runner executes a shell command in dir and returns its exit code and combined output. A
// timeout is reported as exit code -1; err is for a command that could not be started at all
// (for example no sandbox backend), which fails the verification instead of deciding it.
type Runner func(ctx context.Context, dir, command string, timeout time.Duration) (exitCode int, output string, err error)

// Baseline is what Verify measured: the check's result on the tree the run started from (with
// the run's own tests laid over it) and on the accepted tree.
type Baseline struct {
	BaseExit       int      `json:"base_exit"`
	AcceptedExit   int      `json:"accepted_exit"`
	Discriminating bool     `json:"discriminating"`
	Reason         string   `json:"reason,omitempty"`
	MissingPinned  []string `json:"missing_pinned,omitempty"`
	BaseTail       string   `json:"base_output_tail,omitempty"`
	AcceptedTail   string   `json:"accepted_output_tail,omitempty"`
}

// DefaultCheckTimeout bounds one run of a task's check.
const DefaultCheckTimeout = 5 * time.Minute

// Verify runs a task's check on both of its trees and records the result. The task becomes
// ready only when the check fails on the starting tree and passes on the accepted one: a check
// that passes on both says nothing about the change, and one that fails on the accepted tree
// cannot be reproduced here.
func Verify(ctx context.Context, st *store.Store, taskID string, run Runner, timeout time.Duration) (store.ReplayTask, Baseline, error) {
	var bl Baseline
	task, err := st.GetReplayTask(ctx, taskID)
	if err != nil {
		return task, bl, err
	}
	if run == nil {
		return task, bl, errors.New("trial: no runner to execute the check with")
	}
	if timeout <= 0 {
		timeout = DefaultCheckTimeout
	}
	var pinned []string
	_ = json.Unmarshal([]byte(task.PinnedJSON), &pinned)

	root := filepath.Join(st.SomaDir(), "replay-tmp")
	if err := os.MkdirAll(root, 0o755); err != nil {
		return task, bl, err
	}
	materialize := func(manifest string, overlay []string) (string, []string, error) {
		dir, err := os.MkdirTemp(root, task.ID+"-")
		if err != nil {
			return "", nil, err
		}
		if _, err := workspace.RestoreWorkspace(st.Blobs(), dir, manifest); err != nil {
			return dir, nil, err
		}
		var missing []string
		if len(overlay) > 0 {
			if missing, err = workspace.RestoreFiles(st.Blobs(), dir, task.AcceptedManifest, overlay); err != nil {
				return dir, missing, err
			}
		}
		return dir, missing, nil
	}

	baseDir, missing, err := materialize(task.BaseManifest, pinned)
	if baseDir != "" {
		defer func() { _ = os.RemoveAll(baseDir) }()
	}
	if err != nil {
		return task, bl, fmt.Errorf("restore starting tree: %w", err)
	}
	bl.MissingPinned = missing
	baseExit, baseOut, err := run(ctx, baseDir, task.CheckCommand, timeout)
	if err != nil {
		return task, bl, fmt.Errorf("run check on starting tree: %w", err)
	}

	accDir, _, err := materialize(task.AcceptedManifest, nil)
	if accDir != "" {
		defer func() { _ = os.RemoveAll(accDir) }()
	}
	if err != nil {
		return task, bl, fmt.Errorf("restore accepted tree: %w", err)
	}
	accExit, accOut, err := run(ctx, accDir, task.CheckCommand, timeout)
	if err != nil {
		return task, bl, fmt.Errorf("run check on accepted tree: %w", err)
	}

	bl.BaseExit, bl.AcceptedExit = baseExit, accExit
	bl.BaseTail, bl.AcceptedTail = tail(baseOut, 600), tail(accOut, 600)
	status := store.ReplayTaskRejected
	switch {
	case accExit != 0:
		bl.Reason = "the check does not pass on the accepted tree here (missing tool, network, or a flaky check)"
	case baseExit == 0:
		bl.Reason = "the check also passes on the starting tree, so it does not tell the change apart"
	default:
		bl.Discriminating = true
		status = store.ReplayTaskReady
	}
	raw, _ := json.Marshal(bl)
	if err := st.SetReplayTaskBaseline(ctx, task.ID, status, string(raw)); err != nil {
		return task, bl, err
	}
	task.Status, task.BaselineJSON = status, string(raw)
	return task, bl, nil
}

func tail(s string, n int) string {
	s = strings.TrimSpace(s)
	if len(s) <= n {
		return s
	}
	return "…" + s[len(s)-n:]
}
