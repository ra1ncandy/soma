package dag

import (
	"context"
	"encoding/json"
	"errors"
	"io"
	"net/http"
	"net/http/httptest"
	"sync/atomic"
	"testing"
	"time"
)

var anthropicDoneEvents = []string{
	`{"type":"message_start","message":{"usage":{"input_tokens":5}}}`,
	`{"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}`,
	`{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"done"}}`,
	`{"type":"message_delta","delta":{"stop_reason":"end_turn"},"usage":{"output_tokens":3}}`,
	`{"type":"message_stop"}`,
}

func fastAnthropicProvider(url string) *AnthropicProvider {
	p := NewAnthropicProvider(url, "k")
	p.retryDelay = func(int) time.Duration { return time.Millisecond }
	return p
}

func anthropicRequestBody(r *http.Request) map[string]any {
	var body map[string]any
	b, _ := io.ReadAll(r.Body)
	_ = json.Unmarshal(b, &body)
	return body
}

// Thinking is billed inside max_tokens, so the default budget has to leave room for it; older
// models with a smaller output limit get theirs, and an explicit setting is respected.
func TestAnthropicMaxTokensDefaults(t *testing.T) {
	p := NewAnthropicProvider("", "k")
	for model, want := range map[string]int{
		"claude-haiku-5-5":           64000,
		"claude-opus-5-5":            64000,
		"claude-fable-5-2":           64000,
		"claude-haiku-4-5":           64000,
		"claude-3-7-sonnet-20250219": 64000,
		"claude-3-5-haiku-20241022":  8192,
		"claude-3-haiku-20240307":    4096,
		"claude-opus-4-1":            32000,
		"claude-opus-4-20250514":     32000,
		"claude-opus-4-5":            64000,
	} {
		if got := p.maxTokensFor(model); got != want {
			t.Errorf("maxTokensFor(%q) = %d, want %d", model, got, want)
		}
	}
	p.MaxTokens = 9000
	if got := p.maxTokensFor("claude-haiku-5-5"); got != 9000 {
		t.Errorf("a configured budget must be used as is, got %d", got)
	}
}

// A model that refuses the budget names its limit; the adapter retries with it and remembers.
func TestAnthropicLearnsOutputLimitFromRejection(t *testing.T) {
	var sent []float64
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		mt, _ := anthropicRequestBody(r)["max_tokens"].(float64)
		sent = append(sent, mt)
		if mt > 20000 {
			w.WriteHeader(http.StatusBadRequest)
			_, _ = io.WriteString(w, `{"type":"error","error":{"type":"invalid_request_error","message":"max_tokens: 64000 > 20000, which is the maximum allowed number of output tokens for some-model"}}`)
			return
		}
		anthropicSSE(w, anthropicDoneEvents...)
	}))
	defer srv.Close()
	p := fastAnthropicProvider(srv.URL)
	for i := 0; i < 2; i++ {
		if _, err := p.Generate(context.Background(), GenerateRequest{ModelID: "some-model", Frame: anthropicTestFrame()}); err != nil {
			t.Fatalf("call %d: %v", i+1, err)
		}
	}
	if len(sent) != 3 || sent[0] != 64000 || sent[1] != 20000 || sent[2] != 20000 {
		t.Fatalf("max_tokens sent = %v, want [64000 20000 20000]", sent)
	}
}

