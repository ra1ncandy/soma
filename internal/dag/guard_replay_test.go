package dag

import (
	"bufio"
	"context"
	"encoding/json"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/vmem"
)

// TestGuardReplay runs the completion guard, as built, over recorded arena attempts and reports
// how often it would have sent a run back, split by whether the attempt passed its grader. It
// measures the guard's precision without any model call; it cannot say what the model would have
// done with the extra turn.
//
//	SOMA_GUARD_REPLAY=~/.local/share/soma-arena/suite-haiku-default-2026-11-29 \
//	    go test ./internal/dag/ -run TestGuardReplay -v
//
// The variable takes one or more run directories (those written by `soma arena run --keep`),
// separated by the path list separator.
func TestGuardReplay(t *testing.T) {
	dirs := filepath.SplitList(os.Getenv("SOMA_GUARD_REPLAY"))
	if len(dirs) == 0 {
		t.Skip("set SOMA_GUARD_REPLAY to one or more arena run directories")
	}
	type tally struct{ attempts, fired int }
	for _, dir := range dirs {
		passed, err := recordedVerdicts(dir)
		if err != nil {
			t.Fatalf("%s: %v", dir, err)
		}
		counts := map[bool]*tally{true: {}, false: {}}
		byReason := map[string]map[bool][]string{}
		for key, ok := range passed {
			ws := filepath.Join(dir, "attempts", key.task, fmt.Sprintf("soma-%d", key.repeat), "workspace", ".soma")
			if _, sErr := os.Stat(ws); sErr != nil {
				continue
			}
			reason, rErr := replayGuard(t, ws)
			if rErr != nil {
				t.Logf("skip %s #%d: %v", key.task, key.repeat, rErr)
				continue
			}
			counts[ok].attempts++
			if reason != "" {
				counts[ok].fired++
				if byReason[reason] == nil {
					byReason[reason] = map[bool][]string{}
				}
				byReason[reason][ok] = append(byReason[reason][ok], fmt.Sprintf("%s#%d", key.task, key.repeat))
			}
		}
		t.Logf("%s: fires on %d of %d failed attempts and %d of %d passed attempts",
			filepath.Base(dir), counts[false].fired, counts[false].attempts, counts[true].fired, counts[true].attempts)
		reasons := make([]string, 0, len(byReason))
		for r := range byReason {
			reasons = append(reasons, r)
		}
		sort.Strings(reasons)
		for _, r := range reasons {
			for _, ok := range []bool{false, true} {
				names := byReason[r][ok]
				sort.Strings(names)
				t.Logf("  %-18s passed=%-5v %d: %s", r, ok, len(names), strings.Join(names, " "))
			}
		}
	}
}

type attemptKey struct {
	task   string
	repeat int
}

// recordedVerdicts reads which soma attempts of a run passed, from its report or its journal.
func recordedVerdicts(dir string) (map[attemptKey]bool, error) {
	type row struct {
		Task       string `json:"task"`
		Contestant string `json:"contestant"`
		Repeat     int    `json:"repeat"`
		Passed     bool   `json:"passed"`
	}
	out := map[attemptKey]bool{}
	add := func(r row) {
		if r.Contestant == "soma" {
			out[attemptKey{r.Task, r.Repeat}] = r.Passed
		}
	}
	if raw, err := os.ReadFile(filepath.Join(dir, "arena-report.json")); err == nil {
		var rep struct {
			Results []row `json:"results"`
		}
		if err := json.Unmarshal(raw, &rep); err != nil {
			return nil, err
		}
		for _, r := range rep.Results {
			add(r)
		}
		return out, nil
	}
	f, err := os.Open(filepath.Join(dir, "results.jsonl"))
	if err != nil {
		return nil, err
	}
	defer func() { _ = f.Close() }()
	sc := bufio.NewScanner(f)
	sc.Buffer(make([]byte, 0, 1<<20), 64<<20)
	for sc.Scan() {
		var r row
		if json.Unmarshal(sc.Bytes(), &r) == nil && r.Task != "" {
			add(r)
		}
	}
	return out, sc.Err()
}

// replayGuard feeds one recorded attempt's tool calls to a fresh guard and returns the reason it
// would have given at the attempt's final reply ("" when it would have let the run end). The
// attempt's state directory is copied first: opening a store may migrate it.
func replayGuard(t *testing.T, somaDir string) (string, error) {
	ctx := context.Background()
	tmp := filepath.Join(t.TempDir(), ".soma")
	if err := os.CopyFS(tmp, os.DirFS(somaDir)); err != nil {
		return "", err
	}
	st, err := store.Open(tmp)
	if err != nil {
		return "", err
	}
	defer func() { _ = st.Close() }()
	vm := vmem.NewManager(st)
	runs, err := st.ListRuns(ctx)
	if err != nil || len(runs) == 0 {
		return "", fmt.Errorf("no run recorded (%v)", err)
	}
	branches, err := st.ListBranches(ctx, runs[0].ID)
	if err != nil || len(branches) == 0 {
		return "", fmt.Errorf("no branch recorded (%v)", err)
	}
	steps, err := st.ListBranchSteps(ctx, branches[0].ID)
	if err != nil {
		return "", err
	}
	sort.SliceStable(steps, func(i, j int) bool { return steps[i].TurnIndex < steps[j].TurnIndex })
	const assumedBudget = 30 // the smallest turn budget any arena task has
	var g completionGuard
	for i, s := range steps {
		raw, gErr := st.Blobs().Get(s.EmittedBlobHash)
		if gErr != nil {
			return "", gErr
		}
		var em EmittedPayload
		if err := json.Unmarshal(raw, &em); err != nil {
			return "", err
		}
		final := ""
		for _, le := range em.ResultingLogEntries {
			if le.Kind != "turn" {
				continue
			}
			if le.ToolName == "" {
				final = le.Observation
				continue
			}
			outcome := le.Observation
			if le.PageID != "" {
				// A paged observation holds only the manifest; the exit status is in the page.
				if head, sErr := vm.Slice(ctx, le.PageID, 1, 3); sErr == nil {
					if k := strings.Index(head, "exit_code="); k >= 0 {
						outcome = head[k:]
					}
				}
			}
			g.observe(le.ToolName, le.ArgsJSON, outcome)
		}
		if i == len(steps)-1 && (em.Response.Done || len(em.Response.ToolCalls) == 0) {
			notice := g.check(final, assumedBudget-len(steps))
			for reason := range g.used {
				_ = notice
				return reason, nil
			}
		}
	}
	return "", nil
}

var _ fs.FS = os.DirFS(".")
