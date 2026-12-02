package dag

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
)

func anthropicTestFrame() compiler.CompiledFrame {
	return compiler.CompiledFrame{
		Layer0:     "L0 kernel",
		Layer1:     "L1 registers",
		Structured: true,
		Layer2Entries: []compiler.LogEntry{
			{Kind: "turn", TurnIndex: 1, ToolName: "fs_read", ToolCallID: "toolu_1", ArgsJSON: `{"path":"a.go"}`, AssistantContent: "reading", Observation: "package a"},
		},
	}
}

func TestAnthropicProviderRequestShapeAndStreamedToolUse(t *testing.T) {
	var got map[string]any
	var headers http.Header
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		headers = r.Header.Clone()
		b, _ := io.ReadAll(r.Body)
		_ = json.Unmarshal(b, &got)
		w.Header().Set("Content-Type", "text/event-stream")
		events := []string{
			`{"type":"message_start","message":{"usage":{"input_tokens":12,"cache_read_input_tokens":900,"cache_creation_input_tokens":40}}}`,
			`{"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}`,
			`{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"Let me "}}`,
			`{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"grep."}}`,
			`{"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_2","name":"fs_grep"}}`,
			`{"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\"pattern\":"}}`,
			`{"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"\"TODO\"}"}}`,
			`{"type":"message_delta","delta":{"stop_reason":"tool_use"},"usage":{"output_tokens":33}}`,
			`{"type":"message_stop"}`,
		}
		for _, e := range events {
			_, _ = io.WriteString(w, "event: x\ndata: "+e+"\n\n")
		}
	}))
	defer srv.Close()

	var streamed strings.Builder
	p := NewAnthropicProvider(srv.URL, "sk-test")
	p.OnDelta = func(s string) { streamed.WriteString(s) }
	resp, err := p.Generate(context.Background(), GenerateRequest{ModelID: "claude-x", TurnIndex: 2, Frame: anthropicTestFrame()})
	if err != nil {
		t.Fatalf("Generate: %v", err)
	}
	if headers.Get("x-api-key") != "sk-test" || headers.Get("anthropic-version") == "" {
		t.Fatalf("auth headers wrong: %v", headers)
	}
	sys := got["system"].([]any)
	if len(sys) != 1 || sys[0].(map[string]any)["cache_control"] == nil {
		t.Fatalf("system prompt must be a cached block: %v", got["system"])
	}
	tools := got["tools"].([]any)
	if tools[0].(map[string]any)["input_schema"] == nil || tools[len(tools)-1].(map[string]any)["cache_control"] == nil {
		t.Fatal("tools must use input_schema and end with a cache breakpoint")
	}
	msgs := got["messages"].([]any)
	for i := 1; i < len(msgs); i++ {
		if msgs[i].(map[string]any)["role"] == msgs[i-1].(map[string]any)["role"] {
			t.Fatalf("roles must alternate: %v", msgs)
		}
	}
	raw, _ := json.Marshal(msgs)
	for _, want := range []string{`"type":"tool_use"`, `"id":"toolu_1"`, `"type":"tool_result"`, `"tool_use_id":"toolu_1"`, `"path":"a.go"`} {
		if !strings.Contains(string(raw), want) {
			t.Fatalf("messages missing %s: %s", want, raw)
		}
	}
	if resp.Done || len(resp.ToolCalls) != 1 || resp.ToolCalls[0].Name != "fs_grep" || resp.ToolCalls[0].ArgsJSON != `{"pattern":"TODO"}` || resp.ToolCalls[0].CallID != "toolu_2" {
		t.Fatalf("tool call parsed wrong: %+v", resp.ToolCalls)
	}
	if resp.InputTokens != 12 || resp.CacheReadTokens != 900 || resp.CacheWriteTokens != 40 || resp.OutputTokens != 33 {
		t.Fatalf("usage wrong: %+v", resp)
	}
	if streamed.String() != "Let me grep." || resp.AssistantContent != "Let me grep." {
		t.Fatalf("text: streamed=%q content=%q", streamed.String(), resp.AssistantContent)
	}
}

// The system prompt is sent as a shared head (identical for every run of this build) and a
// per-run tail, each with its own cache breakpoint, and nothing is lost or reordered by the cut.
func TestAnthropicSystemPromptSplitsAtTaskGoal(t *testing.T) {
	l0 := "=== SOMA KERNEL ===\nrules...\nsyscalls:\n  - exec: exec(command)\ntask_goal: fix the parser\nverification_contract: none\n"
	system, _, _ := toAnthropicMessages([]map[string]any{{"role": "system", "content": l0 + "\nL1 registers"}})
	if len(system) != 2 {
		t.Fatalf("want 2 system blocks, got %d: %v", len(system), system)
	}
	head, tail := system[0]["text"].(string), system[1]["text"].(string)
	if head+tail != l0+"\nL1 registers" {
		t.Fatalf("split changed the text: %q + %q", head, tail)
	}
	if strings.Contains(head, "fix the parser") || !strings.HasPrefix(tail, "task_goal: ") {
		t.Fatalf("cut in the wrong place: head=%q tail=%q", head, tail)
	}
	for i, b := range system {
		if b["cache_control"] == nil {
			t.Fatalf("system block %d has no cache breakpoint", i)
		}
	}
	// Two runs with different goals share the head byte for byte.
	other, _, _ := toAnthropicMessages([]map[string]any{{"role": "system", "content": strings.Replace(l0, "fix the parser", "port to Java", 1)}})
	if other[0]["text"] != head {
		t.Fatal("the shared head differs between runs with different goals")
	}
}

