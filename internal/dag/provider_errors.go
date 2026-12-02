package dag

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/http"
	"net/url"
	"regexp"
	"strconv"
	"strings"
	"time"
)

// ErrorClass names the cause of a failed model request. One classifier (ClassifyProviderError)
// serves every provider protocol, so the same HTTP status and body read the same way whether
// they came from chat completions, the Anthropic Messages API or the Responses API, and whether
// they arrived as an HTTP error or as an error event inside an HTTP 200 stream.
type ErrorClass string

const (
	ClassAuth          ErrorClass = "invalid_credentials"
	ClassNoCredit      ErrorClass = "no_credit"
	ClassPermission    ErrorClass = "permission_denied"
	ClassModelNotFound ErrorClass = "model_not_found"
	ClassRateLimited   ErrorClass = "rate_limited"
	ClassQuotaWindow   ErrorClass = "usage_limit_reached"
	ClassTooLarge      ErrorClass = "request_too_large"
	ClassOverloaded    ErrorClass = "overloaded"
	ClassServer        ErrorClass = "server_error"
	ClassUnknown       ErrorClass = "unknown"
)

const (
	// maxProviderMessage bounds the provider text kept in an error (and in accounts.last_error).
	maxProviderMessage = 240
	// maxRateLimitCooldown caps a cooldown that comes from a short rate limit's Retry-After.
	maxRateLimitCooldown = time.Hour
	// maxQuotaWindowCooldown caps a cooldown for an exhausted daily/weekly window.
	maxQuotaWindowCooldown = 8 * 24 * time.Hour
)

// ProviderError is a model-provider failure that names its cause. It carries no header, key or
// full body: only the class, the HTTP status, where it came from and the provider's own message
// trimmed to a sensible length.
type ProviderError struct {
	Class      ErrorClass
	Status     int    // HTTP status; 0 for an error event received inside an HTTP 200 stream
	Host       string // provider host, from the base URL
	ModelID    string
	AccountID  string
	Message    string        // the provider's own message, trimmed
	RetryAfter time.Duration // zero when the provider gave no wait or reset time
	Stream     bool          // reported as an error event inside a streaming response
}

// ProviderErrorContext says which request a failure belongs to.
type ProviderErrorContext struct {
	BaseURL   string
	ModelID   string
	AccountID string
}

// AccountFatal reports whether the failure is tied to the account's key, credit, model access or
// model name: retrying the same request on the same account cannot succeed, and it is not a rate
// limit. Another account may still work.
func (e *ProviderError) AccountFatal() bool {
	switch e.Class {
	case ClassAuth, ClassNoCredit, ClassPermission, ClassModelNotFound:
		return true
	}
	return false
}

// StartsCooldown reports whether the class is one that benches an account: a real rate limit or
// an exhausted usage window. Nothing else ever does.
func (e *ProviderError) StartsCooldown() bool {
	return e.Class == ClassRateLimited || e.Class == ClassQuotaWindow
}

// Summary is the short form stored as an account's last_error: the class and the provider's message.
func (e *ProviderError) Summary() string {
	s := string(e.Class)
	if e.Status > 0 {
		s += fmt.Sprintf(" (HTTP %d)", e.Status)
	}
	if e.Message != "" {
		s += ": " + e.Message
	}
	return s
}

