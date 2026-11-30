package arena

import (
	"context"
	"errors"
	"fmt"
	"io"
	"math"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"
)

// callingContestant makes a task-specific number of model calls, then writes done.txt.
type callingContestant struct {
	name  string
	calls func(Task) int
}

func (c callingContestant) Name() string    { return c.name }
func (c callingContestant) Version() string { return "test" }
func (c callingContestant) Run(ctx context.Context, cfg RunConfig, task Task, dir string) (string, error) {
	for i := 0; i < c.calls(task); i++ {
		req, _ := http.NewRequestWithContext(ctx, http.MethodPost, cfg.ProxyBaseURL+"/chat/completions", strings.NewReader("{}"))
		resp, err := http.DefaultClient.Do(req)
		if err != nil {
			return "", err
		}
		_, _ = io.ReadAll(resp.Body)
		_ = resp.Body.Close()
	}
	return "", os.WriteFile(filepath.Join(dir, "done.txt"), []byte(c.name), 0o644)
}

// Attempts running at the same time must each be billed for their own calls, share one spend
// total, and come back in plan order.
func TestRunnerMetersConcurrentAttemptsSeparately(t *testing.T) {
	up := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, `{"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":1}}`)
	}))
	defer up.Close()
	p, err := NewProxy(up.URL+"/v1", "k", Price{Input: 1, Output: 1}, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = p.Close() }()
	var tasks []Task
	for i := 1; i <= 6; i++ {
		tasks = append(tasks, Task{ID: fmt.Sprintf("t%d", i), MaxCalls: 50, Category: "c",
			GradeFunc: func(_ context.Context, dir string) (bool, string) {
				_, err := os.Stat(filepath.Join(dir, "done.txt"))
				return err == nil, ""
			}})
	}
	n := func(mult int) func(Task) int {
		return func(t Task) int { return mult * int(t.ID[1]-'0') }
	}
	r := &Runner{Proxy: p, Config: RunConfig{Model: "m"}, Tasks: tasks, Repeats: 2, Jobs: 4,
		Contestants: []Contestant{callingContestant{"a", n(1)}, callingContestant{"b", n(3)}}}
	results, err := r.Run(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if len(results) != 24 {
		t.Fatalf("got %d results, want 24", len(results))
	}
	total := 0.0
	for i, res := range results {
		wantRep, wantTask := i/12+1, tasks[(i%12)/2].ID
		wantC := []string{"a", "b"}[i%2]
		if wantRep == 2 { // contestant order alternates per repeat
			wantC = []string{"b", "a"}[i%2]
		}
		if res.Repeat != wantRep || res.Task != wantTask || res.Contestant != wantC {
			t.Fatalf("result %d is %s/%s#%d, want %s/%s#%d", i, res.Contestant, res.Task, res.Repeat, wantC, wantTask, wantRep)
		}
		want := int(res.Task[1] - '0')
		if res.Contestant == "b" {
			want *= 3
		}
		if res.Usage.Calls != want || res.Usage.InputTokens != 10*want || !res.Passed {
			t.Fatalf("%s/%s#%d: usage %+v passed=%v, want %d calls", res.Contestant, res.Task, res.Repeat, res.Usage, res.Passed, want)
		}
		total += res.Usage.CostUSD
	}
	if math.Abs(p.SpentUSD()-total) > 1e-12 {
		t.Fatalf("shared spend %.9f != sum of attempts %.9f", p.SpentUSD(), total)
	}
}