// A per-minute rate limit is waited out inside the call; one that asks for longer than the wait
// budget is reported so the kernel can fail over or suspend.
func TestAnthropicRateLimitWaitsThenSucceeds(t *testing.T) {
	var calls atomic.Int32
	retryAfter := "1"
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		if calls.Add(1) <= 2 {
			w.Header().Set("Retry-After", retryAfter)
			w.WriteHeader(http.StatusTooManyRequests)
			_, _ = io.WriteString(w, `{"type":"error","error":{"type":"rate_limit_error","message":"slow down"}}`)
			return
		}
		anthropicSSE(w, anthropicDoneEvents...)
	}))
	defer srv.Close()

	p := fastAnthropicProvider(srv.URL)
	resp, err := p.Generate(context.Background(), GenerateRequest{ModelID: "claude-haiku-5-5", Frame: anthropicTestFrame()})
	if err != nil || resp.FinalSummary != "done" {
		t.Fatalf("two short rate limits must be waited out: resp=%+v err=%v", resp, err)
	}
	if calls.Load() != 3 {
		t.Fatalf("calls = %d, want 3", calls.Load())
	}

	calls.Store(0)
	retryAfter = "3600"
	_, err = fastAnthropicProvider(srv.URL).Generate(context.Background(), GenerateRequest{ModelID: "claude-haiku-5-5", Frame: anthropicTestFrame()})
	var rl *RateLimitError
	if !errors.As(err, &rl) || rl.RetryAfter != time.Hour {
		t.Fatalf("a long rate limit must be reported, not waited out: %v", err)
	}
	if calls.Load() != 1 {
		t.Fatalf("calls = %d, want 1", calls.Load())
	}

	// The wait budget is spent across the call, not per response.
	calls.Store(0)
	retryAfter = "1"
	tight := fastAnthropicProvider(srv.URL)
	tight.MaxRateLimitWait = 1500 * time.Millisecond
	if _, err = tight.Generate(context.Background(), GenerateRequest{ModelID: "claude-haiku-5-5", Frame: anthropicTestFrame()}); !errors.As(err, &rl) {
		t.Fatalf("the second wait exceeds the budget and must be reported: %v", err)
	}
	if calls.Load() != 2 {
		t.Fatalf("calls = %d, want 2", calls.Load())
	}
}

// An overloaded spell (529) longer than a second must not end the run.
func TestAnthropicOverloadIsRetried(t *testing.T) {
	var calls atomic.Int32
	failFor := int32(4)
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		if calls.Add(1) <= failFor {
			w.WriteHeader(529)
			_, _ = io.WriteString(w, `{"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}`)
			return
		}
		anthropicSSE(w, anthropicDoneEvents...)
	}))
	defer srv.Close()
	if _, err := fastAnthropicProvider(srv.URL).Generate(context.Background(), GenerateRequest{ModelID: "m", Frame: anthropicTestFrame()}); err != nil {
		t.Fatalf("four overloaded responses in a row must be ridden out: %v", err)
	}

	calls.Store(0)
	failFor = 1000
	_, err := fastAnthropicProvider(srv.URL).Generate(context.Background(), GenerateRequest{ModelID: "m", Frame: anthropicTestFrame()})
	var tr *TransientError
	if !errors.As(err, &tr) || tr.StatusCode != 529 {
		t.Fatalf("a lasting outage must end as a transient error: %v", err)
	}
	if calls.Load() != anthropicMaxAttempts {
		t.Fatalf("calls = %d, want %d", calls.Load(), anthropicMaxAttempts)
	}
}

// A stream that breaks off after the 200 (cut connection, overloaded part-way) is asked for
// again, a bounded number of times; what arrived of the broken one is never acted on.
func TestAnthropicBrokenStreamIsRetried(t *testing.T) {
	for name, partial := range map[string][]string{
		"cut before the message closed": {
			`{"type":"message_start","message":{"usage":{"input_tokens":5}}}`,
			`{"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"toolu_9","name":"fs_write"}}`,
			`{"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{\"path\":\"a\",\"content\":\"hal"}}`,
		},
		"overloaded part-way": {
			`{"type":"message_start","message":{"usage":{"input_tokens":5}}}`,
			`{"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}`,
		},
		"server error part-way": {
			`{"type":"message_start","message":{"usage":{"input_tokens":5}}}`,
			`{"type":"error","error":{"type":"api_error","message":"Internal server error"}}`,
		},
	} {
		t.Run(name, func(t *testing.T) {
			var calls atomic.Int32
			breakFor := int32(1)
			srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
				if calls.Add(1) <= breakFor {
					anthropicSSE(w, partial...)
					return
				}
				anthropicSSE(w, anthropicDoneEvents...)
			}))
			defer srv.Close()
			resp, err := fastAnthropicProvider(srv.URL).Generate(context.Background(), GenerateRequest{ModelID: "m", Frame: anthropicTestFrame()})
			if err != nil || !resp.Done || resp.FinalSummary != "done" || len(resp.ToolCalls) != 0 {
				t.Fatalf("resp=%+v err=%v", resp, err)
			}

			calls.Store(0)
			breakFor = 1000
			_, err = fastAnthropicProvider(srv.URL).Generate(context.Background(), GenerateRequest{ModelID: "m", Frame: anthropicTestFrame()})
			var tr *TransientError
			if !errors.As(err, &tr) {
				t.Fatalf("a stream that keeps breaking must end as a transient error: %v", err)
			}
			if got := calls.Load(); got != anthropicMaxStreamRetries+1 {
				t.Fatalf("calls = %d, want %d", got, anthropicMaxStreamRetries+1)
			}
		})
	}
}