func (e *ProviderError) Error() string {
	who := "The provider"
	if e.Host != "" {
		who += " (" + e.Host + ")"
	}
	acct := ""
	if e.AccountID != "" {
		acct = fmt.Sprintf(" for account %q", e.AccountID)
	}
	model := "the model"
	if e.ModelID != "" {
		model = fmt.Sprintf("model %q", e.ModelID)
	}
	status := ""
	switch {
	case e.Status > 0 && e.Stream:
		status = fmt.Sprintf(" (HTTP %d, reported mid-stream)", e.Status)
	case e.Status > 0:
		status = fmt.Sprintf(" (HTTP %d)", e.Status)
	case e.Stream:
		status = " (reported mid-stream)"
	}
	var cause, action string
	switch e.Class {
	case ClassAuth:
		cause = who + " rejected the API key" + acct + status + "."
		action = "Check the key in Settings → Models & Providers or SOMA_API_KEY."
	case ClassNoCredit:
		cause = who + " says there is no credit left" + acct + status + "."
		action = "Add credit with the provider, or use another key in Settings → Models & Providers (SOMA_API_KEY); `soma account list` shows the accounts soma knows."
	case ClassPermission:
		cause = who + " refused this key access to " + model + acct + status + "."
		action = "Check that the key's project or plan may use it, or pick another model with SOMA_MODEL or in Settings → Models & Providers."
	case ClassModelNotFound:
		cause = who + " does not have " + model + status + "."
		action = "Check SOMA_MODEL (or the model in Settings → Models & Providers) and that SOMA_API_BASE points at the right provider."
	case ClassRateLimited:
		cause = who + " is rate limiting requests" + acct + status + "."
		action = "soma waits " + shortDuration(e.RetryAfter) + " and tries again; `soma account status` shows when the account is available, `soma account reset-cooldown <account_id>` clears the wait."
	case ClassQuotaWindow:
		cause = who + " says the usage limit is used up" + acct + status + ", " + resetPhrase(e.RetryAfter) + "."
		action = "Wait for the reset (`soma account status` shows it), use another account, or raise the limit with the provider."
	case ClassTooLarge:
		cause = "The request is larger than " + model + " accepts" + status + "."
		action = "Start a new task, or use a model with a larger context window (SOMA_MODEL or Settings → Models & Providers)."
	case ClassOverloaded:
		cause = who + " is overloaded" + status + "."
		action = "This is temporary and soma already retried; try again shortly, or add a second account for failover with `soma account add`."
	case ClassServer:
		cause = who + " had an internal error" + status + "."
		action = "This is usually temporary; try again shortly, or check SOMA_API_BASE if it keeps happening."
	default:
		cause = who + " returned an error soma does not recognise" + status + "."
		action = "Check SOMA_API_BASE, SOMA_API_KEY and SOMA_MODEL against the provider's message."
	}
	out := cause + " " + action
	if e.Message != "" {
		out += " [provider said: " + e.Message + "]"
	}
	return out
}

func shortDuration(d time.Duration) string {
	if d <= 0 {
		d = 15 * time.Second
	}
	if d < time.Second {
		return d.String()
	}
	return d.Round(time.Second).String()
}

func resetPhrase(d time.Duration) string {
	if d <= 0 {
		return "and the provider gave no reset time"
	}
	return "it resets in about " + shortDuration(d)
}

// NewProviderError classifies one failed response and returns the error to hand back to the
// kernel. The concrete type keeps existing callers working: a rate limit or exhausted window is a
// *RateLimitError (the kernel suspends or fails over), 5xx and overload are a *TransientError (the
// kernel retries), anything else is the *ProviderError itself (not retried, never a cooldown).
// Every variant unwraps to the *ProviderError.
func NewProviderError(c ProviderErrorContext, status int, header http.Header, body []byte) error {
	pe := ClassifyProviderError(status, header, body)
	pe.Host = hostOf(c.BaseURL)
	pe.ModelID = c.ModelID
	pe.AccountID = c.AccountID
	return wrapProviderError(pe)
}

// NewStreamProviderError is NewProviderError for an error event received inside an HTTP 200
// stream. errType and message are the event's error fields (either may be empty).
func NewStreamProviderError(c ProviderErrorContext, errType, message string) error {
	raw, _ := json.Marshal(map[string]any{"error": map[string]string{"type": errType, "message": message}})
	pe := ClassifyProviderError(0, nil, raw)
	pe.Stream = true
	pe.Host = hostOf(c.BaseURL)
	pe.ModelID = c.ModelID
	pe.AccountID = c.AccountID
	return wrapProviderError(pe)
}

func wrapProviderError(pe *ProviderError) error {
	switch pe.Class {
	case ClassRateLimited, ClassQuotaWindow:
		ra := pe.RetryAfter
		if ra <= 0 {
			ra = 15 * time.Second // existing short default when the provider gave nothing
		}
		return &RateLimitError{AccountID: pe.AccountID, RetryAfter: ra, Err: pe}
	case ClassOverloaded, ClassServer:
		st := pe.Status
		if st == 0 {
			st = 500
			if pe.Class == ClassOverloaded {
				st = 529
			}
		}
		return &TransientError{AccountID: pe.AccountID, StatusCode: st, Err: pe}
	}
	return pe
}

