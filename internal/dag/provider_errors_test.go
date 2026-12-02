package dag

import (
	"context"
	"errors"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"
	"time"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/store"
)

func TestClassifyProviderError(t *testing.T) {
	hdr := func(kv ...string) http.Header {
		h := http.Header{}
		for i := 0; i+1 < len(kv); i += 2 {
			h.Set(kv[i], kv[i+1])
		}
		return h
	}
	cases := []struct {
		name   string
		status int
		header http.Header
		body   string
		want   ErrorClass
		retry  time.Duration
	}{
		{"openai bad key", 401, nil, `{"error":{"message":"Incorrect API key provided: sk-proj-********abcd. You can find your API key at https://platform.openai.com/account/api-keys.","type":"invalid_request_error","code":"invalid_api_key"}}`, ClassAuth, 0},
		{"anthropic bad key", 401, nil, `{"type":"error","error":{"type":"authentication_error","message":"invalid x-api-key"}}`, ClassAuth, 0},
		{"403 invalid key", 403, nil, `{"error":{"message":"Invalid API key","type":"invalid_request_error"}}`, ClassAuth, 0},
		{"openrouter 401", 401, nil, `{"error":{"message":"No auth credentials found","code":401}}`, ClassAuth, 0},
		{"anthropic credit balance on 400", 400, nil, `{"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low to access the Anthropic API. Please go to Plans & Billing to upgrade or purchase credits."}}`, ClassNoCredit, 0},
		{"openai insufficient_quota on 429", 429, hdr("Retry-After", "20"), `{"error":{"message":"You exceeded your current quota, please check your plan and billing details.","type":"insufficient_quota","param":null,"code":"insufficient_quota"}}`, ClassNoCredit, 0},
		{"openrouter 402", 402, nil, `{"error":{"message":"Insufficient credits. Add more using https://openrouter.ai/credits","code":402}}`, ClassNoCredit, 0},
		{"bare 402", 402, nil, `payment required`, ClassNoCredit, 0},
		{"anthropic permission", 403, nil, `{"type":"error","error":{"type":"permission_error","message":"Your API key does not have permission to use the specified resource."}}`, ClassPermission, 0},
		{"openai model access", 403, nil, `{"error":{"message":"Project proj_x does not have access to model gpt-9","type":"invalid_request_error","code":"model_not_found"}}`, ClassPermission, 0},
		{"openai 404 model", 404, nil, `{"error":{"message":"The model ` + "`gpt-9`" + ` does not exist or you do not have access to it.","type":"invalid_request_error","code":"model_not_found"}}`, ClassModelNotFound, 0},
		{"anthropic 404 model", 404, nil, `{"type":"error","error":{"type":"not_found_error","message":"model: claude-nope"}}`, ClassModelNotFound, 0},
		{"400 model does not exist", 400, nil, `{"error":{"message":"The model nope-1 does not exist","type":"invalid_request_error"}}`, ClassModelNotFound, 0},
		{"openrouter 400 invalid model", 400, nil, `{"error":{"message":"nope/x is not a valid model ID","code":400}}`, ClassModelNotFound, 0},
		{"openai per-minute 429", 429, hdr("Retry-After", "7"), `{"error":{"message":"Rate limit reached for gpt-4 in organization org-x on requests per min (RPM): Limit 3, Used 3, Requested 1. Please try again in 20s.","type":"requests","code":"rate_limit_exceeded"}}`, ClassRateLimited, 7 * time.Second},
		{"openai tokens per min says request too large", 429, nil, `{"error":{"message":"Request too large for gpt-4 on tokens per min (TPM): Limit 10000, Requested 12000.","type":"tokens","code":"rate_limit_exceeded"}}`, ClassRateLimited, 0},
		{"anthropic 429", 429, hdr("Retry-After", "30"), `{"type":"error","error":{"type":"rate_limit_error","message":"Number of request tokens has exceeded your per-minute rate limit"}}`, ClassRateLimited, 30 * time.Second},
		{"openrouter 429", 429, nil, `{"error":{"message":"Rate limit exceeded: free-models-per-min.","code":429}}`, ClassRateLimited, 0},
		{"huge retry-after on a rate limit is capped", 429, hdr("Retry-After", "999999"), `{"error":{"type":"rate_limit_error","message":"slow down"}}`, ClassRateLimited, time.Hour},
		{"openai per-day 429", 429, hdr("X-Ratelimit-Reset-Requests", "6h0m0s"), `{"error":{"message":"Rate limit reached for gpt-4 on requests per day (RPD): Limit 200, Used 200.","type":"requests","code":"rate_limit_exceeded"}}`, ClassQuotaWindow, 6 * time.Hour},
		{"subscription usage limit", 429, hdr("Retry-After", "7200"), `{"error":{"type":"rate_limit_error","message":"You have reached your usage limit. Your limit will reset in 2 hours."}}`, ClassQuotaWindow, 2 * time.Hour},
		{"weekly limit on 403", 403, nil, `{"error":{"message":"Weekly limit reached. Try again in 3 days 4 hours."}}`, ClassQuotaWindow, 76 * time.Hour},
		{"monthly limit no reset time", 429, nil, `{"error":{"message":"Monthly spending limit exceeded"}}`, ClassQuotaWindow, 0},
		{"anthropic context", 400, nil, `{"type":"error","error":{"type":"invalid_request_error","message":"prompt is too long: 250000 tokens > 200000 maximum"}}`, ClassTooLarge, 0},
		{"openai context", 400, nil, `{"error":{"message":"This model's maximum context length is 128000 tokens. However, your messages resulted in 130000 tokens.","type":"invalid_request_error","code":"context_length_exceeded"}}`, ClassTooLarge, 0},
		{"openrouter context", 400, nil, `{"error":{"message":"This endpoint's maximum context length is 32768 tokens. However, you requested about 40000 tokens.","code":400}}`, ClassTooLarge, 0},
		{"413", 413, nil, `{"type":"error","error":{"type":"request_too_large","message":"Request exceeds the maximum allowed number of bytes."}}`, ClassTooLarge, 0},
		{"anthropic 529", 529, nil, `{"type":"error","error":{"type":"overloaded_error","message":"Overloaded"}}`, ClassOverloaded, 0},
		{"503", 503, nil, `service unavailable`, ClassOverloaded, 0},
		{"500", 500, nil, `{"type":"error","error":{"type":"api_error","message":"Internal server error"}}`, ClassServer, 0},
		{"502 html", 502, nil, `<html>Bad gateway</html>`, ClassServer, 0},
		{"unknown 400", 400, nil, `{"error":{"message":"messages.3: tool_use ids must be unique"}}`, ClassUnknown, 0},
		{"stream: anthropic credit inside a 200", 0, nil, `{"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low to access the Anthropic API."}}`, ClassNoCredit, 0},
		{"stream: overloaded", 0, nil, `{"error":{"type":"overloaded_error","message":"Overloaded"}}`, ClassOverloaded, 0},
		{"stream: rate limit", 0, nil, `{"error":{"type":"rate_limit_error","message":"slow down"}}`, ClassRateLimited, 0},
		{"stream: bad key", 0, nil, `{"error":{"type":"authentication_error","message":"invalid x-api-key"}}`, ClassAuth, 0},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			got := ClassifyProviderError(tc.status, tc.header, []byte(tc.body))
			if got.Class != tc.want {
				t.Fatalf("class = %s, want %s (message %q)", got.Class, tc.want, got.Message)
			}
			if tc.retry > 0 {
				// Message-derived waits are approximate; header-derived ones are exact.
				if d := got.RetryAfter - tc.retry; d < -2*time.Second || d > 2*time.Second {
					t.Fatalf("RetryAfter = %s, want about %s", got.RetryAfter, tc.retry)
				}
			}
			if len(got.Message) > maxProviderMessage+4 {
				t.Fatalf("message not trimmed: %d bytes", len(got.Message))
			}
		})
	}
}

