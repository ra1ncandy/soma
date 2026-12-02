package dag

import (
	"encoding/json"
	"fmt"
	"os"
	"strconv"
	"strings"
)

// configuredTemperature reads SOMA_TEMPERATURE; unset means "use the provider's default".
func configuredTemperature() (float64, bool) {
	s := strings.TrimSpace(os.Getenv("SOMA_TEMPERATURE"))
	if s == "" {
		return 0, false
	}
	t, err := strconv.ParseFloat(s, 64)
	if err != nil || t < 0 || t > 2 {
		return 0, false
	}
	return t, true
}

// DefaultReasoningEffort is what soma asks of reasoning models unless configured otherwise. An
// agent loop makes many small decisions and can check them against tool results, so long hidden
// deliberation on every turn mostly buys output tokens and latency: in the arena's hard tier,
// low effort cut output tokens and wall time by more than half with no loss in pass rate, and
// "minimal" cut them further; no reasoning at all ("none") started failing the hardest tasks.
const DefaultReasoningEffort = "minimal"

// effectiveReasoningEffort resolves the effort to request: the explicit setting, then
// SOMA_REASONING_EFFORT, then DefaultReasoningEffort. "provider" (or "default") means "send
// nothing and let the provider decide".
func effectiveReasoningEffort(explicit string) string {
	e := strings.ToLower(strings.TrimSpace(explicit))
	if e == "" {
		e = strings.ToLower(strings.TrimSpace(os.Getenv("SOMA_REASONING_EFFORT")))
	}
	switch e {
	case "":
		return DefaultReasoningEffort
	case "provider", "default":
		return ""
	}
	return e
}

// Effort fallback levels, remembered per provider after an endpoint rejects the setting.
const (
	effortAsConfigured int32 = iota
	effortDowngraded         // "minimal" is not accepted everywhere: send "low" instead
	effortOmitted            // the endpoint takes no effort setting at all
)

// effortAtLevel is the effort to send once an endpoint has rejected earlier attempts.
func effortAtLevel(effort string, level int32) string {
	switch {
	case level >= effortOmitted:
		return ""
	case level == effortDowngraded:
		return "low"
	}
	return effort
}

// nextEffortLevel picks the fallback after effort was rejected: "minimal" steps down to "low"
// first, anything else is dropped.
func nextEffortLevel(rejected string) int32 {
	if rejected == "minimal" {
		return effortDowngraded
	}
	return effortOmitted
}

// rejectsReasoningEffort reports whether a 4xx body says the endpoint or model does not accept a
// reasoning-effort setting, so the caller can retry without it.
func rejectsReasoningEffort(status int, body []byte) bool {
	if status != 400 && status != 404 && status != 422 {
		return false
	}
	b := strings.ToLower(string(body))
	return strings.Contains(b, "reasoning_effort") || strings.Contains(b, "reasoning.effort") ||
		(strings.Contains(b, "reasoning") && (strings.Contains(b, "unsupported") || strings.Contains(b, "not supported") ||
			strings.Contains(b, "unrecognized") || strings.Contains(b, "unknown") || strings.Contains(b, "extra inputs")))
}

// OutputTruncatedError means the model spent its whole output budget without emitting anything
// the kernel can act on: either nothing at all (often all hidden reasoning), or a tool call whose
// arguments were cut off part-way (PartialTool). The executor treats it as a wasted turn and
// tells the model, instead of failing the run or dispatching half a call.
type OutputTruncatedError struct {
	MaxTokens int
	Reason    string
	// PartialTool names the tool call that was cut off, when there was one; PartialArgBytes is how
	// much of its arguments had arrived.
	PartialTool     string
	PartialArgBytes int
	// Usage is what the discarded response cost, when the provider reported it.
	Usage *GenerateResponse
}

func (e *OutputTruncatedError) Error() string {
	if e.PartialTool != "" {
		return fmt.Sprintf("model output truncated at max_tokens=%d in the middle of a %s call %s", e.MaxTokens, e.PartialTool, e.Reason)
	}
	return fmt.Sprintf("model output truncated at max_tokens=%d before emitting content or tool calls %s", e.MaxTokens, e.Reason)
}

// dropTruncatedCall removes the last tool call when the response stopped at the output limit and
// that call's arguments are not complete JSON: half a call must not be dispatched (the tool would
// only report a parse error, and models tend to resend the same oversized call). It returns the
// calls to keep and the one that was cut, if any.
func dropTruncatedCall(calls []wireToolCall, hitOutputLimit bool) ([]wireToolCall, *wireToolCall) {
	n := len(calls)
	if !hitOutputLimit || n == 0 {
		return calls, nil
	}
	last := calls[n-1]
	if args := strings.TrimSpace(last.Arguments); args == "" || json.Valid([]byte(args)) {
		return calls, nil
	}
	return calls[:n-1], &last
}

// wireToolCall is a tool call as decoded from any provider protocol.
type wireToolCall struct {
	ID        string
	Name      string
	Arguments string
}

// finishGenerateResponse fills the protocol-independent part of a GenerateResponse: assistant
// text, reasoning digest, tool call specs (effect class, cited pages, stable call IDs) and the
// state hash used by the stall breaker. Every provider adapter ends with it.
func finishGenerateResponse(gen *GenerateResponse, req GenerateRequest, content, reasoningContent string, calls []wireToolCall) *GenerateResponse {
	content = strings.TrimSpace(content)
	gen.AssistantContent = content
	gen.ReasoningContent = strings.TrimSpace(reasoningContent)
	reasoning := content
	if reasoning == "" {
		reasoning = gen.ReasoningContent
	}
	if r := []rune(reasoning); len(r) > 280 {
		reasoning = string(r[:277]) + "..."
	}

	if len(calls) == 0 {
		gen.Reasoning = reasoning
		gen.Done = true
		gen.FinalSummary = content
		gen.StateHash = shortHashHex([]byte("done|" + content))
		return gen
	}

	var specs []ToolCallSpec
	var hashParts, names []string
	for idx, c := range calls {
		callID := strings.TrimSpace(c.ID)
		if callID == "" {
			callID = fmt.Sprintf("call_e%d_t%d_%d", req.Frame.Epoch, req.TurnIndex, idx)
		}
		argsJSON := strings.TrimSpace(c.Arguments)
		if argsJSON == "" {
			argsJSON = "{}"
		}
		var refs []string
		var argMap map[string]any
		if json.Unmarshal([]byte(argsJSON), &argMap) == nil {
			if pid, ok := argMap["page_id"].(string); ok && strings.TrimSpace(pid) != "" {
				refs = append(refs, strings.TrimPrefix(strings.TrimSpace(pid), "@"))
			}
		}
		specs = append(specs, ToolCallSpec{
			CallID:            callID,
			Name:              c.Name,
			ArgsJSON:          argsJSON,
			EffectClass:       inferToolEffectClass(c.Name),
			ReferencedPageIDs: refs,
		})
		hashParts = append(hashParts, c.Name+"|"+argsJSON)
		names = append(names, c.Name)
	}
	if reasoning == "" {
		reasoning = fmt.Sprintf("invoke %s", strings.Join(names, ", "))
	}
	gen.Reasoning = reasoning
	gen.Done = false
	gen.ToolCalls = specs
	gen.ToolCall = &gen.ToolCalls[0]
	gen.StateHash = shortHashHex([]byte(strings.Join(hashParts, ";")))
	return gen
}