// The cut depends on the layout compiler.NewEpochSnapshot gives Layer 0: with the kernel's real
// prompt, two runs that differ only in their goal must share the first system block exactly.
func TestAnthropicSystemHeadIsSharedAcrossRealFrames(t *testing.T) {
	systemFor := func(goal string) []map[string]any {
		snap := compiler.NewEpochSnapshot(1, compiler.EpochInput{
			SystemPrompt:  defaultKernelSystemPrompt() + offlineSandboxRule,
			WorkspaceMode: "generic",
			TaskGoal:      goal,
			Syscalls:      CoreSyscalls(),
		})
		frame := compiler.Compile(snap, nil, compiler.LiveTailState{}, compiler.WorkerProfile())
		system, _, _ := toAnthropicMessages(buildMessages(frame, false, true))
		return system
	}
	a, b := systemFor("Fix the parser in calc.py.\nRun the tests."), systemFor("Port invoice/ to Java.")
	if len(a) != 2 || len(b) != 2 {
		t.Fatalf("want a shared head and a per-run tail, got %d and %d blocks", len(a), len(b))
	}
	if a[0]["text"] != b[0]["text"] {
		t.Fatal("the shared head differs between two goals")
	}
	head := a[0]["text"].(string)
	if strings.Contains(head, "Fix the parser") || !strings.Contains(head, "syscalls:") || len(head) < 2000 {
		t.Fatalf("the head must hold the rules and tool list and no goal (len %d)", len(head))
	}
	if !strings.HasPrefix(a[1]["text"].(string), "task_goal: Fix the parser") {
		t.Fatalf("tail = %.80q", a[1]["text"])
	}
}

// A response that stops at max_tokens in the middle of a tool call must not hand half a call to
// the kernel: alone it is a truncation error naming the tool, after complete calls it is dropped
// and reported on the response.
func TestAnthropicProviderDropsToolCallCutOffAtOutputLimit(t *testing.T) {
	serve := func(events []string) *httptest.Server {
		return httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
			w.Header().Set("Content-Type", "text/event-stream")
			for _, e := range events {
				_, _ = io.WriteString(w, "event: x\ndata: "+e+"\n\n")
			}
		}))
	}
	cutWrite := []string{
		`{"type":"content_block_start","index":%d,"content_block":{"type":"tool_use","id":"toolu_w","name":"fs_write"}}`,
		`{"type":"content_block_delta","index":%d,"delta":{"type":"input_json_delta","partial_json":"{\"path\":\"big.py\",\"content\":\"def f():\\n    retu"}}`,
	}
	at := func(tmpl string, idx int) string { return fmt.Sprintf(tmpl, idx) }

	t.Run("only call", func(t *testing.T) {
		srv := serve([]string{
			`{"type":"message_start","message":{"usage":{"input_tokens":10}}}`,
			`{"type":"content_block_start","index":0,"content_block":{"type":"text","text":"Writing the file."}}`,
			at(cutWrite[0], 1), at(cutWrite[1], 1),
			`{"type":"message_delta","delta":{"stop_reason":"max_tokens"},"usage":{"output_tokens":16384}}`,
		})
		defer srv.Close()
		_, err := NewAnthropicProvider(srv.URL, "k").Generate(context.Background(), GenerateRequest{ModelID: "claude-x", Frame: anthropicTestFrame()})
		var tr *OutputTruncatedError
		if !errors.As(err, &tr) || tr.PartialTool != "fs_write" || tr.PartialArgBytes == 0 || tr.Usage == nil || tr.Usage.OutputTokens != 16384 {
			t.Fatalf("want a truncation error naming fs_write with usage, got %#v (%v)", tr, err)
		}
	})

	t.Run("after a complete call", func(t *testing.T) {
		srv := serve([]string{
			`{"type":"message_start","message":{"usage":{"input_tokens":10}}}`,
			`{"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"toolu_r","name":"fs_read"}}`,
			`{"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{\"path\":\"a.go\"}"}}`,
			at(cutWrite[0], 1), at(cutWrite[1], 1),
			`{"type":"message_delta","delta":{"stop_reason":"max_tokens"},"usage":{"output_tokens":16384}}`,
		})
		defer srv.Close()
		resp, err := NewAnthropicProvider(srv.URL, "k").Generate(context.Background(), GenerateRequest{ModelID: "claude-x", Frame: anthropicTestFrame()})
		if err != nil {
			t.Fatal(err)
		}
		if len(resp.ToolCalls) != 1 || resp.ToolCalls[0].Name != "fs_read" || resp.TruncatedToolCall != "fs_write" {
			t.Fatalf("calls=%+v truncated=%q", resp.ToolCalls, resp.TruncatedToolCall)
		}
	})
}

func TestAnthropicProviderRateLimitAndOverload(t *testing.T) {
	status := http.StatusTooManyRequests
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.Header().Set("Retry-After", "120")
		w.WriteHeader(status)
		_, _ = io.WriteString(w, `{"type":"error"}`)
	}))
	defer srv.Close()
	p := NewAnthropicProvider(srv.URL, "k")
	_, err := p.Generate(context.Background(), GenerateRequest{ModelID: "m", Frame: anthropicTestFrame()})
	var rl *RateLimitError
	if !errors.As(err, &rl) || rl.RetryAfter.Seconds() != 120 {
		t.Fatalf("want RateLimitError(120s), got %v", err)
	}
	status = 529
	_, err = p.Generate(context.Background(), GenerateRequest{ModelID: "m", Frame: anthropicTestFrame()})
	var tr *TransientError
	if !errors.As(err, &tr) {
		t.Fatalf("want TransientError for 529, got %v", err)
	}
}