func TestProviderErrorWrapsExistingTypes(t *testing.T) {
	c := ProviderErrorContext{BaseURL: "https://api.example.com/v1#responses", ModelID: "m-1", AccountID: "acct"}
	var rl *RateLimitError
	var tr *TransientError
	var pe *ProviderError

	err := NewProviderError(c, 429, http.Header{"Retry-After": {"12"}}, []byte(`{"error":{"code":"rate_limit_exceeded","message":"slow"}}`))
	if !errors.As(err, &rl) || rl.RetryAfter != 12*time.Second || !errors.As(err, &pe) || pe.Host != "api.example.com" {
		t.Fatalf("429: %T %v", err, err)
	}
	err = NewProviderError(c, 529, nil, []byte(`{"error":{"type":"overloaded_error","message":"Overloaded"}}`))
	if !errors.As(err, &tr) || tr.StatusCode != 529 {
		t.Fatalf("529: %T %v", err, err)
	}
	// With no Retry-After the existing short default is kept.
	err = NewProviderError(c, 429, nil, []byte(`{"error":{"code":"rate_limit_exceeded","message":"slow"}}`))
	if !errors.As(err, &rl) || rl.RetryAfter != 15*time.Second {
		t.Fatalf("default wait: %v", err)
	}
	// insufficient_quota is not a rate limit.
	err = NewProviderError(c, 429, nil, []byte(`{"error":{"code":"insufficient_quota","message":"You exceeded your current quota"}}`))
	if errors.As(err, &rl) || errors.As(err, &tr) || !errors.As(err, &pe) || pe.Class != ClassNoCredit {
		t.Fatalf("insufficient_quota must be a plain no-credit error: %T %v", err, err)
	}
}

