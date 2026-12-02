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

func TestDropTruncatedCall(t *testing.T) {
	whole := wireToolCall{Name: "fs_read", Arguments: `{"path":"a"}`}
	cutOff := wireToolCall{Name: "fs_write", Arguments: `{"path":"big.py","content":"def f():\n    retu`}
	if kept, cut := dropTruncatedCall([]wireToolCall{whole, cutOff}, true); len(kept) != 1 || cut == nil || cut.Name != "fs_write" {
		t.Fatalf("kept=%v cut=%v", kept, cut)
	}
	// Only a response that stopped at the output limit can have a cut-off call; invalid arguments
	// otherwise are the model's mistake and go to the tool, which reports them.
	if kept, cut := dropTruncatedCall([]wireToolCall{whole, cutOff}, false); len(kept) != 2 || cut != nil {
		t.Fatalf("kept=%v cut=%v", kept, cut)
	}
	if kept, cut := dropTruncatedCall([]wireToolCall{cutOff, whole}, true); len(kept) != 2 || cut != nil {
		t.Fatalf("a complete last call must be kept: kept=%v cut=%v", kept, cut)
	}
	if kept, cut := dropTruncatedCall([]wireToolCall{{Name: "fs_list"}}, true); len(kept) != 1 || cut != nil {
		t.Fatalf("a call without arguments is complete: kept=%v cut=%v", kept, cut)
	}
}

// A recorded tool call whose arguments are not valid JSON must not poison the conversation:
// strict providers reject a request that replays it, which used to end the run.
func TestMalformedToolArgumentsAreReplayable(t *testing.T) {
	frame := compiler.CompiledFrame{Layer0: "sys", Structured: true, Layer2Entries: []compiler.LogEntry{
		{Kind: "turn", TurnIndex: 1, ToolName: "exec", ToolCallID: "c1", ArgsJSON: `{"command":"ls"}`, Observation: "exit_code=0"},
		{Kind: "turn", TurnIndex: 1, ToolName: "exec", ToolCallID: "c2", ArgsJSON: `{"command": "cd /workspace && python3 cron.py chec`, Observation: "TOOL ERROR: parse args for exec: unexpected end of JSON input"},
	}}
	seen := 0
	for _, m := range buildMessages(frame, false, false) {
		calls, _ := m["tool_calls"].([]map[string]any)
		for _, c := range calls {
			args := c["function"].(map[string]any)["arguments"].(string)
			var obj map[string]any
			if err := json.Unmarshal([]byte(args), &obj); err != nil {
				t.Fatalf("arguments sent back are not a JSON object: %q", args)
			}
			seen++
			if c["id"] == "c2" && !strings.Contains(obj["_unparsed_arguments"].(string), "cron.py chec") {
				t.Fatalf("the malformed call lost its text: %v", obj)
			}
			if c["id"] == "c1" && obj["command"] != "ls" {
				t.Fatalf("a valid call was altered: %v", obj)
			}
		}
	}
	if seen != 2 {
		t.Fatalf("saw %d tool calls, want 2", seen)
	}
}

func TestFSWriteAppend(t *testing.T) {
	ws := t.TempDir()
	r := &LocalToolRunner{}
	ctx := context.Background()
	for _, args := range []string{
		`{"path":"big.py","content":"a = 1\n"}`,
		`{"path":"big.py","content":"b = 2\n","append":true}`,
		`{"path":"new/part.py","content":"c = 3\n","append":true}`,
	} {
		if _, err := r.Execute(ctx, ToolCall{Name: "fs_write", ArgsJSON: args, WorkspaceDir: ws}); err != nil {
			t.Fatalf("%s: %v", args, err)
		}
	}
	if got, _ := wsReadFile(ws, "big.py"); string(got) != "a = 1\nb = 2\n" {
		t.Fatalf("big.py = %q", got)
	}
	if got, _ := wsReadFile(ws, "new/part.py"); string(got) != "c = 3\n" {
		t.Fatalf("appending to a missing file must create it; got %q", got)
	}
}