// A resumed run keeps the results it already has and makes only the missing attempts.
func TestRunnerResumeSkipsRecordedAttempts(t *testing.T) {
	var upstreamCalls atomic.Int32
	up := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		upstreamCalls.Add(1)
		_, _ = io.WriteString(w, `{"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":1}}`)
	}))
	defer up.Close()
	p, err := NewProxy(up.URL+"/v1", "k", Price{Input: 1, Output: 1}, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = p.Close() }()
	pass := func(context.Context, string) (bool, string) { return true, "" }
	tasks := []Task{{ID: "t1", MaxCalls: 5, GradeFunc: pass}, {ID: "t2", MaxCalls: 5, GradeFunc: pass}}
	prior := []Result{
		{Task: "t1", Contestant: "a", Repeat: 1, Passed: false, GraderOut: "kept"},
		{Task: "t2", Contestant: "b", Repeat: 1, Passed: true, GraderOut: "kept"},
	}
	var fresh []string
	r := &Runner{Proxy: p, Config: RunConfig{Model: "m"}, Tasks: tasks, Jobs: 2, Done: prior,
		OnResult:    func(res Result) { fresh = append(fresh, res.Contestant+"/"+res.Task) },
		Contestants: []Contestant{callingContestant{"a", func(Task) int { return 1 }}, callingContestant{"b", func(Task) int { return 1 }}}}
	results, err := r.Run(context.Background())
	if err != nil {
		t.Fatal(err)
	}
	if len(results) != 4 || upstreamCalls.Load() != 2 || len(fresh) != 2 {
		t.Fatalf("%d results, %d upstream calls, new attempts %v; want 4, 2 and two new", len(results), upstreamCalls.Load(), fresh)
	}
	if results[0].GraderOut != "kept" || results[0].Passed || results[3].GraderOut != "kept" || results[1].Contestant != "b" || results[1].Usage.Calls != 1 {
		t.Fatalf("results %+v", results)
	}
}

// flakyStart fails to reach the model on its first `fails` runs of each task.
type flakyStart struct {
	fails int
	seen  map[string]int
}

func (c *flakyStart) Name() string    { return "flaky" }
func (c *flakyStart) Version() string { return "test" }
func (c *flakyStart) Run(ctx context.Context, cfg RunConfig, task Task, dir string) (string, error) {
	c.seen[task.ID]++
	if c.seen[task.ID] <= c.fails {
		return "could not start", errors.New("exit status 2")
	}
	return callingContestant{"flaky", func(Task) int { return 1 }}.Run(ctx, cfg, task, dir)
}

// A contestant that never reached the model is tried again; if it never does, the attempt is
// void and counts neither as a pass nor as a failure.
func TestRunnerRetriesAttemptsThatNeverReachedTheModel(t *testing.T) {
	old := startupRetryWaits
	startupRetryWaits = []time.Duration{time.Millisecond, time.Millisecond, time.Millisecond}
	defer func() { startupRetryWaits = old }()
	up := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, `{"choices":[],"usage":{"prompt_tokens":10,"completion_tokens":1}}`)
	}))
	defer up.Close()
	p, err := NewProxy(up.URL+"/v1", "k", Price{Input: 1, Output: 1}, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = p.Close() }()
	done := func(_ context.Context, dir string) (bool, string) {
		_, err := os.Stat(filepath.Join(dir, "done.txt"))
		return err == nil, ""
	}
	run := func(fails int) Result {
		r := &Runner{Proxy: p, Config: RunConfig{Model: "m"}, Tasks: []Task{{ID: fmt.Sprintf("t%d", fails), MaxCalls: 5, GradeFunc: done}},
			Contestants: []Contestant{&flakyStart{fails: fails, seen: map[string]int{}}}}
		results, err := r.Run(context.Background())
		if err != nil || len(results) != 1 {
			t.Fatalf("run: %v, %d results", err, len(results))
		}
		return results[0]
	}
	if res := run(2); res.Void || !res.Passed || res.StartupRetries != 2 || res.Usage.Calls != 1 {
		t.Fatalf("recovered attempt = %+v", res)
	}
	res := run(10)
	if !res.Void || res.Passed || res.StartupRetries != 3 {
		t.Fatalf("attempt that never started = %+v", res)
	}
	s := Summarize([]Result{res, {Contestant: "flaky", Task: "x", Passed: true}}, nil)
	if len(s) != 1 || s[0].Attempts != 1 || s[0].Passed != 1 || s[0].Void != 1 {
		t.Fatalf("summary counts a void attempt: %+v", s)
	}
}

