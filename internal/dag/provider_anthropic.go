package dag

import (
	"bufio"
	"bytes"
	"context"
	"encoding/base64"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"regexp"
	"strconv"
	"strings"
	"sync/atomic"
	"time"
)

// AnthropicProvider speaks the native Anthropic Messages API (instead of its OpenAI-compatibility
// layer): system prompt and tools as first-class fields, tool_use / tool_result blocks, and
// explicit prompt-cache breakpoints on the frozen Layer 0/1 prefix, the tool list and the
// newest message, so a whole epoch is served from cache.
type AnthropicProvider struct {
	BaseURL    string // default https://api.anthropic.com/v1
	APIKey     string
	HTTPClient *http.Client
	// MaxTokens is the output budget per response, thinking included. Zero means the model's
	// default (see maxTokensFor).
	MaxTokens int
	// MaxRateLimitWait is how long one Generate call may spend waiting out HTTP 429s before it
	// reports a RateLimitError (default 60s). A rate limit that asks for more is reported at once.
	MaxRateLimitWait time.Duration
	// OnDelta receives streamed assistant text.
	OnDelta func(text string)
	// StreamIdleTimeout bounds silence on the stream (default 180s).
	StreamIdleTimeout time.Duration
	// ReasoningEffort overrides SOMA_REASONING_EFFORT and the default (see anthropicEffort).
	ReasoningEffort string

	// NoThinkingReplay stops the adapter from sending the model's thinking blocks back on later
	// turns (see thinkingBindingBeta). The model then re-plans every turn.
	NoThinkingReplay bool

	effortOmitted     atomic.Bool  // the model rejected output_config.effort once; stop sending it
	bindingControlsNo atomic.Bool  // the model rejected thinking.block_binding once; stop sending it
	temperatureNo     atomic.Bool  // the model rejected temperature once; stop sending it
	maxTokensCap      atomic.Int64 // the model's output limit, learned from a rejected max_tokens

	// retryDelay overrides the delay before retrying a failed attempt (tests).
	retryDelay func(attempt int) time.Duration
}

// anthropicDefaultMaxTokens is the output budget soma asks for when none is configured. Thinking
// is on by default on current models and is billed inside max_tokens, so a small budget is used
// up by reasoning before the tool call being written is complete (one arena turn spent 14,400
// tokens against the former 16,384 limit). The budget is a ceiling, not a target: the model does
// not see it and unused tokens cost nothing. Requests stream, so a long response cannot time out.
const anthropicDefaultMaxTokens = 64000

// anthropicLegacyOutputLimits are the models whose output limit is below the default budget.
// Matched by substring, first match wins.
var anthropicLegacyOutputLimits = []struct {
	match string
	limit int
}{
	{"claude-3-7", 64000},
	{"claude-3-5", 8192},
	{"claude-3-", 4096},
	{"claude-opus-4-0", 32000},
	{"claude-opus-4-1", 32000},
	{"claude-opus-4-2", 32000}, // claude-opus-4-20250514
}

// maxTokensFor is the output budget for a request: the configured value, or the default lowered
// to what a known older model accepts; either way never above a limit learned from a rejection.
func (p *AnthropicProvider) maxTokensFor(model string) int {
	n := p.MaxTokens
	if n <= 0 {
		n = anthropicDefaultMaxTokens
		m := strings.ToLower(model)
		for _, l := range anthropicLegacyOutputLimits {
			if strings.Contains(m, l.match) {
				if l.limit < n {
					n = l.limit
				}
				break
			}
		}
	}
	if limit := int(p.maxTokensCap.Load()); limit > 0 && limit < n {
		n = limit
	}
	return n
}

var maxTokensLimitRE = regexp.MustCompile(`>\s*(\d+)`)

// rejectedMaxTokensLimit reads the model's output limit out of a 400 that refused max_tokens
// ("max_tokens: 64000 > 32000, which is the maximum allowed number of output tokens for ...").
// Zero means the body is not such a rejection, or there is nothing lower left to try.
func rejectedMaxTokensLimit(lowerBody []byte, sent int) int {
	if !bytes.Contains(lowerBody, []byte("max_tokens")) || !bytes.Contains(lowerBody, []byte("maximum")) {
		return 0
	}
	if m := maxTokensLimitRE.FindSubmatch(lowerBody); m != nil {
		if n, err := strconv.Atoi(string(m[1])); err == nil && n > 0 && n < sent {
			return n
		}
	}
	// The limit is not stated in a form we know: step down to a budget older models accept.
	for _, n := range []int{32000, 8192, 4096} {
		if n < sent {
			return n
		}
	}
	return 0
}