func TestProviderErrorMessagesNameCauseAndAction(t *testing.T) {
	c := ProviderErrorContext{BaseURL: "https://api.openai.com/v1", ModelID: "gpt-x", AccountID: "x"}
	for status, want := range map[int][]string{
		401: {`rejected the API key for account "x" (HTTP 401)`, "Settings → Models & Providers", "SOMA_API_KEY"},
		402: {"no credit", "SOMA_API_KEY"},
		403: {"refused this key access", "SOMA_MODEL"},
		404: {`"gpt-x"`, "SOMA_MODEL", "SOMA_API_BASE"},
		429: {"rate limiting", "soma account status", "soma account reset-cooldown"},
		413: {"larger than", "context window"},
		529: {"overloaded", "soma account add"},
	} {
		msg := NewProviderError(c, status, nil, []byte(`{"error":{"message":"boom"}}`)).Error()
		for _, w := range want {
			if !strings.Contains(msg, w) {
				t.Errorf("HTTP %d message lacks %q: %s", status, w, msg)
			}
		}
	}
	msg := NewProviderError(c, 429, http.Header{"Retry-After": {"7200"}}, []byte(`{"error":{"message":"Daily limit reached"}}`)).Error()
	if !strings.Contains(msg, "usage limit") || !strings.Contains(msg, "2h0m0s") {
		t.Errorf("quota window message: %s", msg)
	}
}

const leakyKey = "sk-live-0123456789abcdefSECRET"