// The spend cap covers all lanes together: a concurrent run stops once it is reached.
func TestRunnerStopsAtSharedSpendCap(t *testing.T) {
	up := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, `{"choices":[],"usage":{"prompt_tokens":1000000,"completion_tokens":0}}`)
	}))
	defer up.Close()
	p, err := NewProxy(up.URL+"/v1", "k", Price{Input: 1, Output: 1}, 3) // each call costs $1
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = p.Close() }()
	var tasks []Task
	for i := 0; i < 20; i++ {
		tasks = append(tasks, Task{ID: fmt.Sprintf("t%02d", i), MaxCalls: 5, GradeFunc: func(context.Context, string) (bool, string) { return true, "" }})
	}
	r := &Runner{Proxy: p, Config: RunConfig{Model: "m"}, Tasks: tasks, Jobs: 3,
		Contestants: []Contestant{callingContestant{"a", func(Task) int { return 1 }}}}
	results, err := r.Run(context.Background())
	if err == nil || !strings.Contains(err.Error(), "spend cap") {
		t.Fatalf("err = %v, want spend cap", err)
	}
	// Three lanes may each have one call in flight when the cap is hit.
	if len(results) < 3 || len(results) > 6 || p.SpentUSD() > 6 {
		t.Fatalf("ran %d attempts and spent $%.0f against a $3 cap", len(results), p.SpentUSD())
	}
}

// A rate-limited call gave the contestant nothing, so it must not use up the call budget.
func TestProxyDoesNotChargeUpstreamErrorsToCallBudget(t *testing.T) {
	var n atomic.Int32
	up := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if n.Add(1) <= 2 {
			http.Error(w, `{"error":"slow down"}`, http.StatusTooManyRequests)
			return
		}
		_, _ = io.WriteString(w, `{"choices":[],"usage":{"prompt_tokens":5,"completion_tokens":1}}`)
	}))
	defer up.Close()
	p, err := NewProxy(up.URL+"/v1", "k", Price{Input: 1, Output: 1}, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = p.Close() }()
	p.Begin("s", 2)
	var codes []int
	for i := 0; i < 5; i++ {
		resp, err := http.Post(p.BaseURL()+"/chat/completions", "application/json", strings.NewReader("{}"))
		if err != nil {
			t.Fatal(err)
		}
		_, _ = io.ReadAll(resp.Body)
		_ = resp.Body.Close()
		codes = append(codes, resp.StatusCode)
	}
	if fmt.Sprint(codes) != "[429 429 200 200 400]" {
		t.Fatalf("status codes %v, want two 429s, two served calls, then the budget refusal", codes)
	}
	if u := p.End("s"); u.Calls != 2 || u.UpstreamErrors != 2 || u.Refused != 1 {
		t.Fatalf("usage = %+v", u)
	}
}