// anthropicTakesEffort reports whether a model is known to accept output_config.effort. The
// models listed reject it with a 400; anything else is assumed to take it, and a rejection is
// still handled at request time. Knowing in advance saves a failed call per process, which a
// metered run counts against its call budget.
func anthropicTakesEffort(model string) bool {
	m := strings.ToLower(model)
	for _, old := range []string{"claude-3-", "claude-haiku-4-5", "claude-sonnet-4-5", "claude-sonnet-4-0", "claude-sonnet-4-2",
		"claude-opus-4-0", "claude-opus-4-1", "claude-opus-4-2"} {
		if strings.Contains(m, old) {
			return false
		}
	}
	return true
}

// Retry limits for one Generate call. A model call is idempotent, and a run that gives up on a
// transient failure loses all the work done so far, so these are sized to ride out the usual
// short disturbances: an overloaded (529) spell, a dropped connection, a per-minute rate limit.
const (
	anthropicMaxAttempts      = 6 // tries per call for transport errors and 5xx (backoff totals ~12s)
	anthropicMaxStreamRetries = 2 // a response that broke off part-way is paid for: retry it sparingly
	anthropicRateLimitWait    = 60 * time.Second
)

// thinkingBindingBeta lets a request ask the API to drop, instead of rejecting, thinking blocks
// whose earlier conversation has changed. Current models sign each thinking block against the
// system prompt, tool set and messages before it; soma replays the blocks verbatim so the model
// keeps its reasoning across tool calls, and anything soma rewrites in an earlier turn (the live
// tail, for one) invalidates the blocks after it. With "drop_block" that costs the affected
// reasoning, not the request.
const thinkingBindingBeta = "thinking-binding-controls-2026-08-01"

// anthropicEffort maps soma's effort setting to the levels the Messages API accepts
// (low, medium, high, xhigh, max). Thinking cannot be turned off on current models, so soma's
// two lowest settings both become "low". An empty result means "send nothing".
func anthropicEffort(explicit string) string {
	return AnthropicEffortLevel(effectiveReasoningEffort(explicit))
}

// AnthropicEffortLevel is the Messages API effort level sent for one of soma's effort settings
// ("" when nothing is sent). Reports that compare harnesses use it to state what was really asked.
func AnthropicEffortLevel(setting string) string {
	switch e := strings.ToLower(strings.TrimSpace(setting)); e {
	case "minimal", "none", "low":
		return "low"
	case "medium", "high", "xhigh", "max":
		return e
	default:
		return ""
	}
}

// NewAnthropicProvider creates a native Anthropic Messages client.
func NewAnthropicProvider(baseURL, apiKey string) *AnthropicProvider {
	if strings.TrimSpace(baseURL) == "" {
		baseURL = "https://api.anthropic.com/v1"
	}
	p := &AnthropicProvider{
		BaseURL:    strings.TrimRight(baseURL, "/"),
		APIKey:     apiKey,
		HTTPClient: &http.Client{Transport: providerTransport()},
	}
	// SOMA_THINKING_REPLAY=0 turns thinking replay off, for comparing the two configurations.
	switch strings.ToLower(strings.TrimSpace(os.Getenv("SOMA_THINKING_REPLAY"))) {
	case "0", "false", "off", "no":
		p.NoThinkingReplay = true
	}
	return p
}

const anthropicVersion = "2023-06-01"

// backoff is the retry delay before attempt+1: 400ms, 800ms, 1.6s, ...
func backoff(attempt int) time.Duration {
	return time.Duration(1<<uint(attempt-1)) * 400 * time.Millisecond
}

func ephemeral() map[string]any { return map[string]any{"type": "ephemeral"} }

