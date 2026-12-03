package bridge

import (
	"context"
	"path/filepath"
	"sync"
	"testing"
	"time"

	"github.com/ra1ncandy/soma/internal/store"
)

// startRecordingGateway returns a paired Gateway whose kernel records every StartRunRequest
// and answers with a new branch per new run.
func startRecordingGateway(t *testing.T) (*Gateway, func() []StartRunRequest) {
	t.Helper()
	ws := t.TempDir()
	somaDir := filepath.Join(ws, ".soma")
	st, err := store.Open(somaDir)
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = st.Close() })

	var mu sync.Mutex
	var seen []StartRunRequest
	runs := 0
	ks, err := NewKernelServer(st, ServerConfig{
		SomaDir:      somaDir,
		WorkspaceDir: ws,
		RunStarter: func(_ context.Context, req StartRunRequest) (StartRunResponse, error) {
			mu.Lock()
			defer mu.Unlock()
			seen = append(seen, req)
			if req.ContinueBranchID != "" {
				return StartRunResponse{RunID: "run-of-" + req.ContinueBranchID, BranchID: req.ContinueBranchID, Status: "completed", Summary: "more: " + req.Goal, Continued: true}, nil
			}
			runs++
			id := string(rune('a' + runs - 1))
			return StartRunResponse{RunID: "run-" + id, BranchID: "br-" + id, Status: "completed", Summary: "done: " + req.Goal}, nil
		},
	})
	if err != nil {
		t.Fatal(err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	t.Cleanup(cancel)
	go func() { _ = ks.Start(ctx) }()
	client := NewClient(ks.SocketPath(), ks.Token())
	deadline := time.Now().Add(2 * time.Second)
	for time.Now().Before(deadline) {
		if h, hErr := client.Health(ctx); hErr == nil && h.OK {
			break
		}
		time.Sleep(10 * time.Millisecond)
	}
	gw := NewGateway(client, somaDir)
	gw.SetStaticAllowlist("slack", []string{"U1", "U2"})
	return gw, func() []StartRunRequest {
		mu.Lock()
		defer mu.Unlock()
		return append([]StartRunRequest(nil), seen...)
	}
}

func dm(sender, text string) InboundMessage {
	return InboundMessage{Channel: "slack", SenderID: sender, Target: "D-" + sender, Text: text, IsDM: true}
}

func TestGatewayContinuesTheChatsConversation(t *testing.T) {
	ctx := context.Background()
	gw, seen := startRecordingGateway(t)

	if reply, err := gw.HandleInbound(ctx, dm("U1", "rename the flag")); err != nil || reply != "done: rename the flag" {
		t.Fatalf("first message: reply=%q err=%v", reply, err)
	}
	if reply, err := gw.HandleInbound(ctx, dm("U1", "and update the docs")); err != nil || reply != "more: and update the docs" {
		t.Fatalf("second message: reply=%q err=%v", reply, err)
	}
	// Another person's chat is a separate conversation.
	if reply, err := gw.HandleInbound(ctx, dm("U2", "what changed?")); err != nil || reply != "done: what changed?" {
		t.Fatalf("other chat: reply=%q err=%v", reply, err)
	}

	reqs := seen()
	if len(reqs) != 3 {
		t.Fatalf("expected 3 kernel requests, got %d", len(reqs))
	}
	if reqs[0].ContinueBranchID != "" {
		t.Errorf("first message must start a run, asked to continue %q", reqs[0].ContinueBranchID)
	}
	if reqs[1].ContinueBranchID != "br-a" {
		t.Errorf("second message must continue br-a, got %q", reqs[1].ContinueBranchID)
	}
	if reqs[2].ContinueBranchID != "" {
		t.Errorf("a different chat must not continue U1's conversation, got %q", reqs[2].ContinueBranchID)
	}

	// A new Gateway on the same directory (a restart) still knows the conversation.
	gw2 := NewGateway(gw.client, filepath.Dir(gw.sessionsPath))
	gw2.SetStaticAllowlist("slack", []string{"U1"})
	if _, err := gw2.HandleInbound(ctx, dm("U1", "one more thing")); err != nil {
		t.Fatal(err)
	}
	if got := seen()[3].ContinueBranchID; got != "br-a" {
		t.Errorf("after a restart the chat must continue br-a, got %q", got)
	}
}

func TestGatewayNewCommandAndIdleWindowStartFresh(t *testing.T) {
	ctx := context.Background()
	gw, seen := startRecordingGateway(t)

	if _, err := gw.HandleInbound(ctx, dm("U1", "first")); err != nil {
		t.Fatal(err)
	}
	if reply, err := gw.HandleInbound(ctx, dm("U1", "/new")); err != nil || reply != "Started a new conversation." {
		t.Fatalf("/new: reply=%q err=%v", reply, err)
	}
	if _, err := gw.HandleInbound(ctx, dm("U1", "second")); err != nil {
		t.Fatal(err)
	}
	if got := seen()[1].ContinueBranchID; got != "" {
		t.Errorf("after /new the next message must start a run, asked to continue %q", got)
	}

	// The conversation lapses once the chat has been quiet for longer than the idle window.
	gw.mu.Lock()
	rec := gw.sessions["operator:slack:U1"]
	rec.UpdatedAt = time.Now().Add(-gw.conversationIdle - time.Minute)
	gw.sessions["operator:slack:U1"] = rec
	gw.mu.Unlock()
	if _, err := gw.HandleInbound(ctx, dm("U1", "third, the next day")); err != nil {
		t.Fatal(err)
	}
	if got := seen()[2].ContinueBranchID; got != "" {
		t.Errorf("a lapsed conversation must not be continued, asked to continue %q", got)
	}

	// With the window set to zero every message is a new run.
	gw.conversationIdle = 0
	if _, err := gw.HandleInbound(ctx, dm("U1", "fourth")); err != nil {
		t.Fatal(err)
	}
	if got := seen()[3].ContinueBranchID; got != "" {
		t.Errorf("continuity is off, yet the message asked to continue %q", got)
	}
}

func TestConversationIdleFromEnv(t *testing.T) {
	for in, want := range map[string]time.Duration{
		"":        DefaultConversationIdle,
		"2h":      2 * time.Hour,
		"0":       0,
		"off":     0,
		"garbage": DefaultConversationIdle,
	} {
		t.Setenv("SOMA_BRIDGE_CONVERSATION_IDLE", in)
		if got := conversationIdleFromEnv(); got != want {
			t.Errorf("SOMA_BRIDGE_CONVERSATION_IDLE=%q: got %v, want %v", in, got, want)
		}
	}
}

// The kernel's own run starter continues a real branch: the second message lands on the first
// message's branch, and a branch that cannot take a message gets a new run instead.
func TestKernelServerContinuesBranch(t *testing.T) {
	ctx := context.Background()
	st, _, client, _ := startTestKernelServer(t)

	first, err := client.StartRun(ctx, StartRunRequest{Goal: "first message", Source: "test", Sync: true, MaxTurns: 5})
	if err != nil || first.BranchID == "" {
		t.Fatalf("first run: %+v err=%v", first, err)
	}
	second, err := client.StartRun(ctx, StartRunRequest{Goal: "second message", Source: "test", Sync: true, MaxTurns: 5, ContinueBranchID: first.BranchID})
	if err != nil {
		t.Fatalf("follow-up: %v", err)
	}
	if !second.Continued || second.BranchID != first.BranchID || second.RunID != first.RunID {
		t.Fatalf("follow-up did not continue the branch: first=%+v second=%+v", first, second)
	}
	runs, err := st.ListRuns(ctx)
	if err != nil || len(runs) != 1 {
		t.Fatalf("expected one run after a follow-up, got %d (err=%v)", len(runs), err)
	}

	// A branch waiting on the operator is left alone.
	br, err := st.GetBranch(ctx, first.BranchID)
	if err != nil {
		t.Fatal(err)
	}
	if err := st.UpdateBranchStatus(ctx, br.ID, "suspended_approval", br.ActiveAccountID, 0); err != nil {
		t.Fatal(err)
	}
	third, err := client.StartRun(ctx, StartRunRequest{Goal: "third message", Source: "test", Sync: true, MaxTurns: 5, ContinueBranchID: first.BranchID})
	if err != nil {
		t.Fatalf("third: %v", err)
	}
	if third.Continued || third.BranchID == first.BranchID {
		t.Fatalf("a branch awaiting approval must not be continued: %+v", third)
	}
	// A branch that no longer exists also falls back to a new run.
	fourth, err := client.StartRun(ctx, StartRunRequest{Goal: "fourth", Source: "test", Sync: true, MaxTurns: 5, ContinueBranchID: "no-such-branch"})
	if err != nil || fourth.Continued || fourth.BranchID == "" {
		t.Fatalf("unknown branch must start a new run: %+v err=%v", fourth, err)
	}
}