// No request header or key reaches an error string, even when the provider echoes it back.
func TestProviderErrorsNeverContainKeys(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		w.WriteHeader(401)
		// A hostile or careless upstream echoing the credentials it received.
		_, _ = w.Write([]byte(`{"error":{"message":"Incorrect API key provided: ` + leakyKey + `. Authorization: Bearer ` + leakyKey + ` x-api-key=` + leakyKey + `"}}`))
	}))
	defer srv.Close()
	for name, p := range map[string]ModelProvider{
		"chat":      NewProvider(srv.URL+"/v1", leakyKey),
		"anthropic": fastAnthropicProvider(srv.URL),
		"responses": NewProvider(srv.URL+"/v1#responses", leakyKey),
	} {
		if ap, ok := p.(*AnthropicProvider); ok {
			ap.APIKey = leakyKey
		}
		_, err := p.Generate(context.Background(), GenerateRequest{ModelID: "m", AccountID: "a", Frame: anthropicTestFrame()})
		if err == nil {
			t.Fatalf("%s: expected an error", name)
		}
		var pe *ProviderError
		if !errors.As(err, &pe) || pe.Class != ClassAuth {
			t.Fatalf("%s: want an auth ProviderError, got %T %v", name, err, err)
		}
		for _, bad := range []string{leakyKey, "0123456789abcdef", "Bearer "} {
			if strings.Contains(err.Error(), bad) || strings.Contains(pe.Summary(), bad) {
				t.Errorf("%s: error leaks %q: %s", name, bad, err)
			}
		}
	}
}

// A 401 or 402 is final: one request, no retry, no rate-limit error, on every protocol.
func TestAuthAndCreditErrorsAreNotRetried(t *testing.T) {
	for _, tc := range []struct {
		status int
		body   string
		want   ErrorClass
	}{
		{401, `{"error":{"type":"authentication_error","message":"invalid x-api-key"}}`, ClassAuth},
		{402, `{"error":{"message":"Insufficient credits","code":402}}`, ClassNoCredit},
		{429, `{"error":{"type":"insufficient_quota","code":"insufficient_quota","message":"You exceeded your current quota"}}`, ClassNoCredit},
	} {
		var calls atomic.Int32
		srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
			calls.Add(1)
			w.Header().Set("Retry-After", "1")
			w.WriteHeader(tc.status)
			_, _ = w.Write([]byte(tc.body))
		}))
		for name, p := range map[string]ModelProvider{
			"chat":      NewProvider(srv.URL+"/v1", "k"),
			"anthropic": fastAnthropicProvider(srv.URL),
			"responses": NewProvider(srv.URL+"/v1#responses", "k"),
		} {
			calls.Store(0)
			_, err := p.Generate(context.Background(), GenerateRequest{ModelID: "m", AccountID: "a", Frame: anthropicTestFrame()})
			var pe *ProviderError
			var rl *RateLimitError
			var tr *TransientError
			if !errors.As(err, &pe) || pe.Class != tc.want || errors.As(err, &rl) || errors.As(err, &tr) {
				t.Errorf("%s HTTP %d: got %T %v", name, tc.status, err, err)
			}
			if n := calls.Load(); n != 1 {
				t.Errorf("%s HTTP %d: %d requests, want 1", name, tc.status, n)
			}
		}
		srv.Close()
	}
}

// An Anthropic credit error delivered as an SSE error event inside an HTTP 200 is recognised and
// is not retried; an overloaded event still is.
func TestAnthropicMidStreamCreditErrorIsClassified(t *testing.T) {
	var calls atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		calls.Add(1)
		anthropicSSE(w,
			`{"type":"message_start","message":{"usage":{"input_tokens":5}}}`,
			`{"type":"error","error":{"type":"invalid_request_error","message":"Your credit balance is too low to access the Anthropic API."}}`)
	}))
	defer srv.Close()
	_, err := fastAnthropicProvider(srv.URL).Generate(context.Background(), GenerateRequest{ModelID: "claude-x", AccountID: "a", Frame: anthropicTestFrame()})
	var pe *ProviderError
	var tr *TransientError
	if !errors.As(err, &pe) || pe.Class != ClassNoCredit || !pe.Stream || errors.As(err, &tr) {
		t.Fatalf("got %T %v", err, err)
	}
	if calls.Load() != 1 {
		t.Fatalf("a credit error must not be retried: %d requests", calls.Load())
	}
	if !strings.Contains(err.Error(), "no credit") || !strings.Contains(err.Error(), "mid-stream") {
		t.Fatalf("message: %v", err)
	}
}