// anthropicTools converts the canonical OpenAI tool schemas; the last tool carries a cache
// breakpoint so the (epoch-stable) tool list is cached with the system prompt.
func anthropicTools(allowed []string) []map[string]any {
	src := toolsFor(allowed)
	out := make([]map[string]any, 0, len(src))
	for _, t := range src {
		fn, _ := t["function"].(map[string]any)
		out = append(out, map[string]any{
			"name":         fn["name"],
			"description":  fn["description"],
			"input_schema": fn["parameters"],
		})
	}
	if len(out) > 0 {
		out[len(out)-1]["cache_control"] = ephemeral()
	}
	return out
}

// toAnthropicMessages converts the canonical OpenAI-shaped message list into Anthropic blocks,
// merging consecutive same-role messages (the API requires alternation). An assistant turn that
// carries verbatim provider content (thinking blocks and what followed them) is sent back exactly
// as it was received; replayed reports whether any turn was.
func toAnthropicMessages(msgs []map[string]any) (system []map[string]any, out []map[string]any, replayed bool) {
	appendBlocks := func(role string, blocks []any) {
		if len(blocks) == 0 {
			return
		}
		if n := len(out); n > 0 && out[n-1]["role"] == role {
			out[n-1]["content"] = append(out[n-1]["content"].([]any), blocks...)
			return
		}
		out = append(out, map[string]any{"role": role, "content": blocks})
	}
	anyBlocks := func(in []map[string]any) []any {
		res := make([]any, 0, len(in))
		for _, b := range in {
			res = append(res, b)
		}
		return res
	}
	for _, m := range msgs {
		role, _ := m["role"].(string)
		switch role {
		case "system":
			if s, _ := m["content"].(string); strings.TrimSpace(s) != "" {
				// The kernel rules and tool list are the same for every run; the task goal and
				// the epoch registers after them are not. Two blocks, each a cache breakpoint: a
				// new run then reads the shared head from the cache (a tenth of the input price)
				// instead of writing it again, and later turns of the run still reuse both.
				head, tail := splitSharedSystemHead(s)
				system = append(system, map[string]any{"type": "text", "text": head, "cache_control": ephemeral()})
				if tail != "" {
					system = append(system, map[string]any{"type": "text", "text": tail, "cache_control": ephemeral()})
				}
			}
		case "user":
			appendBlocks("user", anyBlocks(contentBlocks(m["content"])))
		case "assistant":
			if verbatim, _ := m[providerContentKey].(string); verbatim != "" {
				var raw []json.RawMessage
				if json.Unmarshal([]byte(verbatim), &raw) == nil && len(raw) > 0 {
					blocks := make([]any, 0, len(raw))
					for _, r := range raw {
						blocks = append(blocks, r)
					}
					appendBlocks("assistant", blocks)
					replayed = true
					continue
				}
			}
			var blocks []any
			if s, _ := m["content"].(string); strings.TrimSpace(s) != "" {
				blocks = append(blocks, map[string]any{"type": "text", "text": s})
			}
			if tcs, ok := m["tool_calls"].([]map[string]any); ok {
				for _, tc := range tcs {
					fn, _ := tc["function"].(map[string]any)
					var input any = map[string]any{}
					if a, _ := fn["arguments"].(string); a != "" {
						_ = json.Unmarshal([]byte(a), &input)
					}
					blocks = append(blocks, map[string]any{"type": "tool_use", "id": tc["id"], "name": fn["name"], "input": input})
				}
			}
			appendBlocks("assistant", blocks)
		case "tool":
			text, _ := m["content"].(string)
			appendBlocks("user", []any{map[string]any{"type": "tool_result", "tool_use_id": m["tool_call_id"], "content": text}})
		}
	}
	// Rolling cache breakpoint on the newest block: the whole conversation prefix is reused next
	// turn. (Markers may move freely; they are not part of what thinking blocks are signed against.)
	if n := len(out); n > 0 {
		blocks := out[n-1]["content"].([]any)
		if len(blocks) > 0 {
			if last, ok := blocks[len(blocks)-1].(map[string]any); ok {
				last["cache_control"] = ephemeral()
			}
		}
	}
	return system, out, replayed
}

// splitSharedSystemHead cuts the system text where the per-run part begins: Layer 0 ends with the
// task goal (see compiler.NewEpochSnapshot), and everything before that line depends only on the
// soma build and the project. The two parts concatenate to the original text, so a cut in an
// unexpected place costs cache reuse, never content.
func splitSharedSystemHead(s string) (head, tail string) {
	const marker = "\ntask_goal: "
	i := strings.Index(s, marker)
	if i < 0 {
		return s, ""
	}
	return s[:i+1], s[i+1:]
}