// Anthropic bills one-hour cache writes at 2x input, five-minute ones at 1.25x.
func TestProxyPricesOneHourCacheWrites(t *testing.T) {
	up := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, _ = io.WriteString(w, `{"type":"message","content":[],"usage":{"input_tokens":100,"cache_read_input_tokens":0,"cache_creation_input_tokens":1000,"cache_creation":{"ephemeral_5m_input_tokens":400,"ephemeral_1h_input_tokens":600},"output_tokens":10}}`)
	}))
	defer up.Close()
	p, err := NewProxy(up.URL+"/v1", "k", Price{Input: 2, Cached: 0.1, Output: 10}, 0)
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = p.Close() }()
	p.Begin("s", 5)
	resp, err := http.Post(p.BaseURL()+"/messages", "application/json", strings.NewReader("{}"))
	if err != nil {
		t.Fatal(err)
	}
	_, _ = io.ReadAll(resp.Body)
	_ = resp.Body.Close()
	// The proxy meters a call when it has finished relaying the body, just after the client's read.
	var u Usage
	for i := 0; i < 200; i++ {
		if u = p.End("s"); u.OutputTokens > 0 {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	// 100 uncached at $2, 400 at 1.25 x $2, 600 at 2 x $2, 10 output at $10, per million.
	want := (100*2 + 400*2.5 + 600*4 + 10*10) / 1e6
	if u.CacheWriteTokens != 1000 || u.CacheWrite1hTokens != 600 || math.Abs(u.CostUSD-want) > 1e-12 {
		t.Fatalf("usage = %+v, want cost %.9f", u, want)
	}
}

func writePack(t *testing.T, root string, files map[string]string) {
	t.Helper()
	for rel, body := range files {
		p := filepath.Join(root, filepath.FromSlash(rel))
		if err := os.MkdirAll(filepath.Dir(p), 0o755); err != nil {
			t.Fatal(err)
		}
		if err := os.WriteFile(p, []byte(body), 0o644); err != nil {
			t.Fatal(err)
		}
	}
}

func TestPackLoadAndValidate(t *testing.T) {
	if _, err := exec.LookPath("python3"); err != nil {
		t.Skip("python3 not installed")
	}
	root := t.TempDir()
	grader := `import sys, os
ws = sys.argv[1]
want = open(os.path.join(os.path.dirname(os.path.abspath(__file__)), "hidden", "want.txt")).read().strip()
got = open(os.path.join(ws, "out.txt")).read().strip() if os.path.exists(os.path.join(ws, "out.txt")) else ""
assert os.path.exists(os.path.join(ws, "made-by-setup")), "setup.sh did not run"
print("PASS" if got == want else "FAIL: got %r" % got)
sys.exit(0 if got == want else 1)
`
	writePack(t, root, map[string]string{
		"math/add/task.json":         `{"goal":"Write the sum of the numbers in in.txt to out.txt.","max_calls":5}`,
		"math/add/files/in.txt":      "2 3\n",
		"math/add/setup.sh":          "touch made-by-setup\n",
		"math/add/grader.py":         grader,
		"math/add/hidden/want.txt":   "5\n",
		"math/add/solution/out.txt":  "5\n",
		"math/add/wrong-cat/out.txt": "23\n",
	})
	tasks, err := LoadPacks(root)
	if err != nil {
		t.Fatal(err)
	}
	if len(tasks) != 1 || tasks[0].ID != "add" || tasks[0].Category != "math" || tasks[0].MaxCalls != 5 {
		t.Fatalf("loaded %+v", tasks)
	}
	if v := ValidateTask(context.Background(), tasks[0]); !v.OK() {
		t.Fatalf("valid task rejected: %+v", v)
	}
	// The workspace a contestant sees holds the starting files only.
	ws := t.TempDir()
	if err := tasks[0].Seed(ws); err != nil {
		t.Fatal(err)
	}
	for _, held := range []string{"grader.py", "hidden", "solution", "task.json", "setup.sh"} {
		if _, err := os.Stat(filepath.Join(ws, held)); err == nil {
			t.Fatalf("%s leaked into the workspace", held)
		}
	}

	// A grader that accepts a listed wrong result is caught.
	writePack(t, root, map[string]string{"math/add/hidden/want.txt": "5\n", "math/add/wrong-same/out.txt": "5\n"})
	if v := ValidateTask(context.Background(), tasks[0]); v.OK() || !strings.Contains(v.Detail, "wrong-same") {
		t.Fatalf("accepted wrong overlay not reported: %+v", v)
	}
	_ = os.RemoveAll(filepath.Join(root, "math/add/wrong-same"))

	// So is a grader that passes the untouched workspace, and a reference that fails.
	writePack(t, root, map[string]string{"math/add/files/out.txt": "5\n"})
	if v := ValidateTask(context.Background(), tasks[0]); v.OK() || v.SeedRejected {
		t.Fatalf("grader passing the seed not reported: %+v", v)
	}
	_ = os.Remove(filepath.Join(root, "math/add/files/out.txt"))
	writePack(t, root, map[string]string{"math/add/solution/out.txt": "6\n"})
	if v := ValidateTask(context.Background(), tasks[0]); v.OK() || v.ReferenceAccepted {
		t.Fatalf("failing reference not reported: %+v", v)
	}

	// Two tasks may not share an id.
	writePack(t, root, map[string]string{"other/add/task.json": `{"goal":"x","max_calls":1}`, "other/add/grader.py": "print('PASS')\n"})
	if _, err := LoadPacks(root); err == nil || !strings.Contains(err.Error(), "used by both") {
		t.Fatalf("duplicate id error = %v", err)
	}
}

// Every task pack shipped in the repository must validate. It runs each grader several times, so
// it is opt-in: SOMA_ARENA_VALIDATE_PACKS=1 go test ./internal/arena -run TestRepositoryPacksValidate
func TestRepositoryPacksValidate(t *testing.T) {
	if os.Getenv("SOMA_ARENA_VALIDATE_PACKS") == "" {
		t.Skip("set SOMA_ARENA_VALIDATE_PACKS=1 to validate benchmarks/arena/packs")
	}
	tasks, err := LoadPacks(filepath.Join("..", "..", "benchmarks", "arena", "packs"))
	if err != nil {
		t.Fatal(err)
	}
	for _, task := range tasks {
		t.Run(task.ID, func(t *testing.T) {
			t.Parallel()
			if v := ValidateTask(context.Background(), task); !v.OK() {
				t.Fatalf("%+v", v)
			}
		})
	}
}

func TestHeadToHead(t *testing.T) {
	var results []Result
	add := func(task, c string, passes, n int, cost float64) {
		for i := 0; i < n; i++ {
			results = append(results, Result{Task: task, Category: "x", Contestant: c, Repeat: i + 1, Passed: i < passes, WallSec: 10, Usage: Usage{CostUSD: cost}})
		}
	}
	add("t1", "soma", 2, 2, 1)
	add("t1", "hermes", 1, 2, 4)
	add("t2", "soma", 0, 2, 1)
	add("t2", "hermes", 2, 2, 4)
	add("t3", "soma", 2, 2, 1)
	add("t3", "hermes", 2, 2, 4)
	add("t4", "soma", 1, 2, 1)
	add("t4", "hermes", 0, 2, 4)
	h := compare(results)
	if h == nil || h.A != "soma" || h.B != "hermes" || h.Tasks != 4 || h.AWins != 2 || h.BWins != 1 || h.Ties != 1 {
		t.Fatalf("head to head = %+v", h)
	}
	// diffs: +0.5, -1, 0, +0.5 -> mean 0
	if math.Abs(h.MeanDiff) > 1e-9 || h.DiffCILow > 0 || h.DiffCIHigh < 0 {
		t.Fatalf("mean diff %.3f (%.3f..%.3f)", h.MeanDiff, h.DiffCILow, h.DiffCIHigh)
	}
	if math.Abs(h.MedianCostRatio-0.25) > 1e-9 || math.Abs(h.CostPerPass[0]-8.0/5) > 1e-9 || math.Abs(h.CostPerPass[1]-32.0/5) > 1e-9 {
		t.Fatalf("cost figures %+v", h)
	}
	if p := signTest(2, 1); math.Abs(p-1) > 1e-9 {
		t.Fatalf("signTest(2,1) = %v, want 1", p)
	}
	if p := signTest(9, 1); math.Abs(p-22.0/1024) > 1e-9 {
		t.Fatalf("signTest(9,1) = %v, want %v", p, 22.0/1024)
	}
	if compare(results[:2]) != nil {
		t.Fatal("one contestant is not a comparison")
	}
}
