package arena

import (
	"context"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"testing"
)

func writeSequence(t *testing.T, root, id string, steps int) {
	t.Helper()
	files := map[string]string{}
	var names []string
	for i := 1; i <= steps; i++ {
		name := fmt.Sprintf("%02d-step", i)
		names = append(names, `"`+name+`"`)
		base := fmt.Sprintf("%s/steps/%s/", id, name)
		files[base+"task.json"] = fmt.Sprintf(`{"id":"%s.%s","goal":"Do step %d of the ledger work.","max_calls":20}`, id, name, i)
		files[base+"files/seed.txt"] = fmt.Sprintf("seed of step %d\n", i)
		files[base+"grader.py"] = "import os, sys\nok = os.path.exists(os.path.join(sys.argv[1], 'done.txt'))\nprint('PASS' if ok else 'FAIL: no done.txt')\nsys.exit(0 if ok else 1)\n"
		files[base+"solution/done.txt"] = "x\n"
		files[base+"case.md"] = fmt.Sprintf("note %d of %s\n", i, id)
	}
	files[id+"/sequence.json"] = fmt.Sprintf(`{"id":"%s","description":"test","steps":[%s]}`, id, strings.Join(names, ","))
	writePack(t, root, files)
}

// seenStep is what the fake agent found in its workspace when a step started.
type seenStep struct {
	task, arm string
	notes     []string // case notes saved in the store
	visits    int      // earlier steps whose store this one inherited
	leftover  bool     // a file the previous step's agent wrote is still there
	seed      string
}

// storeAgent stands in for soma: it reads and writes a private file under .soma the way soma
// uses its store, makes one model call per step (two without notes), and writes done.txt.
type storeAgent struct {
	mu   *sync.Mutex
	seen *[]seenStep
}

func (a storeAgent) Name() string    { return "fake" }
func (a storeAgent) Version() string { return "test" }
func (a storeAgent) Run(ctx context.Context, cfg RunConfig, task Task, dir string) (string, error) {
	s := seenStep{task: task.ID}
	if raw, err := os.ReadFile(filepath.Join(dir, ".soma", "notes.txt")); err == nil {
		s.notes = strings.Split(strings.TrimSpace(string(raw)), "\n")
	}
	if raw, err := os.ReadFile(filepath.Join(dir, ".soma", "visits")); err == nil {
		s.visits = len(raw)
	}
	_, err := os.Stat(filepath.Join(dir, "agent-wrote-this"))
	s.leftover = err == nil
	if raw, err := os.ReadFile(filepath.Join(dir, "seed.txt")); err == nil {
		s.seed = strings.TrimSpace(string(raw))
	}
	a.mu.Lock()
	*a.seen = append(*a.seen, s)
	a.mu.Unlock()

	calls := 2
	if len(s.notes) > 0 {
		calls = 1
	}
	for i := 0; i < calls; i++ {
		req, _ := http.NewRequestWithContext(ctx, http.MethodPost, cfg.ProxyBaseURL+"/chat/completions", strings.NewReader("{}"))
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			return "", err
		}
		_, _ = io.ReadAll(resp.Body)
		_ = resp.Body.Close()
	}
	_ = os.MkdirAll(filepath.Join(dir, ".soma"), 0o755)
	f, err := os.OpenFile(filepath.Join(dir, ".soma", "visits"), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
	if err != nil {
		return "", err
	}
	_, _ = f.WriteString("x")
	_ = f.Close()
	_ = os.WriteFile(filepath.Join(dir, "agent-wrote-this"), []byte("x"), 0o644)
	return "", os.WriteFile(filepath.Join(dir, "done.txt"), []byte("x"), 0o644)
}

func fakeAddMemory(_ context.Context, ws, kind, note string) error {
	if err := os.MkdirAll(filepath.Join(ws, ".soma"), 0o755); err != nil {
		return err
	}
	f, err := os.OpenFile(filepath.Join(ws, ".soma", "notes.txt"), os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
	if err != nil {
		return err
	}
	defer func() { _ = f.Close() }()
	_, err = f.WriteString(kind + ": " + note + "\n")
	return err
}

func longTestProxy(t *testing.T) *Proxy {
	t.Helper()
	up := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, `{"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":1}}`)
	}))
	t.Cleanup(up.Close)
	p, err := NewProxy(up.URL+"/v1", "k", Price{Input: 1, Output: 1}, 0)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = p.Close() })
	return p
}