func contentBlocks(c any) []map[string]any {
	switch v := c.(type) {
	case string:
		if strings.TrimSpace(v) == "" {
			return nil
		}
		return []map[string]any{{"type": "text", "text": v}}
	case []map[string]any:
		var out []map[string]any
		for _, p := range v {
			switch p["type"] {
			case "text":
				out = append(out, map[string]any{"type": "text", "text": p["text"]})
			case "image_url":
				iu, _ := p["image_url"].(map[string]string)
				if mt, data, ok := parseDataURI(iu["url"]); ok {
					out = append(out, map[string]any{"type": "image", "source": map[string]any{"type": "base64", "media_type": mt, "data": data}})
				}
			}
		}
		return out
	}
	return nil
}

func parseDataURI(u string) (mime, data string, ok bool) {
	if !strings.HasPrefix(u, "data:") {
		return "", "", false
	}
	head, body, found := strings.Cut(strings.TrimPrefix(u, "data:"), ",")
	if !found || !strings.HasSuffix(head, ";base64") {
		return "", "", false
	}
	return strings.TrimSuffix(head, ";base64"), body, true
}

// Generate implements ModelProvider.
func (p *AnthropicProvider) Generate(ctx context.Context, req GenerateRequest) (*GenerateResponse, error) {
	// build assembles the request. replay sends earlier thinking blocks back verbatim; controls
	// asks the API to drop blocks it can no longer accept instead of failing the request.
	var controlsSent, temperatureSent bool
	var maxToks int
	build := func(replay, controls bool) ([]byte, error) {
		maxToks = p.maxTokensFor(req.ModelID)
		system, msgs, replayed := toAnthropicMessages(buildMessages(req.Frame, false, replay))
		if len(msgs) == 0 {
			msgs = []map[string]any{{"role": "user", "content": []map[string]any{{"type": "text", "text": "Continue."}}}}
		}
		payload := map[string]any{
			"model":      req.ModelID,
			"max_tokens": maxToks,
			"system":     system,
			"messages":   msgs,
			"tools":      anthropicTools(req.Tools),
			"stream":     true,
		}
		// Current models reject sampling parameters; one that does gets a retry without it.
		temperatureSent = false
		if t, ok := configuredTemperature(); ok && !p.temperatureNo.Load() {
			payload["temperature"] = t
			temperatureSent = true
		}
		// Thinking is adaptive (and on by default) on current models; effort is the control for
		// how much the model thinks and writes. Models without the setting get one retry without it.
		if effort := anthropicEffort(p.ReasoningEffort); effort != "" && !p.effortOmitted.Load() && anthropicTakesEffort(req.ModelID) {
			payload["output_config"] = map[string]any{"effort": effort}
		}
		controlsSent = replayed && controls
		if controlsSent {
			payload["thinking"] = map[string]any{"type": "adaptive", "block_binding": map[string]any{"prefix_mismatch_behavior": "drop_block"}}
		}
		return json.Marshal(payload)
	}
	replay := !p.NoThinkingReplay
	body, err := build(replay, !p.bindingControlsNo.Load())
	if err != nil {
		return nil, err
	}
	client := p.HTTPClient
	if client == nil {
		client = http.DefaultClient
	}
	delay := p.retryDelay
	if delay == nil {
		delay = backoff
	}
	rateBudget := p.MaxRateLimitWait
	if rateBudget <= 0 {
		rateBudget = anthropicRateLimitWait
	}
	start := time.Now()
	pctx := ProviderErrorContext{BaseURL: p.BaseURL, ModelID: req.ModelID, AccountID: req.AccountID}
	var rateWaited time.Duration
	streamRetries := 0
	for attempt := 1; ; attempt++ {
		hreq, err := http.NewRequestWithContext(ctx, http.MethodPost, p.BaseURL+"/messages", bytes.NewReader(body))
		if err != nil {
			return nil, err
		}
		hreq.Header.Set("content-type", "application/json")
		hreq.Header.Set("anthropic-version", anthropicVersion)
		hreq.Header.Set("x-api-key", p.APIKey)
		if controlsSent {
			hreq.Header.Set("anthropic-beta", thinkingBindingBeta)
		}
		resp, err := client.Do(hreq)
		if err != nil {
			if ctx.Err() != nil {
				return nil, ctx.Err()
			}
			if attempt < anthropicMaxAttempts {
				if sErr := sleepWithContext(ctx, delay(attempt)); sErr != nil {
					return nil, sErr
				}
				continue
			}
			return nil, &TransientError{AccountID: req.AccountID, Err: err}
		}
		if resp.StatusCode == http.StatusOK {
			gen, sErr := p.readStream(ctx, resp.Body, req, maxToks)
			_ = resp.Body.Close()
			if sErr != nil {
				// A stream that broke off (connection lost, went silent, "overloaded" part-way) is
				// asked for again: failing here would end the run and discard everything it did.
				var broken *TransientError
				if errors.As(sErr, &broken) && ctx.Err() == nil && streamRetries < anthropicMaxStreamRetries && attempt < anthropicMaxAttempts {
					streamRetries++
					if wErr := sleepWithContext(ctx, delay(attempt)); wErr != nil {
						return nil, wErr
					}
					continue
				}
				return nil, sErr
			}
			gen.LatencyMS = time.Since(start).Milliseconds()
			return gen, nil
		}
		errBody, _ := io.ReadAll(io.LimitReader(resp.Body, 64<<10))
		_ = resp.Body.Close()
		if resp.StatusCode == http.StatusBadRequest {
			lower := bytes.ToLower(errBody)
			retry := false
			switch {
			case replay && bytes.Contains(lower, []byte("signature")) && bytes.Contains(lower, []byte("thinking")):
				// A replayed thinking block was refused outright. Answer this turn without the
				// earlier reasoning; later turns replay only what the model produces from here.
				replay, retry = false, true
			case controlsSent && (bytes.Contains(lower, []byte("block_binding")) || bytes.Contains(lower, []byte("prefix_mismatch_behavior")) ||
				bytes.Contains(lower, []byte(thinkingBindingBeta)) || bytes.Contains(lower, []byte("anthropic-beta"))):
				p.bindingControlsNo.Store(true)
				retry = true
			case rejectedMaxTokensLimit(lower, maxToks) > 0:
				// An older model with a smaller output limit than the budget asked for.
				p.maxTokensCap.Store(int64(rejectedMaxTokensLimit(lower, maxToks)))
				retry = true
			case temperatureSent && bytes.Contains(lower, []byte("temperature")):
				p.temperatureNo.Store(true)
				retry = true
			case !p.effortOmitted.Load() && (bytes.Contains(lower, []byte("effort")) || bytes.Contains(lower, []byte("output_config"))):
				p.effortOmitted.Store(true)
				retry = true
			}
			if retry {
				if body, err = build(replay, !p.bindingControlsNo.Load()); err != nil {
					return nil, err
				}
				attempt--
				continue
			}
		}
		switch {
		case resp.StatusCode == http.StatusTooManyRequests && ClassifyProviderError(resp.StatusCode, resp.Header, errBody).Class == ClassRateLimited:
			// Waiting out a per-minute limit is far cheaper than suspending the branch (or, with a
			// single account, ending the run). A limit that asks for longer than the budget left
			// is a quota problem: report it and let the kernel fail over or suspend.
			ra := parseRetryAfter(resp.Header.Get("Retry-After"))
			if rateWaited+ra <= rateBudget {
				rateWaited += ra
				if sErr := sleepWithContext(ctx, ra); sErr != nil {
					return nil, sErr
				}
				attempt--
				continue
			}
			return nil, NewProviderError(pctx, resp.StatusCode, resp.Header, errBody)
		case resp.StatusCode >= 500: // includes 529 overloaded
			if attempt < anthropicMaxAttempts {
				wait := delay(attempt)
				// Honour a short Retry-After when the API sends one with the error.
				if h := resp.Header.Get("Retry-After"); h != "" {
					if ra := parseRetryAfter(h); ra > wait && ra <= 20*time.Second {
						wait = ra
					}
				}
				if sErr := sleepWithContext(ctx, wait); sErr != nil {
					return nil, sErr
				}
				continue
			}
			return nil, NewProviderError(pctx, resp.StatusCode, resp.Header, errBody)
		default:
			// Credentials, credit, model, permission, size, an exhausted usage window: say which.
			return nil, NewProviderError(pctx, resp.StatusCode, resp.Header, errBody)
		}
	}
}

