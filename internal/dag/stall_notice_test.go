package dag

import (
	"context"
	"encoding/json"
	"errors"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/store"
)

func TestStallNotice(t *testing.T) {
	for _, c := range []struct {
		stalls, max int
		breaker     bool
		want        bool
	}{
		{0, 3, true, false},
		{1, 3, true, false}, // one repeat is what test, edit, test looks like
		{2, 3, true, true},
		{3, 4, true, true},
		{1, 2, true, true},   // one short of the breaker: warn before stopping the run
		{1, 2, false, false}, // no breaker, so nothing is about to stop
		{2, 0, false, true},
	} {
		got := stallNotice(c.stalls, c.max, c.breaker)
		if (got != "") != c.want {
			t.Errorf("stallNotice(%d, %d, %v) = %q, want notice=%v", c.stalls, c.max, c.breaker, got, c.want)
		}
		if got != "" && c.breaker && c.max > 0 && !strings.Contains(got, "stopped after") {
			t.Errorf("with the breaker on the notice must say when the run stops: %q", got)
		}
	}
}

// Re-running the same check after an edit raises the stall count to one and back to zero on
// alternate turns. That count used to switch the live tail on and off, which rewrote the end of
// the previous request every other turn: a prompt-cache miss, and on Anthropic the loss of the
// thinking block that followed. The conversation must stay append-only through such a loop, a
// lone repeat must not be reported, and a real loop must be reported in the log before the stall
// breaker stops the run.
func TestRepeatedCallsStayAppendOnlyAndWarnOnce(t *testing.T) {
	ctx := context.Background()
	st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = st.Close() })
	setupAccount(t, st, "acc_stall")
	tools := &funcToolRunner{fn: func(ToolCall) (ToolOutput, error) {
		return ToolOutput{NameHint: "out.txt", Content: []byte("exit_code=1\n1 failed"), TrustTier: "trusted_repo"}, nil
	}}

	// test, edit, test, another edit, test, then the same test twice more: a real loop.
	script := []struct{ name, hash string }{
		{"exec", "TEST"}, {"fs_patch", "EDIT1"}, {"exec", "TEST"}, {"fs_patch", "EDIT2"}, {"exec", "TEST"}, {"exec", "TEST"}, {"exec", "TEST"},
	}
	const notice = "REPEATED TOOL CALLS"
	var requests [][]string
	calls := 0
	ex := NewExecutor(st, &scriptedProvider{fn: func(_ int, req GenerateRequest) (*GenerateResponse, error) {
		_, msgs, _ := toAnthropicMessages(buildMessages(req.Frame, false, true))
		var flat []string
		for _, m := range msgs {
			raw, _ := json.Marshal(m)
			flat = append(flat, strings.ReplaceAll(string(raw), `"cache_control":{"type":"ephemeral"},`, ""))
		}
		requests = append(requests, flat)
		if calls >= len(script) {
			return &GenerateResponse{Done: true, FinalSummary: "ok", StateHash: "done"}, nil
		}
		step := script[calls]
		calls++
		id := "toolu_" + string(rune('a'+calls))
		spec := ToolCallSpec{CallID: id, Name: step.name, ArgsJSON: `{"command":"x"}`, EffectClass: inferToolEffectClass(step.name)}
		return &GenerateResponse{
			ToolCalls: []ToolCallSpec{spec}, ToolCall: &spec, StateHash: step.hash,
			ProviderContent: `[{"signature":"SIG` + id + `","thinking":"","type":"thinking"},{"id":"` + id + `","input":{"command":"x"},"name":"` + step.name + `","type":"tool_use"}]`,
		}, nil
	}}, tools, compiler.WorkerProfile()) // MaxStalls 3, stall breaker on
	_, br, err := ex.StartRun(ctx, RunRequest{WorkspacePath: t.TempDir(), GoalSpec: "x", AccountIDs: []string{"acc_stall"}})
	if err != nil {
		t.Fatal(err)
	}
	_, err = ex.ExecuteBranch(ctx, br, 40)
	var stalled *StallBreakerError
	if !errors.As(err, &stalled) {
		t.Fatalf("the third repeat in a row must trip the stall breaker, got %v", err)
	}
	if len(requests) != len(script) {
		t.Fatalf("requests = %d, want %d", len(requests), len(script))
	}
	for k, cur := range requests {
		joined := strings.Join(cur, "\n")
		if strings.Contains(joined, "LAYER 3") {
			t.Fatalf("request %d carries the live tail; a stall count must not put it on the wire:\n%s", k+1, joined)
		}
		if warned, last := strings.Contains(joined, notice), k == len(requests)-1; warned != last {
			t.Fatalf("request %d: notice present=%v; it belongs only in the request after the second repeat in a row", k+1, warned)
		}
		if k == 0 {
			continue
		}
		prev := requests[k-1]
		if len(cur) <= len(prev) {
			t.Fatalf("request %d did not grow: %d -> %d messages", k+1, len(prev), len(cur))
		}
		for i := range prev {
			if prev[i] != cur[i] {
				t.Fatalf("request %d rewrote message %d of the previous request:\n was %s\n now %s", k+1, i, prev[i], cur[i])
			}
		}
	}
}
