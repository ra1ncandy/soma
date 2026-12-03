package memory

import (
	"context"
	"testing"

	"github.com/ra1ncandy/soma/internal/store"
)

func TestBuildReportJoinsMemoriesWithRunsAndOutcomes(t *testing.T) {
	svc, ctx := seedSelectStore(t)
	st := svc.store

	// Four runs: two had the invoice fact in the prompt, one of them over two epochs.
	for _, r := range []store.Run{
		{ID: "run-1", GoalSpec: "fix invoice rounding", Status: "completed", CreatedAt: 100},
		{ID: "run-2", GoalSpec: "fix invoice discount", Status: "completed", CreatedAt: 200},
		{ID: "run-3", GoalSpec: "write a haiku", Status: "completed", CreatedAt: 300},
		{ID: "run-4", GoalSpec: "port to java", Status: "failed", CreatedAt: 400},
	} {
		if err := st.CreateRun(ctx, r); err != nil {
			t.Fatalf("CreateRun %s: %v", r.ID, err)
		}
		if err := st.CreateBranch(ctx, store.Branch{ID: "br-" + r.ID, RunID: r.ID, Status: r.Status}); err != nil {
			t.Fatalf("CreateBranch %s: %v", r.ID, err)
		}
	}
	if err := st.RecordMemoryExposures(ctx, []store.MemoryExposure{
		{SnapshotID: "s1", MemoryID: "M-2-fact-invoice", RunID: "run-1", BranchID: "br-run-1", Kind: "fact", Rank: 2, Cosine: 0.41, CreatedAt: 110},
		{SnapshotID: "s1", MemoryID: "M-1-rule", RunID: "run-1", BranchID: "br-run-1", Kind: "rule", Rank: 1, CreatedAt: 110},
		{SnapshotID: "s2", MemoryID: "M-2-fact-invoice", RunID: "run-2", BranchID: "br-run-2", Kind: "fact", Rank: 1, Cosine: 0.38, CreatedAt: 210},
		{SnapshotID: "s3", MemoryID: "M-2-fact-invoice", RunID: "run-2", BranchID: "br-run-2", Epoch: 1, Kind: "fact", Rank: 1, Cosine: 0.38, CreatedAt: 220},
		// A memory left out on purpose is not a use.
		{SnapshotID: "s2", MemoryID: "M-5-fact-wal", RunID: "run-2", BranchID: "br-run-2", Arm: "withheld", Kind: "fact", CreatedAt: 210},
	}); err != nil {
		t.Fatal(err)
	}
	outcome := func(run, signal, source, detail string) {
		t.Helper()
		if err := st.RecordOutcome(ctx, store.RunOutcome{RunID: run, BranchID: "br-" + run, Signal: signal, Source: source, DetailJSON: detail}); err != nil {
			t.Fatal(err)
		}
	}
	outcome("run-1", store.OutcomeAttested, store.OutcomeSourceKernel, `{"status":"checked"}`)
	outcome("run-1", store.OutcomeApplied, store.OutcomeSourceWeb, "")
	outcome("run-2", store.OutcomeAttested, store.OutcomeSourceKernel, `{"status":"checked"}`)
	outcome("run-2", store.OutcomeAttested, store.OutcomeSourceKernel, `{"status":"failing"}`) // a later follow-up broke it
	outcome("run-3", store.OutcomeApplied, store.OutcomeSourceAuto, "")                        // soma ask applying by itself

	rep, err := svc.BuildReport(ctx, "")
	if err != nil {
		t.Fatal(err)
	}
	if rep.Active != 6 || rep.Proposed != 0 || rep.Retired != 0 {
		t.Errorf("node counts: active=%d proposed=%d retired=%d", rep.Active, rep.Proposed, rep.Retired)
	}
	if want := (Tally{Runs: 2, AppliedByOperator: 1, Checked: 1, Failing: 1}); rep.WithMemory != want {
		t.Errorf("with memory: got %+v want %+v", rep.WithMemory, want)
	}
	if want := (Tally{Runs: 2, Failing: 1}); rep.WithoutMemory != want {
		t.Errorf("without memory: got %+v want %+v (an automatic apply is not the operator's)", rep.WithoutMemory, want)
	}
	if len(rep.Memories) != 6 || rep.Memories[0].Node.ID != "M-2-fact-invoice" {
		t.Fatalf("the most used memory must come first, got %d memories, first %q", len(rep.Memories), rep.Memories[0].Node.ID)
	}
	top := rep.Memories[0]
	if top.Tally.Runs != 2 || top.Tally.Checked != 1 || top.Tally.Failing != 1 || top.LastUsed != 220 {
		t.Errorf("invoice fact: %+v last=%d (two epochs of one run are one use)", top.Tally, top.LastUsed)
	}
	if len(top.Uses) != 2 || top.Uses[0].RunID != "run-2" || top.Uses[1].Cosine != 0.41 {
		t.Errorf("uses must be newest first with their scores: %+v", top.Uses)
	}
	for _, m := range rep.Memories {
		if m.Node.ID == "M-5-fact-wal" && m.Tally.Runs != 0 {
			t.Errorf("a withheld memory was counted as used: %+v", m.Tally)
		}
	}

	// Retired and proposed memories are counted as such.
	if err := st.ArchiveMemoryNode(ctx, "M-3-fact-lasagna", 500); err != nil {
		t.Fatal(err)
	}
	if _, err := svc.Propose(ctx, ProposeRequest{ID: "M-7-proposed", Scope: "repo:x", Kind: "fact", Content: "from a web page", Status: "proposed", TrustTier: "untrusted_external"}); err != nil {
		t.Fatal(err)
	}
	rep, err = svc.BuildReport(ctx, "")
	if err != nil {
		t.Fatal(err)
	}
	if rep.Active != 5 || rep.Retired != 1 || rep.Proposed != 1 {
		t.Errorf("after archive and proposal: active=%d retired=%d proposed=%d", rep.Active, rep.Retired, rep.Proposed)
	}
	scoped, err := svc.BuildReport(ctx, "repo:x")
	if err != nil {
		t.Fatal(err)
	}
	if len(scoped.Memories) != 1 || scoped.WithMemory.Runs != 2 {
		t.Errorf("scoped report: %d memories, with-memory runs %d", len(scoped.Memories), scoped.WithMemory.Runs)
	}
}

func TestBuildReportEmptyStore(t *testing.T) {
	st, err := store.Open(t.TempDir())
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = st.Close() }()
	rep, err := NewService(st).BuildReport(context.Background(), "")
	if err != nil || len(rep.Memories) != 0 || rep.WithMemory.Runs != 0 {
		t.Fatalf("empty store: %+v err=%v", rep, err)
	}
}