// A response that burns the whole output budget without a tool call must not end the run: the
// model is told and gets another turn. Repeated truncation still fails eventually.
func TestOutputTruncationIsRecoverable(t *testing.T) {
	ctx := context.Background()
	newEx := func(t *testing.T, fn func(int, GenerateRequest) (*GenerateResponse, error)) (*Executor, string) {
		st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = st.Close() })
		setupAccount(t, st, "acc_tr")
		ex := NewExecutor(st, &scriptedProvider{fn: fn}, &recordingToolRunner{}, compiler.WorkerProfile())
		_, br, err := ex.StartRun(ctx, RunRequest{WorkspacePath: t.TempDir(), GoalSpec: "x", AccountIDs: []string{"acc_tr"}})
		if err != nil {
			t.Fatal(err)
		}
		return ex, br
	}

	t.Run("one truncation is recovered and the model is told", func(t *testing.T) {
		calls := 0
		ex, br := newEx(t, func(_ int, req GenerateRequest) (*GenerateResponse, error) {
			calls++
			if calls == 1 {
				return nil, &OutputTruncatedError{MaxTokens: 16384}
			}
			if !strings.Contains(req.Frame.Layer2, "hit the 16384-token output limit") {
				t.Errorf("model was not told about the truncation; L2=%q", req.Frame.Layer2)
			}
			return &GenerateResponse{Done: true, FinalSummary: "ok", StateHash: "d"}, nil
		})
		res, err := ex.ExecuteBranch(ctx, br, 5)
		if err != nil || res.Status != StatusCompleted {
			t.Fatalf("res=%+v err=%v", res, err)
		}
	})

	t.Run("a tool call cut off part-way is not dispatched and the model is told to split it", func(t *testing.T) {
		calls := 0
		tools := &recordingToolRunner{}
		st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = st.Close() })
		setupAccount(t, st, "acc_tr")
		ex := NewExecutor(st, &scriptedProvider{fn: func(_ int, req GenerateRequest) (*GenerateResponse, error) {
			calls++
			if calls == 1 {
				return nil, &OutputTruncatedError{MaxTokens: 16384, PartialTool: "fs_write", PartialArgBytes: 51234, Usage: &GenerateResponse{OutputTokens: 16384}}
			}
			for _, want := range []string{"fs_write call was cut off", "NOT executed", "append=true", "Do not send the same call again"} {
				if !strings.Contains(req.Frame.Layer2, want) {
					t.Errorf("notice lacks %q; L2=%q", want, req.Frame.Layer2)
				}
			}
			return &GenerateResponse{Done: true, FinalSummary: "ok", StateHash: "d"}, nil
		}}, tools, compiler.WorkerProfile())
		_, br, err := ex.StartRun(ctx, RunRequest{WorkspacePath: t.TempDir(), GoalSpec: "x", AccountIDs: []string{"acc_tr"}})
		if err != nil {
			t.Fatal(err)
		}
		res, err := ex.ExecuteBranch(ctx, br, 5)
		if err != nil || res.Status != StatusCompleted {
			t.Fatalf("res=%+v err=%v", res, err)
		}
		if len(tools.calls) != 0 {
			t.Fatalf("a truncated call was dispatched: %+v", tools.calls)
		}
		if res.TotalTokens != 16384 {
			t.Fatalf("the discarded response's tokens were not counted: %d", res.TotalTokens)
		}
	})

	t.Run("complete calls run and the model is told about the one that was dropped", func(t *testing.T) {
		calls := 0
		tools := &recordingToolRunner{}
		st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = st.Close() })
		setupAccount(t, st, "acc_tr")
		ex := NewExecutor(st, &scriptedProvider{fn: func(_ int, req GenerateRequest) (*GenerateResponse, error) {
			calls++
			if calls == 1 {
				return &GenerateResponse{
					ToolCall:          &ToolCallSpec{Name: "fs_read", ArgsJSON: `{"path":"a.go"}`},
					TruncatedToolCall: "fs_patch",
					StateHash:         "r",
				}, nil
			}
			for _, want := range []string{"(fs_patch) was cut off", "the calls before it ran", "smaller fs_patch calls"} {
				if !strings.Contains(req.Frame.Layer2, want) {
					t.Errorf("notice lacks %q; L2=%q", want, req.Frame.Layer2)
				}
			}
			return &GenerateResponse{Done: true, FinalSummary: "ok", StateHash: "d"}, nil
		}}, tools, compiler.WorkerProfile())
		_, br, err := ex.StartRun(ctx, RunRequest{WorkspacePath: t.TempDir(), GoalSpec: "x", AccountIDs: []string{"acc_tr"}})
		if err != nil {
			t.Fatal(err)
		}
		if res, err := ex.ExecuteBranch(ctx, br, 5); err != nil || res.Status != StatusCompleted {
			t.Fatalf("res=%+v err=%v", res, err)
		}
		if len(tools.calls) != 1 || tools.calls[0].Name != "fs_read" {
			t.Fatalf("dispatched calls = %+v", tools.calls)
		}
	})

	t.Run("persistent truncation fails", func(t *testing.T) {
		ex, br := newEx(t, func(int, GenerateRequest) (*GenerateResponse, error) {
			return nil, &OutputTruncatedError{MaxTokens: 100}
		})
		_, err := ex.ExecuteBranch(ctx, br, 10)
		var tr *OutputTruncatedError
		if !errors.As(err, &tr) {
			t.Fatalf("want OutputTruncatedError after repeated truncation, got %v", err)
		}
	})
}