// The three arms must differ in the store and in nothing else: every step starts from its own
// seed with the previous agent's files gone; off never inherits anything; kept inherits the
// store of the sequence's earlier steps and of no other sequence or repeat; case gets exactly
// the notes of the earlier steps on an otherwise empty store.
func TestLongitudinalArmsDifferOnlyInTheStore(t *testing.T) {
	if _, err := os.Stat("/usr/bin/python3"); err != nil {
		t.Skip("python3 not installed")
	}
	root := t.TempDir()
	writeSequence(t, root, "alpha", 3)
	writeSequence(t, root, "beta", 2)
	seqs, err := LoadSequences(root)
	if err != nil {
		t.Fatal(err)
	}
	if len(seqs) != 2 || seqs[0].ID != "alpha" || len(seqs[0].Steps) != 3 || seqs[0].Steps[1].Case != "note 2 of alpha" {
		t.Fatalf("loaded %+v", seqs)
	}
	if got := len(SequenceTasks(seqs)); got != 5 {
		t.Fatalf("SequenceTasks: %d", got)
	}

	var mu sync.Mutex
	var seen []seenStep
	var journal []LongResult
	r := &LongitudinalRunner{
		Proxy: longTestProxy(t), Config: RunConfig{Model: "m"}, Sequences: seqs,
		Arms: []string{ArmOff, ArmKept, ArmCase}, Repeats: 2, CaseKind: "fact",
		Agent: storeAgent{&mu, &seen}, AddMemory: fakeAddMemory,
		OnResult: func(res LongResult) { journal = append(journal, res) },
	}
	results, err := r.Run(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if want := 2 * 3 * (3 + 2); len(results) != want || len(journal) != want || len(seen) != want {
		t.Fatalf("got %d results, %d journalled, %d agent runs; want %d", len(results), len(journal), len(seen), want)
	}
	for i, res := range results {
		s := seen[i]
		step := res.Step
		if !res.Passed || s.task != res.Task {
			t.Fatalf("result %d: %+v seen %+v", i, res, s)
		}
		if s.leftover {
			t.Errorf("%s/%s step %d: the previous step's files were still in the workspace", res.Sequence, res.Arm, step)
		}
		if want := fmt.Sprintf("seed of step %d", step); s.seed != want {
			t.Errorf("%s/%s step %d started from %q, want %q", res.Sequence, res.Arm, step, s.seed, want)
		}
		wantVisits, wantNotes := 0, 0
		switch res.Arm {
		case ArmKept:
			wantVisits = step - 1
		case ArmCase:
			wantNotes = step - 1
		}
		if s.visits != wantVisits {
			t.Errorf("%s/%s step %d #%d inherited a store used %d time(s), want %d", res.Sequence, res.Arm, step, res.Repeat, s.visits, wantVisits)
		}
		if len(s.notes) != wantNotes {
			t.Errorf("%s/%s step %d #%d had notes %v, want %d", res.Sequence, res.Arm, step, res.Repeat, s.notes, wantNotes)
		}
		for j, n := range s.notes {
			if want := fmt.Sprintf("fact: note %d of %s", j+1, res.Sequence); n != want {
				t.Errorf("%s/case step %d note %d = %q, want %q", res.Sequence, step, j, n, want)
			}
		}
		wantCalls := 2
		if wantNotes > 0 {
			wantCalls = 1
		}
		if res.Usage.Calls != wantCalls {
			t.Errorf("%s/%s step %d: %d calls metered, want %d", res.Sequence, res.Arm, step, res.Usage.Calls, wantCalls)
		}
	}
	// The arm order rotates between repeats.
	if results[0].Arm != ArmOff || results[len(results)/2].Arm != ArmKept {
		t.Errorf("arm order: repeat 1 starts with %s, repeat 2 with %s", results[0].Arm, results[len(results)/2].Arm)
	}

	rep := LongReport{Arms: r.Arms, Results: results, Repeats: 2, CaseKind: "fact"}
	p := rep.Paired(ArmCase)
	// Later steps: alpha has 2, beta 1, twice each.
	if p.Pairs != 6 || p.Both != 6 || p.OnlyArm != 0 || p.OnlyOff != 0 || p.CallsDiff != -1 || p.MedianCallsRatio != 0.5 {
		t.Errorf("case vs off: %+v", p)
	}
	if k := rep.Paired(ArmKept); k.Pairs != 6 || k.CallsDiff != 0 {
		t.Errorf("kept vs off: %+v", k)
	}
	md := rep.Markdown()
	for _, want := range []string{"## Later steps (2 and up)", "| case | 6/6 (100%", "-1.0 (95% CI", "## Step 1", "| alpha | 3 | alpha.03-step | kept | 2 | pass |"} {
		if !strings.Contains(md, want) {
			t.Errorf("report lacks %q:\n%s", want, md)
		}
	}

	// Resuming with everything recorded makes no new attempt; with one sequence-arm missing a
	// step, that whole sequence is made again in that arm (its steps share a store).
	before := len(seen)
	r.Done, r.OnResult = results, nil
	if again, err := r.Run(context.Background()); err != nil || len(again) != len(results) || len(seen) != before {
		t.Fatalf("resume of a finished run made %d new attempts (err=%v)", len(seen)-before, err)
	}
	var partial []LongResult
	for _, res := range results {
		if !(res.Sequence == "alpha" && res.Arm == ArmKept && res.Repeat == 1 && res.Step == 3) {
			partial = append(partial, res)
		}
	}
	r.Done = partial
	if _, err := r.Run(context.Background()); err != nil || len(seen)-before != 3 {
		t.Fatalf("resume with one step missing made %d new attempts, want the sequence's 3 (err=%v)", len(seen)-before, err)
	}
}

func TestLoadSequencesRejectsBrokenOnes(t *testing.T) {
	root := t.TempDir()
	writeSequence(t, root, "alpha", 2)
	if err := os.Remove(filepath.Join(root, "alpha", "steps", "02-step", "case.md")); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadSequences(root); err == nil || !strings.Contains(err.Error(), "case.md") {
		t.Fatalf("a step without case.md must be rejected, got %v", err)
	}
	if err := os.WriteFile(filepath.Join(root, "alpha", "steps", "02-step", "case.md"), []byte(strings.Repeat("word ", 400)), 0o644); err != nil {
		t.Fatal(err)
	}
	if _, err := LoadSequences(root); err == nil || !strings.Contains(err.Error(), "characters") {
		t.Fatalf("an over-long note must be rejected, got %v", err)
	}
	if _, err := LoadSequences(t.TempDir()); err == nil {
		t.Fatal("a directory with no sequence must be an error")
	}
}

// The preview uses soma's real selection: a note about the goal's subject is chosen as a fact,
// an unrelated one is not, and as rules both are.
func TestPreviewGateUsesTheRealRelevanceGate(t *testing.T) {
	seq := Sequence{ID: "s", Steps: []SequenceStep{
		{Task: Task{ID: "s.1", Goal: "first"}, Case: "shop/invoice.py rounds each invoice line half up to the cent with Decimal, per SPEC.md"},
		{Task: Task{ID: "s.2", Goal: "second"}, Case: "Grandma's lasagna recipe needs two hours in the oven"},
		{Task: Task{ID: "s.3", Goal: "The invoice total is wrong when a discount is applied; fix shop/invoice.py so totals match SPEC.md"}, Case: "n/a"},
	}}
	facts, err := PreviewGate(context.Background(), []Sequence{seq}, "fact")
	if err != nil {
		t.Fatal(err)
	}
	if len(facts) != 2 || facts[1].Step != 3 || len(facts[1].Notes) != 2 {
		t.Fatalf("previews: %+v", facts)
	}
	if n := facts[1].Notes; !n[0].Selected || n[0].Cosine <= 0 || n[1].Selected {
		t.Errorf("as facts, only the invoice note belongs in step 3's prompt: %+v", n)
	}
	rules, err := PreviewGate(context.Background(), []Sequence{seq}, "rule")
	if err != nil {
		t.Fatal(err)
	}
	if n := rules[1].Notes; !n[0].Selected || !n[1].Selected {
		t.Errorf("as rules, every note is in the prompt: %+v", n)
	}
}

// The sequences shipped in the repository load, and with SOMA_ARENA_VALIDATE_PACKS=1 every
// step's grader is shown to reject its starting files and accept its reference solution.
func TestRepositorySequencesLoadAndValidate(t *testing.T) {
	seqs, err := LoadSequences(filepath.Join("..", "..", "benchmarks", "arena", "packs-longitudinal"))
	if err != nil {
		t.Fatal(err)
	}
	if len(seqs) < 2 {
		t.Fatalf("want at least two sequences, got %d", len(seqs))
	}
	for _, s := range seqs {
		if len(s.Steps) < 3 {
			t.Errorf("%s has %d steps; a sequence needs later steps to compare", s.ID, len(s.Steps))
		}
	}
	if os.Getenv("SOMA_ARENA_VALIDATE_PACKS") == "" {
		t.Skip("set SOMA_ARENA_VALIDATE_PACKS=1 to run every step's grader")
	}
	for _, task := range SequenceTasks(seqs) {
		t.Run(task.ID, func(t *testing.T) {
			t.Parallel()
			if v := ValidateTask(context.Background(), task); !v.OK() {
				t.Fatalf("%+v", v)
			}
		})
	}
}