// The same for chat completions streams.
func TestChatMidStreamErrorIsClassified(t *testing.T) {
	var calls atomic.Int32
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		calls.Add(1)
		w.Header().Set("Content-Type", "text/event-stream")
		_, _ = w.Write([]byte("data: {\"error\":{\"message\":\"Insufficient credits\",\"code\":\"insufficient_quota\"}}\n\n"))
	}))
	defer srv.Close()
	_, err := NewProvider(srv.URL+"/v1", "k").Generate(context.Background(), GenerateRequest{ModelID: "m", AccountID: "a", Frame: anthropicTestFrame()})
	var pe *ProviderError
	if !errors.As(err, &pe) || pe.Class != ClassNoCredit || calls.Load() != 1 {
		t.Fatalf("got %T %v after %d calls", err, err, calls.Load())
	}
}

// A real rate limit that asks for longer than Anthropic's inline wait budget still comes back as
// a RateLimitError carrying the provider's Retry-After.
func TestAnthropicRateLimitWithRetryAfterStillTyped(t *testing.T) {
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, _ *http.Request) {
		w.Header().Set("Retry-After", "600")
		w.WriteHeader(429)
		_, _ = w.Write([]byte(`{"type":"error","error":{"type":"rate_limit_error","message":"too many"}}`))
	}))
	defer srv.Close()
	_, err := fastAnthropicProvider(srv.URL).Generate(context.Background(), GenerateRequest{ModelID: "m", AccountID: "a", Frame: anthropicTestFrame()})
	var rl *RateLimitError
	var pe *ProviderError
	if !errors.As(err, &rl) || rl.RetryAfter != 10*time.Minute || !errors.As(err, &pe) || pe.Class != ClassRateLimited {
		t.Fatalf("got %T %v", err, err)
	}
}

type accountErrProvider struct {
	err   map[string]error // by account id
	calls []string
}

func (p *accountErrProvider) Generate(_ context.Context, req GenerateRequest) (*GenerateResponse, error) {
	p.calls = append(p.calls, req.AccountID)
	if err := p.err[req.AccountID]; err != nil {
		return nil, err
	}
	return &GenerateResponse{Done: true, FinalSummary: "ok", StateHash: "done"}, nil
}

func newFailoverFixture(t *testing.T, accounts ...string) (*store.Store, context.Context) {
	t.Helper()
	ctx := context.Background()
	st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
	if err != nil {
		t.Fatalf("store.Open: %v", err)
	}
	t.Cleanup(func() { _ = st.Close() })
	for _, id := range accounts {
		if err := st.UpsertAccount(ctx, store.Account{ID: id, Provider: "p", ModelID: "m", BillingMode: "metered", MaxConcurrent: 2}); err != nil {
			t.Fatal(err)
		}
	}
	return st, ctx
}

func runScripted(t *testing.T, st *store.Store, ctx context.Context, prov ModelProvider, failover bool, ids ...string) (*BranchResult, error) {
	t.Helper()
	exec := NewExecutor(st, prov, &recordingToolRunner{}, compiler.WorkerProfile())
	exec.AllowFailover = failover
	exec.AccountIDs = ids
	_, b, err := exec.StartRun(ctx, RunRequest{WorkspacePath: t.TempDir(), GoalSpec: "g", AccountIDs: ids})
	if err != nil {
		t.Fatalf("StartRun: %v", err)
	}
	return exec.ExecuteBranch(ctx, b, 5)
}

