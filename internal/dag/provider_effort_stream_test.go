package dag_test

import (
	"context"
	"encoding/json"
	"io"
	"net/http"
	"net/http/httptest"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/dag"
)

// Amazon Bedrock answers a request whose reasoning_effort it does not know with HTTP 200 and an
// error event in the stream. That must step the effort down and retry, like a 400 does, instead
// of ending the run: soma's default effort ("minimal") is not accepted everywhere.
func TestOpenAICompatProvider_EffortRejectedInsideStream(t *testing.T) {
	var efforts []any
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var body map[string]any
		_ = json.NewDecoder(r.Body).Decode(&body)
		efforts = append(efforts, body["reasoning_effort"])
		w.Header().Set("Content-Type", "text/event-stream")
		if body["reasoning_effort"] == "minimal" {
			_, _ = io.WriteString(w, `data: {"error":{"message":"JSON-RPC error -32602: 1 validation error for ChatCompletionRequest\nreasoning_effort\n  Input should be 'none', 'low', 'medium' or 'high' [type=literal_error, input_value='minimal']"}}`+"\n\n")
			return
		}
		_, _ = io.WriteString(w, `data: {"choices":[{"delta":{"content":"done"},"finish_reason":"stop"}],"usage":{"prompt_tokens":10,"completion_tokens":1}}`+"\n\n"+"data: [DONE]\n\n")
	}))
	defer srv.Close()

	prov := dag.NewOpenAICompatProvider(srv.URL+"/v1", "k")
	req := dag.GenerateRequest{ModelID: "zai.glm-5", TurnIndex: 1, Frame: compiler.CompiledFrame{Layer0: "sys", Layer2: "go"}}
	resp, err := prov.Generate(context.Background(), req)
	if err != nil {
		t.Fatalf("a rejected effort value inside the stream must be retried, got %v", err)
	}
	if !resp.Done || resp.FinalSummary != "done" {
		t.Fatalf("resp = %+v", resp)
	}
	if len(efforts) != 2 || efforts[0] != "minimal" || efforts[1] != "low" {
		t.Fatalf("efforts sent = %v, want [minimal low]", efforts)
	}
	// The outcome is remembered: the next call starts at the accepted value.
	if _, err := prov.Generate(context.Background(), req); err != nil {
		t.Fatal(err)
	}
	if len(efforts) != 3 || efforts[2] != "low" {
		t.Fatalf("efforts sent = %v, want a third call at low", efforts)
	}
}
