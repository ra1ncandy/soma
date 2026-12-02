package dag

import (
	"context"
	"encoding/json"
	"os"
	"path/filepath"
	"sort"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/store"
)

// TestCompactReplay measures, on recorded arena attempts, how much smaller the conversation
// part of every request would have been with history compaction, without any model call. It
// rebuilds each attempt's log turn by turn and sums the size of the messages each call would
// have carried, with and without compaction.
//
//	SOMA_COMPACT_REPLAY=<run dir>[:<run dir>...] go test ./internal/dag/ -run TestCompactReplay -v
func TestCompactReplay(t *testing.T) {
	dirs := filepath.SplitList(os.Getenv("SOMA_COMPACT_REPLAY"))
	if len(dirs) == 0 {
		t.Skip("set SOMA_COMPACT_REPLAY to one or more arena run directories")
	}
	for _, dir := range dirs {
		verdicts, err := recordedVerdicts(dir)
		if err != nil {
			t.Fatalf("%s: %v", dir, err)
		}
		var full, lean int64
		attempts, calls := 0, 0
		type row struct {
			task       string
			full, lean int64
		}
		var rows []row
		for key := range verdicts {
			somaDir := filepath.Join(dir, "attempts", key.task, "soma-"+itoa(key.repeat), "workspace", ".soma")
			if _, sErr := os.Stat(somaDir); sErr != nil {
				continue
			}
			turns, rErr := recordedTurns(t, somaDir)
			if rErr != nil || len(turns) == 0 {
				continue
			}
			attempts++
			var aFull, aLean int64
			var log []compiler.LogEntry
			for _, entries := range turns {
				// The request for this turn carried everything logged before it.
				if len(log) > 0 {
					calls++
					frame := compiler.CompiledFrame{Structured: true, Layer2Entries: log}
					t.Setenv("SOMA_COMPACT_HISTORY", "")
					a, _ := json.Marshal(buildMessages(frame, false, false))
					t.Setenv("SOMA_COMPACT_HISTORY", "1")
					b, _ := json.Marshal(buildMessages(frame, false, false))
					aFull += int64(len(a))
					aLean += int64(len(b))
				}
				log = append(log, entries...)
			}
			full += aFull
			lean += aLean
			rows = append(rows, row{key.task, aFull, aLean})
		}
		if full == 0 {
			t.Logf("%s: no attempts found", filepath.Base(dir))
			continue
		}
		t.Logf("%s: %d attempts, %d calls: conversation bytes %.1f MB -> %.1f MB (%.1f%% smaller)",
			filepath.Base(dir), attempts, calls, float64(full)/1e6, float64(lean)/1e6, 100*float64(full-lean)/float64(full))
		sort.Slice(rows, func(i, j int) bool { return rows[i].full-rows[i].lean > rows[j].full-rows[j].lean })
		for i, r := range rows {
			if i == 8 {
				break
			}
			t.Logf("  %-32s %.2f MB -> %.2f MB (%.0f%%)", r.task, float64(r.full)/1e6, float64(r.lean)/1e6, 100*float64(r.full-r.lean)/float64(r.full))
		}
	}
}

func itoa(n int) string {
	b, _ := json.Marshal(n)
	return string(b)
}

// recordedTurns returns a recorded attempt's log entries, one slice per model turn, in order.
func recordedTurns(t *testing.T, somaDir string) ([][]compiler.LogEntry, error) {
	ctx := context.Background()
	tmp := filepath.Join(t.TempDir(), ".soma")
	if err := os.CopyFS(tmp, os.DirFS(somaDir)); err != nil {
		return nil, err
	}
	st, err := store.Open(tmp)
	if err != nil {
		return nil, err
	}
	defer func() { _ = st.Close() }()
	runs, err := st.ListRuns(ctx)
	if err != nil || len(runs) == 0 {
		return nil, err
	}
	branches, err := st.ListBranches(ctx, runs[0].ID)
	if err != nil || len(branches) == 0 {
		return nil, err
	}
	steps, err := st.ListBranchSteps(ctx, branches[0].ID)
	if err != nil {
		return nil, err
	}
	sort.SliceStable(steps, func(i, j int) bool { return steps[i].TurnIndex < steps[j].TurnIndex })
	var out [][]compiler.LogEntry
	for _, s := range steps {
		raw, gErr := st.Blobs().Get(s.EmittedBlobHash)
		if gErr != nil {
			return nil, gErr
		}
		var em EmittedPayload
		if err := json.Unmarshal(raw, &em); err != nil {
			return nil, err
		}
		out = append(out, em.ResultingLogEntries)
	}
	return out, nil
}