// A rejected key fails the turn with the clear message, sets no cooldown, and is recorded on the
// account so `soma account status` can show why.
func TestExecutorBadKeyFailsWithoutCooldown(t *testing.T) {
	st, ctx := newFailoverFixture(t, "only")
	bad := NewProviderError(ProviderErrorContext{BaseURL: "https://api.example.com/v1", ModelID: "m", AccountID: "only"}, 401, nil, []byte(`{"error":{"message":"invalid x-api-key"}}`))
	prov := &accountErrProvider{err: map[string]error{"only": bad}}
	res, err := runScripted(t, st, ctx, prov, true, "only")
	var pe *ProviderError
	if !errors.As(err, &pe) || pe.Class != ClassAuth {
		t.Fatalf("want the auth error back, got %T %v", err, err)
	}
	if res.Status != StatusFailed {
		t.Fatalf("status = %s, want failed", res.Status)
	}
	if len(prov.calls) != 1 {
		t.Fatalf("a bad key must not be retried: %v", prov.calls)
	}
	acc, _ := st.GetAccount(ctx, "only")
	if acc.CooldownUntil > time.Now().UnixMilli() {
		t.Fatalf("a bad key must not start a cooldown (until %d)", acc.CooldownUntil)
	}
	if !strings.Contains(acc.LastError, string(ClassAuth)) {
		t.Fatalf("last_error should name the class: %q", acc.LastError)
	}
}

// With failover on and a second account, no credit on the first moves the branch over.
func TestExecutorNoCreditFailsOver(t *testing.T) {
	st, ctx := newFailoverFixture(t, "a", "b")
	e402 := NewProviderError(ProviderErrorContext{AccountID: "a"}, 402, nil, []byte(`Insufficient credits`))
	prov := &accountErrProvider{err: map[string]error{"a": e402}}
	res, err := runScripted(t, st, ctx, prov, true, "a", "b")
	if err != nil || res.Status != StatusCompleted {
		t.Fatalf("failover should complete: res=%+v err=%v", res, err)
	}
	if strings.Join(prov.calls, ",") != "a,b" {
		t.Fatalf("calls = %v, want a then b", prov.calls)
	}
	acc, _ := st.GetAccount(ctx, "a")
	if acc.CooldownUntil > time.Now().UnixMilli() {
		t.Fatalf("no-credit must not start a cooldown")
	}
	if !strings.Contains(acc.LastError, string(ClassNoCredit)) {
		t.Fatalf("last_error: %q", acc.LastError)
	}
}

// Without failover a 402 ends the turn instead of suspending the branch for a "rate limit".
func TestExecutorNoCreditWithoutFailoverFails(t *testing.T) {
	st, ctx := newFailoverFixture(t, "a", "b")
	e402 := NewProviderError(ProviderErrorContext{AccountID: "a"}, 402, nil, []byte(`Insufficient credits`))
	prov := &accountErrProvider{err: map[string]error{"a": e402}}
	res, err := runScripted(t, st, ctx, prov, false, "a", "b")
	var sq *SuspendedQuotaError
	if errors.As(err, &sq) || res.Status != StatusFailed {
		t.Fatalf("want a failed turn, got res=%+v err=%v", res, err)
	}
}

// A real rate limit still suspends the branch and starts a cooldown from Retry-After, with the
// class and message stored for `soma account status`.
func TestExecutorRateLimitStillCoolsDown(t *testing.T) {
	st, ctx := newFailoverFixture(t, "a")
	e429 := NewProviderError(ProviderErrorContext{AccountID: "a"}, 429, http.Header{"Retry-After": {"90"}}, []byte(`{"error":{"type":"rate_limit_error","message":"too many"}}`))
	prov := &accountErrProvider{err: map[string]error{"a": e429}}
	res, err := runScripted(t, st, ctx, prov, false, "a")
	var sq *SuspendedQuotaError
	if !errors.As(err, &sq) || res.Status != StatusSuspendedQuota {
		t.Fatalf("want suspended_quota, got res=%+v err=%v", res, err)
	}
	acc, _ := st.GetAccount(ctx, "a")
	until := time.UnixMilli(acc.CooldownUntil)
	if d := time.Until(until); d < 80*time.Second || d > 91*time.Second {
		t.Fatalf("cooldown should follow Retry-After (90s), got %s", d)
	}
	if !strings.HasPrefix(acc.LastError, string(ClassRateLimited)) {
		t.Fatalf("last_error: %q", acc.LastError)
	}
}
