package webui

import (
	"context"
	"fmt"
	"net"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/chromedp/cdproto/log"
	"github.com/chromedp/cdproto/runtime"
	"github.com/chromedp/chromedp"

	"github.com/ra1ncandy/soma/internal/store"
)

// findChrome returns a Chromium/Chrome binary: SOMA_E2E_CHROME first, then PATH.
func findChrome() string {
	if p := strings.TrimSpace(os.Getenv("SOMA_E2E_CHROME")); p != "" {
		return p
	}
	for _, name := range []string{"chromium", "chromium-browser", "google-chrome", "google-chrome-stable"} {
		if p, err := exec.LookPath(name); err == nil {
			return p
		}
	}
	return ""
}

// browserSession is a headless browser pointed at a real dashboard server.
// Uncaught exceptions and console errors accumulate in errs.
type browserSession struct {
	ctx  context.Context
	url  string
	st   *store.Store
	ws   string
	mu   sync.Mutex
	errs []string
}

func (b *browserSession) record(format string, a ...any) {
	b.mu.Lock()
	defer b.mu.Unlock()
	b.errs = append(b.errs, fmt.Sprintf(format, a...))
}

func (b *browserSession) failOnErrors(t *testing.T) {
	t.Helper()
	b.mu.Lock()
	defer b.mu.Unlock()
	if len(b.errs) > 0 {
		t.Fatalf("browser reported %d error(s):\n  %s", len(b.errs), strings.Join(b.errs, "\n  "))
	}
}

func newBrowserSession(t *testing.T) *browserSession {
	t.Helper()
	chrome := findChrome()
	if chrome == "" {
		msg := "no Chromium/Chrome found (tried SOMA_E2E_CHROME, chromium, chromium-browser, google-chrome, google-chrome-stable)"
		if os.Getenv("SOMA_E2E_REQUIRE") == "1" {
			t.Fatal(msg + "; SOMA_E2E_REQUIRE=1 forbids skipping")
		}
		t.Skip(msg)
	}

	// Keep the dashboard away from the operator's real ~/.soma.
	t.Setenv("HOME", t.TempDir())

	srv, st, ws := newTestWebServer(t, nil)
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	srvCtx, srvCancel := context.WithCancel(context.Background())
	done := make(chan struct{})
	go func() { defer close(done); _ = srv.ServeListener(srvCtx, ln) }()
	t.Cleanup(func() { srvCancel(); <-done })

	opts := append([]chromedp.ExecAllocatorOption{}, chromedp.DefaultExecAllocatorOptions[:]...)
	opts = append(opts,
		chromedp.ExecPath(chrome),
		chromedp.UserDataDir(t.TempDir()),
		chromedp.Flag("headless", true),
		chromedp.Flag("disable-gpu", true),
		chromedp.WindowSize(1280, 800), // wide enough for the desktop sidebar layout
	)
	// Chromium refuses to start as root (typical in containers) without --no-sandbox.
	// SOMA_E2E_NO_SANDBOX=1 forces it where user namespaces are restricted (CI VMs).
	if os.Geteuid() == 0 || os.Getenv("SOMA_E2E_NO_SANDBOX") == "1" {
		opts = append(opts, chromedp.Flag("no-sandbox", true))
	}
	allocCtx, cancelAlloc := chromedp.NewExecAllocator(context.Background(), opts...)
	t.Cleanup(cancelAlloc)
	ctx, cancelCtx := chromedp.NewContext(allocCtx)
	t.Cleanup(cancelCtx)
	ctx, cancelTO := context.WithTimeout(ctx, 90*time.Second)
	t.Cleanup(cancelTO)

	b := &browserSession{ctx: ctx, url: "http://" + ln.Addr().String() + "/", st: st, ws: ws}
	chromedp.ListenTarget(ctx, func(ev any) {
		switch e := ev.(type) {
		case *runtime.EventExceptionThrown:
			d := e.ExceptionDetails
			txt := d.Text
			if d.Exception != nil {
				txt += " " + d.Exception.Description
			}
			b.record("uncaught exception: %s (line %d)", txt, d.LineNumber)
		case *runtime.EventConsoleAPICalled:
			if e.Type == runtime.APITypeError {
				var parts []string
				for _, a := range e.Args {
					parts = append(parts, strings.Trim(string(a.Value), `"`)+a.Description)
				}
				b.record("console.error: %s", strings.Join(parts, " "))
			}
		case *log.EventEntryAdded:
			if e.Entry.Level == log.LevelError {
				b.record("log error: %s (%s)", e.Entry.Text, e.Entry.URL)
			}
		}
	})
	if err := chromedp.Run(ctx, log.Enable(), runtime.Enable()); err != nil {
		t.Fatalf("start browser: %v", err)
	}
	return b
}

