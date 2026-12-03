package webui

import (
	"context"
	"fmt"
	"net"
	"os"
	"os/exec"
	"strings"
	"sync"
	"testing"
	"time"

	"github.com/chromedp/cdproto/log"
	"github.com/chromedp/cdproto/runtime"
	"github.com/chromedp/chromedp"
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

	srv, _, _ := newTestWebServer(t, nil)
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

	b := &browserSession{ctx: ctx, url: "http://" + ln.Addr().String() + "/"}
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