func hostOf(baseURL string) string {
	u, err := url.Parse(strings.TrimSpace(baseURL))
	if err != nil {
		return ""
	}
	return u.Host
}

// ClassifyProviderError decides the class from an HTTP status, the response headers and the body.
// It matches loosely: case-insensitive substrings of the error's type, code and message, with the
// status as a fallback, because providers phrase these differently and change the wording.
// Status 0 means "no HTTP status" (an error event inside a 200 stream). The returned error holds
// no host, model or account; NewProviderError fills them in.
func ClassifyProviderError(status int, header http.Header, body []byte) *ProviderError {
	typ, code, msg := parseErrorBody(body)
	text := strings.ToLower(typ + " " + code + " " + msg)
	has := func(subs ...string) bool {
		for _, s := range subs {
			if strings.Contains(text, s) {
				return true
			}
		}
		return false
	}
	pe := &ProviderError{Status: status, Message: trimProviderMessage(msg)}
	client := status == 0 || (status >= 400 && status < 500)

	reset := providerRetryAfter(header)
	if reset == 0 {
		reset = resetFromMessage(msg)
	}

	switch {
	// Too large: 400/413/422 only. A 429 that says "request too large ... tokens per min" is a
	// rate limit, not a size problem.
	case (status == 413 || status == 400 || status == 422 || status == 0) && (status == 413 ||
		has("context_length_exceeded", "context length", "context window", "maximum context", "prompt is too long",
			"too many tokens", "request_too_large", "request too large", "input is too long", "reduce the length", "exceeds the limit of")):
		pe.Class = ClassTooLarge
	// Out of credit. OpenAI sends insufficient_quota with status 429; it is not a rate limit.
	case status == 402 || (client && has("credit balance is too low", "insufficient_quota", "insufficient credits", "insufficient_credits",
		"insufficient balance", "insufficient funds", "out of credits", "no credits", "payment required", "payment_required",
		"billing_not_active", "billing_hard_limit", "check your plan and billing", "plans & billing", "add more credits",
		"purchase more credits", "requires more credits", "can only afford")):
		pe.Class = ClassNoCredit
	// An exhausted daily/weekly/monthly window or subscription usage limit.
	case client && (status == 429 || status == 403 || status == 0 || status == 400) && isQuotaWindow(text):
		pe.Class = ClassQuotaWindow
		pe.RetryAfter = clampDuration(reset, maxQuotaWindowCooldown)
	case status == 401 || (client && has("invalid api key", "invalid_api_key", "incorrect api key", "invalid x-api-key",
		"api key not valid", "api key is invalid", "invalid_authentication", "authentication_error", "unauthorized",
		"no api key", "missing api key", "invalid bearer", "invalid token", "token has expired")):
		pe.Class = ClassAuth
	case status == 404 || (client && status != 403 && has("model_not_found", "unknown model", "invalid model", "no such model", "model not found",
		"is not a valid model", "not_found_error") && has("model")) ||
		(client && status != 403 && has("model") && has("does not exist", "do not have access to it", "is not supported", "not found")):
		pe.Class = ClassModelNotFound
	case status == 403 || (client && has("permission_error", "permission denied", "access denied", "does not have access", "not allowed", "forbidden")):
		pe.Class = ClassPermission
	case status == 529 || status == 503 || has("overloaded"):
		pe.Class = ClassOverloaded
	case status == 429 || (client && has("rate_limit", "rate limit", "too many requests", "resource_exhausted")):
		pe.Class = ClassRateLimited
		pe.RetryAfter = clampDuration(reset, maxRateLimitCooldown)
	case status >= 500 || (status == 0 && has("api_error", "timeout_error", "internal server error", "server_error")):
		pe.Class = ClassServer
	default:
		pe.Class = ClassUnknown
	}
	return pe
}

// isQuotaWindow reports a limit that resets over hours or days. A message that only names a
// per-minute limit is a plain rate limit even if it also says "limit reached".
func isQuotaWindow(text string) bool {
	for _, s := range []string{"daily", "per day", "requests per day", "weekly", "per week", "monthly", "per month", "usage limit",
		"usage_limit", "5-hour", "five hour", "5 hour", "session limit", "plan limit", "limit has been reached", "reached your"} {
		if strings.Contains(text, s) {
			return true
		}
	}
	return false
}