func (b *browserSession) run(t *testing.T, what string, actions ...chromedp.Action) {
	t.Helper()
	if err := chromedp.Run(b.ctx, actions...); err != nil {
		t.Fatalf("%s: %v", what, err)
	}
}

func withTimeout(d time.Duration, a chromedp.Action) chromedp.Action {
	return chromedp.ActionFunc(func(ctx context.Context) error {
		c, cancel := context.WithTimeout(ctx, d)
		defer cancel()
		return a.Do(c)
	})
}

func TestBrowserE2E_Dashboard(t *testing.T) {
	b := newBrowserSession(t)
	b.run(t, "load dashboard", chromedp.Navigate(b.url),
		withTimeout(20*time.Second, chromedp.WaitVisible("#goalInput", chromedp.ByID)))

	t.Run("views render without JS errors", func(t *testing.T) {
		for _, v := range []struct{ nav, section string }{
			{"approvals", "#viewApprovals"},
			{"connectors", "#viewConnectors"},
			{"memory", "#viewMemory"},
			{"desktop", "#viewDesktop"},
			{"harness", "#viewHarness"},
			{"tasks", "#viewTasks"},
		} {
			b.run(t, "open "+v.nav,
				chromedp.Click(fmt.Sprintf(`button.nav-item[data-view="%s"]`, v.nav), chromedp.ByQuery),
				withTimeout(10*time.Second, chromedp.WaitVisible(v.section, chromedp.ByQuery)),
				chromedp.Sleep(300*time.Millisecond))
		}
		b.failOnErrors(t)
	})

	t.Run("task with mock provider yields assistant reply", func(t *testing.T) {
		var text string
		b.run(t, "submit task",
			chromedp.Click(`button.nav-item[data-view="tasks"]`, chromedp.ByQuery),
			chromedp.WaitVisible("#goalInput", chromedp.ByID),
			chromedp.SendKeys("#goalInput", "say hello from the e2e test", chromedp.ByID),
			chromedp.Click("#startBtn", chromedp.ByID),
			withTimeout(45*time.Second, chromedp.Poll(
				`(() => { const m = document.querySelectorAll('.chat-msg-assistant'); return m.length > 0 && m[m.length-1].innerText.trim().length > 0; })()`,
				nil, chromedp.WithPollingTimeout(40*time.Second))),
			chromedp.Evaluate(`(() => { const m = document.querySelectorAll('.chat-msg-assistant'); return m[m.length-1].innerText; })()`, &text))
		if strings.TrimSpace(text) == "" {
			t.Fatal("assistant reply is empty")
		}
		t.Logf("assistant reply: %.120q", text)
		b.failOnErrors(t)
	})

	t.Run("settings models and providers", func(t *testing.T) {
		var text string
		b.run(t, "open settings",
			chromedp.Click(`button.nav-item[data-view="harness"]`, chromedp.ByQuery),
			withTimeout(10*time.Second, chromedp.WaitVisible("#viewHarness", chromedp.ByID)),
			chromedp.Click(`button[data-harness-tab="provider"]`, chromedp.ByQuery),
			withTimeout(15*time.Second, chromedp.Poll(
				`document.querySelector('#harnessFeed') && document.querySelector('#harnessFeed').innerText.includes('Models and providers')`,
				nil, chromedp.WithPollingTimeout(14*time.Second))),
			chromedp.Evaluate(`document.querySelector('#harnessFeed').innerText`, &text))
		if !strings.Contains(text, "Models and providers") {
			t.Fatalf("provider UI missing heading; got %q", text)
		}
		b.failOnErrors(t)
	})

	t.Run("mobile viewport composer usable", func(t *testing.T) {
		var vis bool
		var typed string
		b.run(t, "mobile composer",
			chromedp.EmulateViewport(390, 844, chromedp.EmulateMobile),
			chromedp.Navigate(b.url),
			withTimeout(20*time.Second, chromedp.WaitVisible("#goalInput", chromedp.ByID)),
			chromedp.Evaluate(`(() => { const r = document.querySelector('#goalInput').getBoundingClientRect();
				return r.width > 40 && r.height > 10 && r.left >= 0 && r.right <= window.innerWidth + 1 && r.top < window.innerHeight; })()`, &vis),
			chromedp.SendKeys("#goalInput", "mobile ok", chromedp.ByID),
			chromedp.Value("#goalInput", &typed, chromedp.ByID))
		if !vis {
			t.Error("task input not fully visible at 390px")
		}
		if typed != "mobile ok" {
			t.Errorf("task input not usable, value=%q", typed)
		}
		b.failOnErrors(t)
	})
}

