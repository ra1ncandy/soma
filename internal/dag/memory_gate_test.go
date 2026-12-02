package dag_test

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/dag"
	"github.com/ra1ncandy/soma/internal/memory"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/workspace"
)

// runWithSeededMemory runs one mock task in a store holding a rule, a fact about the goal and an
// unrelated fact, and returns the store, the run and branch, and the first step's Layer 1.
func runWithSeededMemory(t *testing.T) (*store.Store, string, string, string) {
	t.Helper()
	ctx := context.Background()
	ws := t.TempDir()
	st, err := store.Open(filepath.Join(ws, ".soma"))
	if err != nil {
		t.Fatalf("store.Open: %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })
	if err := os.WriteFile(filepath.Join(ws, "README.md"), []byte("# demo\n"), 0o644); err != nil {
		t.Fatalf("WriteFile: %v", err)
	}
	_ = st.UpsertAccount(ctx, store.Account{
		ID: "gate_acc", Provider: "local", ModelID: "mock", BillingMode: "local", MaxConcurrent: 1,
	})
	memSvc := memory.NewService(st)
	for _, m := range []memory.ProposeRequest{
		{ID: "M-gate-rule", Kind: "rule", Content: "Deploys go through the release branch; never push to main directly"},
		{ID: "M-gate-related", Kind: "fact", Content: "For SOMA_CRC_7741 rpc_watchdog timeout failures, timeout_ms lives in config/timeout.yaml"},
		{ID: "M-gate-unrelated", Kind: "fact", Content: "Grandma's lasagna recipe needs two hours in the oven"},
	} {
		m.Scope = "global"
		if _, err := memSvc.Propose(ctx, m); err != nil {
			t.Fatalf("Propose %s: %v", m.ID, err)
		}
	}

	execDag := dag.NewExecutor(st, &dag.MockProvider{ModelName: "mock"}, nil, compiler.WorkerProfile())
	execDag.AccountIDs = []string{"gate_acc"}
	runID, brID, err := execDag.StartRun(ctx, dag.RunRequest{
		Title:         "memory-gate",
		WorkspacePath: ws,
		GoalSpec:      "Diagnose SOMA_CRC_7741 rpc_watchdog timeout_ms in config/timeout.yaml",
		AccountIDs:    []string{"gate_acc"},
	})
	if err != nil {
		t.Fatalf("StartRun: %v", err)
	}
	if res, err := execDag.ExecuteBranch(ctx, brID, 5); err != nil || res.Status != dag.StatusCompleted {
		t.Fatalf("ExecuteBranch: res=%+v err=%v", res, err)
	}
	steps, err := st.ListBranchSteps(ctx, brID)
	if err != nil || len(steps) == 0 {
		t.Fatalf("ListBranchSteps: %d steps err=%v", len(steps), err)
	}
	frame, err := compiler.ReconstructFrame(ctx, st, steps[0].ID, compiler.WorkerProfile())
	if err != nil {
		t.Fatalf("ReconstructFrame: %v", err)
	}
	return st, runID, brID, frame.Layer1
}

func TestLayer1HoldsOnlyRelevantFactsAndExposuresAreRecorded(t *testing.T) {
	ctx := context.Background()
	st, runID, brID, layer1 := runWithSeededMemory(t)

	for _, id := range []string{"M-gate-rule", "M-gate-related"} {
		if !strings.Contains(layer1, id) {
			t.Fatalf("Layer 1 is missing %s:\n%s", id, layer1)
		}
	}
	if strings.Contains(layer1, "M-gate-unrelated") {
		t.Fatalf("an unrelated fact reached Layer 1:\n%s", layer1)
	}

	exposures, err := st.ListMemoryExposures(ctx, runID)
	if err != nil {
		t.Fatalf("ListMemoryExposures: %v", err)
	}
	if len(exposures) != 2 {
		t.Fatalf("expected 2 exposures (the rule and the related fact), got %+v", exposures)
	}
	steps, _ := st.ListBranchSteps(ctx, brID)
	seen := map[string]store.MemoryExposure{}
	for _, x := range exposures {
		seen[x.MemoryID] = x
		if x.SnapshotID != steps[0].EpochSnapshotID || x.BranchID != brID || x.Arm != "exposed" {
			t.Fatalf("exposure not tied to the step's epoch snapshot: %+v (snapshot %s)", x, steps[0].EpochSnapshotID)
		}
	}
	// Selection keeps the store's order (by id), so the prompt bytes are stable.
	if seen["M-gate-related"].Rank != 1 || seen["M-gate-rule"].Rank != 2 {
		t.Fatalf("ranks should follow the store's id order, got %+v", exposures)
	}
	if seen["M-gate-related"].Cosine < memory.DefaultSimHashMinCosine {
		t.Fatalf("related fact recorded with cosine %.3f", seen["M-gate-related"].Cosine)
	}
}

func TestMemoryGateOffRestoresEveryMemory(t *testing.T) {
	t.Setenv("SOMA_MEMORY_GATE", "off")
	st, runID, _, layer1 := runWithSeededMemory(t)
	for _, id := range []string{"M-gate-rule", "M-gate-related", "M-gate-unrelated"} {
		if !strings.Contains(layer1, id) {
			t.Fatalf("with the gate off Layer 1 should hold %s:\n%s", id, layer1)
		}
	}
	if exposures, err := st.ListMemoryExposures(context.Background(), runID); err != nil || len(exposures) != 3 {
		t.Fatalf("expected 3 exposures with the gate off, got %d err=%v", len(exposures), err)
	}
}

func TestAppliedOutcomeIsRecordedAndDeletedWithItsRun(t *testing.T) {
	ctx := context.Background()
	st, runID, brID, _ := runWithSeededMemory(t)
	br, err := st.GetBranch(ctx, brID)
	if err != nil {
		t.Fatalf("GetBranch: %v", err)
	}
	rep := workspace.MergeReport{AddedFiles: []string{"a.txt"}, ModifiedFiles: []string{"b.txt", "c.txt"}}
	if err := workspace.RecordApplied(ctx, st, br, store.OutcomeSourceWeb, br.Status, rep); err != nil {
		t.Fatalf("RecordApplied: %v", err)
	}
	all, err := st.ListOutcomes(ctx, brID)
	if err != nil {
		t.Fatalf("ListOutcomes: %v", err)
	}
	// The run itself also left an "attested" outcome when it completed.
	var out []store.RunOutcome
	for _, o := range all {
		if o.Signal == store.OutcomeApplied {
			out = append(out, o)
		}
	}
	if len(out) != 1 {
		t.Fatalf("expected one applied outcome, got %+v", all)
	}
	o := out[0]
	if o.Signal != store.OutcomeApplied || o.Source != store.OutcomeSourceWeb || o.RunID != runID ||
		!strings.Contains(o.DetailJSON, `"modified":2`) || !strings.Contains(o.DetailJSON, `"branch_status":"completed"`) {
		t.Fatalf("unexpected outcome %+v", o)
	}

	if err := st.RecordOutcome(ctx, store.RunOutcome{BranchID: brID, Signal: store.OutcomeApplied}); err == nil {
		t.Fatalf("an outcome without a run must be refused")
	}

	if deleted, err := st.DeleteRun(ctx, runID); err != nil || !deleted {
		t.Fatalf("DeleteRun: deleted=%v err=%v", deleted, err)
	}
	if out, _ := st.ListOutcomes(ctx, brID); len(out) != 0 {
		t.Fatalf("outcomes outlived their run: %+v", out)
	}
	if exp, _ := st.ListMemoryExposures(ctx, runID); len(exp) != 0 {
		t.Fatalf("exposures outlived their run: %+v", exp)
	}
}