// parseErrorBody pulls the error's type, code and message out of the common envelopes:
// {"error":{"type","code","message"}} (OpenAI, Anthropic, OpenRouter), {"type":"error","error":{...}},
// {"message":...}, {"detail":...} and {"error":"text"}. A body that is not JSON is the message.
func parseErrorBody(body []byte) (typ, code, msg string) {
	raw := strings.TrimSpace(string(body))
	if raw == "" {
		return "", "", ""
	}
	var doc map[string]json.RawMessage
	if json.Unmarshal([]byte(raw), &doc) != nil {
		return "", "", raw
	}
	str := func(m map[string]json.RawMessage, k string) string {
		v, ok := m[k]
		if !ok {
			return ""
		}
		var s string
		if json.Unmarshal(v, &s) == nil {
			return s
		}
		var n json.Number
		if json.Unmarshal(v, &n) == nil {
			return n.String()
		}
		return ""
	}
	if e, ok := doc["error"]; ok {
		var inner map[string]json.RawMessage
		if json.Unmarshal(e, &inner) == nil {
			typ, code, msg = str(inner, "type"), str(inner, "code"), str(inner, "message")
			if s := str(inner, "status"); s != "" && typ == "" {
				typ = s
			}
			// OpenRouter wraps the upstream provider's error in metadata.raw.
			if msg == "" || strings.EqualFold(msg, "provider returned error") {
				if md, ok := inner["metadata"]; ok {
					var meta map[string]json.RawMessage
					if json.Unmarshal(md, &meta) == nil {
						if r := str(meta, "raw"); r != "" {
							_, c2, m2 := parseErrorBody([]byte(r))
							if m2 == "" {
								m2 = r
							}
							msg = strings.TrimSpace(msg + " " + m2)
							if code == "" {
								code = c2
							}
						}
					}
				}
			}
			if typ == "" && code == "" && msg == "" {
				msg = raw
			}
			return typ, code, msg
		}
		var s string
		if json.Unmarshal(e, &s) == nil {
			return str(doc, "type"), str(doc, "code"), s
		}
	}
	typ, code, msg = str(doc, "type"), str(doc, "code"), str(doc, "message")
	if msg == "" {
		msg = str(doc, "detail")
	}
	if typ == "" && code == "" && msg == "" {
		msg = raw
	}
	return typ, code, msg
}

var (
	providerSecretPatterns = []*regexp.Regexp{
		regexp.MustCompile(`(?i)bearer\s+[A-Za-z0-9._\-~+/=]+`),
		regexp.MustCompile(`\b(sk|pk|rk|key|tok|ghp|xox[a-z])[-_][A-Za-z0-9_\-*.]{6,}`),
		regexp.MustCompile(`(?i)(api[-_ ]?key|authorization|x-api-key)["']?\s*[:=]\s*["']?[A-Za-z0-9._\-~+/=*]{8,}`),
	}
	spaceRun = regexp.MustCompile(`\s+`)
	// "try again in 5h 3m", "resets in 2 days", "try again in 1h30m" inside a message.
	resetInRE = regexp.MustCompile(`(?i)(?:try again|resets?|retry|available again)\s+in\s+((?:\d+(?:\.\d+)?\s*(?:days?|d|hours?|hrs?|h|minutes?|min|m|seconds?|secs?|s)\s*)+)`)
	durPartRE = regexp.MustCompile(`(?i)(\d+(?:\.\d+)?)\s*(days?|d|hours?|hrs?|h|minutes?|min|m|seconds?|secs?|s)`)
)

// trimProviderMessage keeps the provider's message to one short line with anything that looks
// like a key or token removed.
func trimProviderMessage(msg string) string {
	msg = spaceRun.ReplaceAllString(strings.TrimSpace(msg), " ")
	for _, re := range providerSecretPatterns {
		msg = re.ReplaceAllString(msg, "[redacted]")
	}
	if r := []rune(msg); len(r) > maxProviderMessage {
		msg = strings.TrimSpace(string(r[:maxProviderMessage])) + "…"
	}
	return msg
}