// shot saves a screenshot when SOMA_E2E_SCREENSHOT_DIR is set, so a state that is hard to reach by
// hand (an approval waiting on a person) can be looked at as well as asserted on.
func (b *browserSession) shot(t *testing.T, name string) {
	t.Helper()
	dir := strings.TrimSpace(os.Getenv("SOMA_E2E_SCREENSHOT_DIR"))
	if dir == "" {
		return
	}
	var png []byte
	if err := chromedp.Run(b.ctx, chromedp.CaptureScreenshot(&png)); err != nil {
		t.Logf("screenshot %s: %v", name, err)
		return
	}
	if err := os.MkdirAll(dir, 0o755); err == nil {
		_ = os.WriteFile(filepath.Join(dir, name+".png"), png, 0o644)
	}
}

// TestBrowserE2E_ApprovalPending drives the dashboard's most safety-critical state in a real
// browser: a run stopped on an approval. It checks every place that state must be visible (task
// list, rail badge, inspector, and the strip that replaces the inspector on narrow screens), then
// approves it from the page and waits for the run to resume and finish.
func TestBrowserE2E_ApprovalPending(t *testing.T) {
	b := newBrowserSession(t)
	ctx := context.Background()

	run := store.Run{ID: "run_e2e_approval", Title: "Deploy config", WorkspacePath: b.ws, WorkspaceKind: "git", GoalSpec: "Write approved_config.yaml"}
	if err := b.st.CreateRun(ctx, run); err != nil {
		t.Fatal(err)
	}
	br := store.Branch{ID: "br_e2e_approval", RunID: run.ID, Label: "main", Status: "suspended_approval", WorkspaceDir: b.ws, WorkspaceStrategy: "direct"}
	if err := b.st.CreateBranch(ctx, br); err != nil {
		t.Fatal(err)
	}
	if err := b.st.PrepareAction(ctx, store.ActionJournalEntry{
		ActionID: "act_e2e_write", RunID: run.ID, BranchID: br.ID, TurnIndex: 1,
		ToolName: "write_file", ArgsJSON: "{\"path\":\"approved_config.yaml\",\"content\":\"env: production\\n\"}",
		ArgsHash: "hash_e2e", EffectClass: "mutating_local", IdempotencyKey: "idem_e2e_write", Status: "prepared",
	}); err != nil {
		t.Fatal(err)
	}
	if err := b.st.InsertInboxItem(ctx, store.InboxItem{
		ID: "inb_e2e_approval", RunID: run.ID, BranchID: br.ID, ItemKind: "approval",
		Title: "Approve write_file", Summary: "Write production config", ArtifactRef: "act_e2e_write", Urgency: "high",
	}); err != nil {
		t.Fatal(err)
	}

	taskURL := b.url + "#tasks/" + run.ID + "/" + br.ID
	// visibleText returns an element's text only when it is actually shown.
	const visibleJS = "(() => { const n = document.querySelector(%q); return n && !n.classList.contains('hidden') && n.getClientRects().length ? n.innerText : ''; })()"
	const waitJS = "(() => { const n = document.querySelector(%q); return !!n && !n.classList.contains('hidden') && n.getClientRects().length > 0 && n.innerText.includes(%q); })()"
	textOf := func(sel string) string {
		var out string
		b.run(t, "read "+sel, chromedp.Evaluate(fmt.Sprintf(visibleJS, sel), &out))
		return out
	}
	waitText := func(sel, want string) {
		b.run(t, "wait for "+want+" in "+sel, withTimeout(15*time.Second, chromedp.Poll(
			fmt.Sprintf(waitJS, sel, want), nil, chromedp.WithPollingTimeout(14*time.Second))))
	}

	t.Run("wide: inspector, task list and rail all show it", func(t *testing.T) {
		b.run(t, "open the waiting task", chromedp.EmulateViewport(1440, 900), chromedp.Navigate(taskURL))
		waitText("#inlineApprovalsBar", "Approve write_file")
		b.shot(t, "approval-wide")
		if got := textOf("#inlineApprovalsBar"); !strings.Contains(got, "Approve and resume") || !strings.Contains(got, "Dismiss") {
			t.Errorf("inspector approval panel is missing its actions: %q", got)
		}
		if got := textOf("#runStatusPanel"); !strings.Contains(got, "Waiting for your approval") {
			t.Errorf("status panel does not show the approval stage: %q", got)
		}
		if got := textOf("#taskList"); !strings.Contains(got, "Needs approval") {
			t.Errorf("task list row does not say it needs approval: %q", got)
		}
		if got := textOf("#approvalsBadge"); strings.TrimSpace(got) != "1" {
			t.Errorf("rail badge = %q, want 1", got)
		}
		if got := textOf("#filterCountAttention"); strings.TrimSpace(got) != "1" {
			t.Errorf("Needs you filter count = %q, want 1", got)
		}
		if got := textOf("#inspNotice"); got != "" {
			t.Errorf("the strip should stay hidden while the inspector is open, got %q", got)
		}
		if got := textOf("#resumeBtn"); got != "" {
			t.Errorf("a separate Resume must not compete with Approve and resume, got %q", got)
		}
		b.failOnErrors(t)
	})

	t.Run("narrow: strip above the conversation replaces the inspector", func(t *testing.T) {
		for _, vp := range []struct{ w, h int64 }{{1100, 800}, {390, 844}} {
			b.run(t, fmt.Sprintf("reload at %dx%d", vp.w, vp.h),
				chromedp.EmulateViewport(vp.w, vp.h), chromedp.Navigate(taskURL), chromedp.Reload())
			waitText("#inspNotice", "Needs your approval: Approve write_file")
			b.shot(t, fmt.Sprintf("approval-%d", vp.w))
			var inView bool
			b.run(t, "strip position", chromedp.Evaluate(
				"(() => { const r = document.querySelector('#inspNotice').getBoundingClientRect(); return r.width > 100 && r.left >= 0 && r.right <= window.innerWidth + 1 && r.top >= 0 && r.bottom <= window.innerHeight; })()", &inView))
			if !inView {
				t.Errorf("approval strip is not fully on screen at %dpx", vp.w)
			}
			if got := textOf("#inspNotice"); !strings.Contains(got, "Approve") || !strings.Contains(got, "Review") {
				t.Errorf("approval strip at %dpx is missing its actions: %q", vp.w, got)
			}
		}
		b.failOnErrors(t)
	})

	t.Run("approve and resume from the page", func(t *testing.T) {
		b.run(t, "approve",
			chromedp.EmulateViewport(1440, 900), chromedp.Navigate(taskURL), chromedp.Reload(),
			withTimeout(15*time.Second, chromedp.WaitVisible("#inlineApprovalsBar .btn-primary", chromedp.ByQuery)),
			chromedp.Click("#inlineApprovalsBar .btn-primary", chromedp.ByQuery))
		deadline := time.Now().Add(15 * time.Second)
		var status string
		for time.Now().Before(deadline) {
			if cur, err := b.st.GetBranch(ctx, br.ID); err == nil {
				status = cur.Status
				if status == "completed" {
					break
				}
			}
			time.Sleep(50 * time.Millisecond)
		}
		if status != "completed" {
			t.Fatalf("branch did not resume to completed after approval, status=%q", status)
		}
		waitText("#taskStatusPill", "Done")
		b.shot(t, "approval-resolved")
		if got := textOf("#inlineApprovalsBar"); got != "" {
			t.Errorf("approval panel still visible after approving: %q", got)
		}
		if got := textOf("#approvalsBadge"); got != "" {
			t.Errorf("rail badge still visible after approving: %q", got)
		}
		b.failOnErrors(t)
	})
}