// DescribeImage shows one image to the model and returns what it says about it (ImageDescriber).
// Every current Claude model reads images, so vision_analyze needs no separate vision endpoint.
// It is a single short request outside the run's conversation: no tools, no history, and the
// image is never added to the prompt that later turns pay for.
func (p *AnthropicProvider) DescribeImage(ctx context.Context, modelID, mimeType string, data []byte, prompt string) (string, error) {
	maxToks := 4096 // room for the model's thinking as well as a description
	if limit := p.maxTokensFor(modelID); limit < maxToks {
		maxToks = limit
	}
	payload := map[string]any{
		"model":      modelID,
		"max_tokens": maxToks,
		"messages": []map[string]any{{"role": "user", "content": []map[string]any{
			{"type": "image", "source": map[string]any{"type": "base64", "media_type": mimeType, "data": base64.StdEncoding.EncodeToString(data)}},
			{"type": "text", "text": prompt},
		}}},
	}
	if !p.effortOmitted.Load() && anthropicTakesEffort(modelID) {
		payload["output_config"] = map[string]any{"effort": "low"}
	}
	body, err := json.Marshal(payload)
	if err != nil {
		return "", err
	}
	client := p.HTTPClient
	if client == nil {
		client = http.DefaultClient
	}
	delay := p.retryDelay
	if delay == nil {
		delay = backoff
	}
	ctx, cancel := context.WithTimeout(ctx, 2*time.Minute)
	defer cancel()
	for attempt := 1; ; attempt++ {
		hreq, err := http.NewRequestWithContext(ctx, http.MethodPost, p.BaseURL+"/messages", bytes.NewReader(body))
		if err != nil {
			return "", err
		}
		hreq.Header.Set("content-type", "application/json")
		hreq.Header.Set("anthropic-version", anthropicVersion)
		hreq.Header.Set("x-api-key", p.APIKey)
		resp, err := client.Do(hreq)
		var raw []byte
		status := 0
		if err == nil {
			raw, err = io.ReadAll(io.LimitReader(resp.Body, 4<<20))
			_ = resp.Body.Close()
			status = resp.StatusCode
		}
		if err != nil || status == http.StatusTooManyRequests || status >= 500 {
			if ctx.Err() == nil && attempt < 3 {
				if sErr := sleepWithContext(ctx, delay(attempt)); sErr != nil {
					return "", sErr
				}
				continue
			}
			if err != nil {
				return "", err
			}
		}
		if status != http.StatusOK {
			return "", fmt.Errorf("anthropic HTTP %d: %s", status, strings.TrimSpace(string(raw)))
		}
		var parsed struct {
			StopReason string `json:"stop_reason"`
			Content    []struct {
				Type string `json:"type"`
				Text string `json:"text"`
			} `json:"content"`
		}
		if err := json.Unmarshal(raw, &parsed); err != nil {
			return "", fmt.Errorf("decode image description: %w", err)
		}
		if parsed.StopReason == "refusal" {
			return "", errors.New("the model declined to describe this image")
		}
		var text strings.Builder
		for _, b := range parsed.Content {
			if b.Type == "text" {
				text.WriteString(b.Text)
			}
		}
		return strings.TrimSpace(text.String()), nil
	}
}