// When the output budget runs out mid tool call, the half-written call is dropped: complete
// calls before it still run, and a response with nothing usable is reported as truncated.
func TestAnthropicTruncatedToolCallIsDropped(t *testing.T) {
	complete := true
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		events := []string{`{"type":"message_start","message":{"usage":{"input_tokens":5}}}`}
		if complete {
			events = append(events,
				`{"type":"content_block_start","index":0,"content_block":{"type":"tool_use","id":"toolu_1","name":"fs_read"}}`,
				`{"type":"content_block_delta","index":0,"delta":{"type":"input_json_delta","partial_json":"{\"path\":\"a.go\"}"}}`,
				`{"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_2","name":"fs_write"}}`,
				`{"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\"path\":\"b.go\",\"content\":\"package"}}`,
			)
		} else {
			events = append(events,
				`{"type":"content_block_start","index":0,"content_block":{"type":"text","text":""}}`,
				`{"type":"content_block_delta","index":0,"delta":{"type":"text_delta","text":"I will now write"}}`,
				`{"type":"content_block_start","index":1,"content_block":{"type":"tool_use","id":"toolu_2","name":"fs_write"}}`,
				`{"type":"content_block_delta","index":1,"delta":{"type":"input_json_delta","partial_json":"{\"path\":\"b.go\",\"content\":\"package"}}`,
			)
		}
		events = append(events, `{"type":"message_delta","delta":{"stop_reason":"max_tokens"},"usage":{"output_tokens":64000}}`)
		anthropicSSE(w, events...)
	}))
	defer srv.Close()

	resp, err := fastAnthropicProvider(srv.URL).Generate(context.Background(), GenerateRequest{ModelID: "claude-haiku-5-5", Frame: anthropicTestFrame()})
	if err != nil {
		t.Fatal(err)
	}
	if len(resp.ToolCalls) != 1 || resp.ToolCalls[0].Name != "fs_read" {
		t.Fatalf("only the complete call must survive: %+v", resp.ToolCalls)
	}

	complete = false
	_, err = fastAnthropicProvider(srv.URL).Generate(context.Background(), GenerateRequest{ModelID: "claude-haiku-5-5", Frame: anthropicTestFrame()})
	var trunc *OutputTruncatedError
	if !errors.As(err, &trunc) || trunc.MaxTokens != 64000 {
		t.Fatalf("a response cut off with nothing usable must be reported as truncated: %v", err)
	}
}

// Current models reject sampling parameters; a configured temperature must not fail the run.
func TestAnthropicTemperatureRejectedIsDropped(t *testing.T) {
	t.Setenv("SOMA_TEMPERATURE", "0.2")
	var sent []bool
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		_, has := anthropicRequestBody(r)["temperature"]
		sent = append(sent, has)
		if has {
			w.WriteHeader(http.StatusBadRequest)
			_, _ = io.WriteString(w, "{\"type\":\"error\",\"error\":{\"type\":\"invalid_request_error\",\"message\":\"`temperature` is not supported for this model.\"}}")
			return
		}
		anthropicSSE(w, anthropicDoneEvents...)
	}))
	defer srv.Close()
	p := fastAnthropicProvider(srv.URL)
	for i := 0; i < 2; i++ {
		if _, err := p.Generate(context.Background(), GenerateRequest{ModelID: "claude-haiku-5-5", Frame: anthropicTestFrame()}); err != nil {
			t.Fatalf("call %d: %v", i+1, err)
		}
	}
	if len(sent) != 3 || !sent[0] || sent[1] || sent[2] {
		t.Fatalf("temperature sent per request = %v, want [true false false]", sent)
	}
}
