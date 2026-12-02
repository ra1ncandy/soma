package memory

import (
	"context"
	"fmt"
	"path/filepath"
	"testing"

	"github.com/ra1ncandy/soma/internal/store"
)

const invoiceGoal = "The invoice total is wrong when a discount is applied; fix shop/invoice.py so totals match SPEC.md"

func seedSelectStore(t *testing.T) (*Service, context.Context) {
	t.Helper()
	ctx := context.Background()
	st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
	if err != nil {
		t.Fatalf("store.Open: %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })
	svc := NewService(st)
	for _, m := range []ProposeRequest{
		{ID: "M-1-rule", Kind: "rule", Content: "Deploys go through the release branch; never push to main directly"},
		{ID: "M-2-fact-invoice", Kind: "fact", Content: "shop/invoice.py rounds each line half up to the cent with Decimal, per SPEC.md"},
		{ID: "M-3-fact-lasagna", Kind: "fact", Content: "Grandma's lasagna recipe needs two hours in the oven"},
		{ID: "M-4-pref", Kind: "preference", Content: "The operator prefers tabs over spaces in Go files"},
		{ID: "M-5-fact-wal", Kind: "fact", Content: "The kv store WAL must be fsynced before acknowledging a write"},
		{ID: "M-6-grave", Kind: "negative_path", Content: "approach: rewrite in Rust | reason: out of scope"},
	} {
		m.Scope = "global"
		if _, err := svc.Propose(ctx, m); err != nil {
			t.Fatalf("Propose %s: %v", m.ID, err)
		}
	}
	return svc, ctx
}

func ids(sel []Selected) []string {
	out := make([]string, len(sel))
	for i, s := range sel {
		out[i] = s.Node.ID
	}
	return out
}

func TestSelectGatesFactsButKeepsStandingInstructions(t *testing.T) {
	svc, ctx := seedSelectStore(t)
	got, err := svc.Select(ctx, []string{"global"}, invoiceGoal, SelectPolicy{MaxTotal: 25})
	if err != nil {
		t.Fatalf("Select: %v", err)
	}
	want := []string{"M-1-rule", "M-2-fact-invoice", "M-4-pref"}
	if fmt.Sprint(ids(got)) != fmt.Sprint(want) {
		t.Fatalf("selected %v, want %v (store order: rule and preference always, only the fact about the goal)", ids(got), want)
	}
	for _, s := range got {
		if s.Node.ID == "M-2-fact-invoice" && s.Cosine < DefaultSimHashMinCosine {
			t.Fatalf("selected fact carries cosine %.3f below the threshold", s.Cosine)
		}
	}

	// Same store and goal must give the same selection: the prompt prefix depends on it.
	again, err := svc.Select(ctx, []string{"global"}, invoiceGoal, SelectPolicy{MaxTotal: 25})
	if err != nil || fmt.Sprint(ids(again)) != fmt.Sprint(want) {
		t.Fatalf("second selection %v err=%v, want %v", ids(again), err, want)
	}
}

func TestSelectUnrelatedGoalBringsNoFacts(t *testing.T) {
	svc, ctx := seedSelectStore(t)
	got, err := svc.Select(ctx, []string{"global"}, "Translate the onboarding email into Portuguese", SelectPolicy{MaxTotal: 25})
	if err != nil {
		t.Fatalf("Select: %v", err)
	}
	if want := []string{"M-1-rule", "M-4-pref"}; fmt.Sprint(ids(got)) != fmt.Sprint(want) {
		t.Fatalf("selected %v, want %v", ids(got), want)
	}
}

func TestSelectOffAndEmptyGoalKeepOldBehaviour(t *testing.T) {
	svc, ctx := seedSelectStore(t)
	all := []string{"M-1-rule", "M-2-fact-invoice", "M-3-fact-lasagna", "M-4-pref", "M-5-fact-wal"}

	off, err := svc.Select(ctx, []string{"global"}, invoiceGoal, SelectPolicy{MaxTotal: 25, Off: true})
	if err != nil || fmt.Sprint(ids(off)) != fmt.Sprint(all) {
		t.Fatalf("gate off: selected %v err=%v, want every memory and no graveyard entry", ids(off), err)
	}
	noGoal, err := svc.Select(ctx, []string{"global"}, "  ", SelectPolicy{MaxTotal: 25})
	if err != nil || fmt.Sprint(ids(noGoal)) != fmt.Sprint(all) {
		t.Fatalf("empty goal: selected %v err=%v, want every memory", ids(noGoal), err)
	}
}

func TestSelectCapsFactsAndThresholdCanBeDisabled(t *testing.T) {
	svc, ctx := seedSelectStore(t)
	for i := 0; i < 5; i++ {
		if _, err := svc.Propose(ctx, ProposeRequest{
			ID: fmt.Sprintf("M-7-invoice-%d", i), Scope: "global", Kind: "fact",
			Content: fmt.Sprintf("shop/invoice.py discount case %d: totals in SPEC.md are rounded per line", i),
		}); err != nil {
			t.Fatalf("Propose: %v", err)
		}
	}
	capped, err := svc.Select(ctx, []string{"global"}, invoiceGoal, SelectPolicy{MaxTotal: 25, MaxFacts: 2})
	if err != nil {
		t.Fatalf("Select: %v", err)
	}
	facts := 0
	for _, s := range capped {
		if s.Node.Kind == "fact" {
			facts++
		}
	}
	if facts != 2 {
		t.Fatalf("MaxFacts=2 selected %d facts: %v", facts, ids(capped))
	}

	// With the threshold disabled, any fact sharing a word with the goal may come in.
	loose, err := svc.Select(ctx, []string{"global"}, invoiceGoal, SelectPolicy{MaxTotal: 25, MaxFacts: -1, MinFactCosine: -1})
	if err != nil {
		t.Fatalf("Select: %v", err)
	}
	if len(loose) <= len(capped) {
		t.Fatalf("threshold off selected %d, not more than the capped %d", len(loose), len(capped))
	}
}

func TestPolicyFromEnv(t *testing.T) {
	t.Setenv("SOMA_MEMORY_GATE", "OFF")
	t.Setenv("SOMA_MEMORY_MIN_COSINE", "0.4")
	t.Setenv("SOMA_MEMORY_MAX_FACTS", "3")
	p := PolicyFromEnv(SelectPolicy{})
	if !p.Off || p.MinFactCosine != 0.4 || p.MaxFacts != 3 {
		t.Fatalf("PolicyFromEnv = %+v", p)
	}
	t.Setenv("SOMA_MEMORY_GATE", "")
	t.Setenv("SOMA_MEMORY_MIN_COSINE", "0")
	t.Setenv("SOMA_MEMORY_MAX_FACTS", "0")
	p = PolicyFromEnv(SelectPolicy{})
	if p.Off || p.MinFactCosine >= 0 || p.MaxFacts >= 0 {
		t.Fatalf("zero overrides should disable the threshold and the cap, got %+v", p)
	}
}