// readStream assembles a streamed Messages response.
func (p *AnthropicProvider) readStream(ctx context.Context, r io.Reader, req GenerateRequest, maxTokens int) (*GenerateResponse, error) {
	type block struct {
		kind string
		id   string
		name string
		data string          // redacted_thinking payload
		text strings.Builder // text, or thinking text
		json strings.Builder // tool_use input
		sig  strings.Builder // thinking signature
	}
	var blocks []*block
	gen := &GenerateResponse{}
	onDelta := deltaSink(ctx, p.OnDelta)
	idle := p.StreamIdleTimeout
	if idle <= 0 {
		idle = 180 * time.Second
	}
	lines := make(chan string)
	errc := make(chan error, 1)
	// done releases the reader when this function returns early (idle timeout, stream error), so
	// it does not stay blocked on a line nobody will take.
	done := make(chan struct{})
	defer close(done)
	go func() {
		sc := bufio.NewScanner(r)
		sc.Buffer(make([]byte, 0, 64*1024), 16<<20)
		for sc.Scan() {
			select {
			case lines <- sc.Text():
			case <-ctx.Done():
				return
			case <-done:
				return
			}
		}
		errc <- sc.Err()
		close(lines)
	}()
	stopReason := ""
	idleTimer := time.NewTimer(idle)
	defer idleTimer.Stop()
	for {
		var line string
		var ok bool
		idleTimer.Reset(idle)
		select {
		case <-ctx.Done():
			return nil, ctx.Err()
		case <-idleTimer.C:
			return nil, &TransientError{AccountID: req.AccountID, Err: fmt.Errorf("anthropic stream idle for %s", idle)}
		case line, ok = <-lines:
		}
		if !ok {
			if err := <-errc; err != nil {
				return nil, &TransientError{AccountID: req.AccountID, Err: err}
			}
			break
		}
		data, found := strings.CutPrefix(line, "data: ")
		if !found {
			continue
		}
		var ev struct {
			Type    string `json:"type"`
			Index   int    `json:"index"`
			Message struct {
				Usage                anthropicUsage        `json:"usage"`
				InputTransformations []inputTransformation `json:"input_transformations"`
			} `json:"message"`
			InputTransformations []inputTransformation `json:"input_transformations"`
			ContentBlock         struct {
				Type      string `json:"type"`
				ID        string `json:"id"`
				Name      string `json:"name"`
				Text      string `json:"text"`
				Thinking  string `json:"thinking"`
				Signature string `json:"signature"`
				Data      string `json:"data"`
			} `json:"content_block"`
			Delta struct {
				Type        string `json:"type"`
				Text        string `json:"text"`
				Thinking    string `json:"thinking"`
				Signature   string `json:"signature"`
				PartialJSON string `json:"partial_json"`
				StopReason  string `json:"stop_reason"`
			} `json:"delta"`
			Usage anthropicUsage `json:"usage"`
			Error struct {
				Type    string `json:"type"`
				Message string `json:"message"`
			} `json:"error"`
		}
		if json.Unmarshal([]byte(data), &ev) != nil {
			continue
		}
		for _, tr := range append(ev.Message.InputTransformations, ev.InputTransformations...) {
			if tr.Type == "thinking_dropped" {
				gen.ThinkingDropped++
			}
		}
		switch ev.Type {
		case "message_start":
			ev.Message.Usage.apply(gen)
		case "content_block_start":
			for len(blocks) <= ev.Index {
				blocks = append(blocks, &block{})
			}
			b := blocks[ev.Index]
			b.kind, b.id, b.name, b.data = ev.ContentBlock.Type, ev.ContentBlock.ID, ev.ContentBlock.Name, ev.ContentBlock.Data
			b.text.WriteString(ev.ContentBlock.Text)
			b.text.WriteString(ev.ContentBlock.Thinking)
			b.sig.WriteString(ev.ContentBlock.Signature)
		case "content_block_delta":
			if ev.Index >= len(blocks) {
				continue
			}
			b := blocks[ev.Index]
			switch ev.Delta.Type {
			case "text_delta":
				b.text.WriteString(ev.Delta.Text)
				if onDelta != nil {
					onDelta(ev.Delta.Text)
				}
			case "input_json_delta":
				b.json.WriteString(ev.Delta.PartialJSON)
			case "thinking_delta":
				b.text.WriteString(ev.Delta.Thinking)
			case "signature_delta":
				b.sig.WriteString(ev.Delta.Signature)
			}
		case "message_delta":
			if ev.Delta.StopReason != "" {
				stopReason = ev.Delta.StopReason
			}
			if ev.Usage.OutputTokens > 0 {
				gen.OutputTokens = ev.Usage.OutputTokens
			}
		case "error":
			// An error reported after the 200 is classified like the same failure up front:
			// overload and server trouble stay retryable (a *TransientError), a credit, key or
			// rate-limit error is reported as such.
			sErr := NewStreamProviderError(ProviderErrorContext{BaseURL: p.BaseURL, ModelID: req.ModelID, AccountID: req.AccountID}, ev.Error.Type, ev.Error.Message)
			if pe := new(*ProviderError); errors.As(sErr, pe) && (*pe).Class == ClassUnknown {
				return nil, fmt.Errorf("anthropic stream error %s: %s", ev.Error.Type, trimProviderMessage(ev.Error.Message))
			}
			return nil, sErr
		}
	}
	if stopReason == "" {
		// The stream ended without the event that closes a message: the connection was cut
		// part-way. What arrived is incomplete and must not be acted on.
		return nil, &TransientError{AccountID: req.AccountID, Err: errors.New("anthropic stream ended before the message was complete")}
	}
	cutOffMidCall, cutTool, cutArgBytes := false, "", 0
	if stopReason == "max_tokens" {
		// The output budget ran out. A tool call that was still being written has incomplete
		// arguments; running it would fail (or, worse, write half a file). Drop it.
		for n := len(blocks); n > 0; n = len(blocks) {
			last := blocks[n-1]
			if last.kind != "tool_use" || json.Valid([]byte(strings.TrimSpace(last.json.String()))) {
				break
			}
			blocks = blocks[:n-1]
			cutOffMidCall, cutTool, cutArgBytes = true, last.name, last.json.Len()
		}
	}
	var text strings.Builder
	var calls []wireToolCall
	// verbatim is the content array to send back unchanged on later turns. It is only worth
	// keeping when the turn has thinking, and only safe when every block is one we can reproduce.
	var verbatim []any
	hasThinking, reproducible := false, true
	for _, b := range blocks {
		switch b.kind {
		case "text":
			text.WriteString(b.text.String())
			verbatim = append(verbatim, map[string]any{"type": "text", "text": b.text.String()})
		case "tool_use":
			args := strings.TrimSpace(b.json.String())
			if args == "" {
				args = "{}"
			}
			calls = append(calls, wireToolCall{ID: b.id, Name: b.name, Arguments: args})
			if !json.Valid([]byte(args)) {
				reproducible = false
			}
			verbatim = append(verbatim, map[string]any{"type": "tool_use", "id": b.id, "name": b.name, "input": json.RawMessage(args)})
		case "thinking":
			// Kept even when the text is empty (the default): the signature is what counts.
			hasThinking = true
			verbatim = append(verbatim, map[string]any{"type": "thinking", "thinking": b.text.String(), "signature": b.sig.String()})
		case "redacted_thinking":
			hasThinking = true
			verbatim = append(verbatim, map[string]any{"type": "redacted_thinking", "data": b.data})
		default:
			reproducible = false
		}
	}
	if hasThinking && reproducible && len(calls) > 0 {
		if raw, err := json.Marshal(verbatim); err == nil {
			gen.ProviderContent = string(raw)
		}
	}
	if stopReason == "refusal" {
		// A safety classifier declined the request (HTTP 200). There is nothing to act on, and
		// treating the empty reply as "done" would end the run as if it had succeeded.
		return nil, errors.New("anthropic: the model declined this request (stop_reason=refusal)")
	}
	if len(calls) == 0 && stopReason == "max_tokens" && (cutOffMidCall || strings.TrimSpace(text.String()) == "") {
		// Nothing usable was produced: no complete tool call, and any text was only the lead-in
		// to the call that was cut off, not a final answer. The executor tells the model (naming
		// the call that was cut, so it can be told to split it) and asks again.
		return nil, &OutputTruncatedError{MaxTokens: maxTokens, PartialTool: cutTool, PartialArgBytes: cutArgBytes, Usage: gen}
	}
	if cutOffMidCall {
		// Earlier calls of the response are complete and run; the model is told about the one
		// that was dropped.
		gen.TruncatedToolCall = cutTool
	}
	return finishGenerateResponse(gen, req, text.String(), "", calls), nil
}

type inputTransformation struct {
	Type   string `json:"type"`
	Reason string `json:"reason"`
}

type anthropicUsage struct {
	InputTokens              int `json:"input_tokens"`
	CacheReadInputTokens     int `json:"cache_read_input_tokens"`
	CacheCreationInputTokens int `json:"cache_creation_input_tokens"`
	OutputTokens             int `json:"output_tokens"`
}

func (u anthropicUsage) apply(gen *GenerateResponse) {
	gen.InputTokens = u.InputTokens
	gen.CacheReadTokens = u.CacheReadInputTokens
	gen.CacheWriteTokens = u.CacheCreationInputTokens
	if u.OutputTokens > 0 {
		gen.OutputTokens = u.OutputTokens
	}
}