// resetFromMessage reads a wait out of text such as "try again in 5h 3m" (zero when there is none).
func resetFromMessage(msg string) time.Duration {
	m := resetInRE.FindStringSubmatch(msg)
	if m == nil {
		return 0
	}
	var total time.Duration
	for _, p := range durPartRE.FindAllStringSubmatch(m[1], -1) {
		n, err := strconv.ParseFloat(p[1], 64)
		if err != nil {
			continue
		}
		switch strings.ToLower(p[2])[0] {
		case 'd':
			total += time.Duration(n * float64(24*time.Hour))
		case 'h':
			total += time.Duration(n * float64(time.Hour))
		case 'm':
			total += time.Duration(n * float64(time.Minute))
		case 's':
			total += time.Duration(n * float64(time.Second))
		}
	}
	return total
}

// providerRetryAfter is the wait or reset time the provider gave in its headers, or zero. It
// reads Retry-After (seconds or an HTTP date), then the OpenAI-style x-ratelimit-reset-* values
// (Go durations such as "6m0s"), then the Anthropic anthropic-ratelimit-*-reset timestamps.
func providerRetryAfter(h http.Header) time.Duration {
	if h == nil {
		return 0
	}
	if v := strings.TrimSpace(h.Get("Retry-After")); v != "" {
		if secs, err := strconv.ParseFloat(v, 64); err == nil && secs > 0 {
			return time.Duration(secs * float64(time.Second))
		}
		if t, err := http.ParseTime(v); err == nil {
			if d := time.Until(t); d > 0 {
				return d
			}
		}
	}
	var best time.Duration
	for _, k := range []string{"X-Ratelimit-Reset-Requests", "X-Ratelimit-Reset-Tokens", "X-Ratelimit-Reset"} {
		v := strings.TrimSpace(h.Get(k))
		if v == "" {
			continue
		}
		if d, err := time.ParseDuration(v); err == nil && d > best {
			best = d
		} else if secs, err := strconv.ParseFloat(v, 64); err == nil && secs > 0 {
			if secs > 1e9 { // a Unix timestamp
				if d := time.Until(time.Unix(int64(secs), 0)); d > best {
					best = d
				}
			} else if d := time.Duration(secs * float64(time.Second)); d > best {
				best = d
			}
		}
	}
	if best > 0 {
		return best
	}
	for k, vs := range h {
		lk := strings.ToLower(k)
		if !strings.HasPrefix(lk, "anthropic-ratelimit-") || !strings.HasSuffix(lk, "-reset") || len(vs) == 0 {
			continue
		}
		if t, err := time.Parse(time.RFC3339, strings.TrimSpace(vs[0])); err == nil {
			if d := time.Until(t); d > best {
				best = d
			}
		}
	}
	return best
}

func clampDuration(d, max time.Duration) time.Duration {
	if d > max {
		return max
	}
	if d < 0 {
		return 0
	}
	return d
}

// cooldownReason is what an account's last_error records for a failed request: the class and the
// provider's short message when the error is classified, else the error text trimmed.
func cooldownReason(err error) string {
	var pe *ProviderError
	if errors.As(err, &pe) {
		return pe.Summary()
	}
	return trimProviderMessage(err.Error())
}

// classifyChatStreamError turns an error event from a chat completion stream into a classified
// error. It returns nil when err is not such an event or the event is not recognised, so the
// caller keeps its old handling for those.
func classifyChatStreamError(c ProviderErrorContext, err error) error {
	var ev *chatStreamError
	if !errors.As(err, &ev) {
		return nil
	}
	typ := strings.TrimSpace(ev.Type + " " + ev.Code)
	out := NewStreamProviderError(c, typ, ev.Message)
	var pe *ProviderError
	if errors.As(out, &pe) && pe.Class == ClassUnknown {
		return nil
	}
	return out
}

// accountFatalError returns the classified error when err says this account's key, credit, model
// access or model name is the problem (see ProviderError.AccountFatal), else nil.
func accountFatalError(err error) *ProviderError {
	var pe *ProviderError
	if errors.As(err, &pe) && pe.AccountFatal() {
		return pe
	}
	return nil
}

// failoverCandidates is the account list to fail over to. After an account-level error the
// failing account is left out: it has no cooldown, so it could otherwise be picked again.
func failoverCandidates(ids []string, failed string, dropFailed bool) []string {
	if !dropFailed {
		return ids
	}
	out := make([]string, 0, len(ids))
	for _, id := range ids {
		if id != failed {
			out = append(out, id)
		}
	}
	return out
}
