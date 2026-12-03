package dag

import (
	"encoding/json"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/broker"
)

func TestWorkOrderTools(t *testing.T) {
	names := func(tools []map[string]any) []string {
		var out []string
		for _, tool := range tools {
			out = append(out, wireToolName(tool))
		}
		return out
	}
	all := names(toolsFor(nil))
	base := WorkOrderTools(WorkOrderOptions{})
	offered := names(toolsFor(base))
	if len(offered) != len(base) {
		t.Fatalf("every work-order tool must exist in the registry: offered %v, set %v", offered, base)
	}
	if len(offered) >= len(all) || len(offered) < 10 {
		t.Fatalf("work-order set has %d of %d tools", len(offered), len(all))
	}
	has := func(set []string, name string) bool {
		for _, n := range set {
			if n == name {
				return true
			}
		}
		return false
	}
	for _, need := range []string{"exec", "fs_read", "fs_write", "fs_patch", "fs_grep", "execute_code", "page_slice", "bg_poll", "web_search"} {
		if !has(offered, need) {
			t.Errorf("work-order set lacks %s", need)
		}
	}
	// Nobody answers a one-shot run: a question would end it waiting for input.
	for _, absent := range []string{"clarify", "cronjob_manage", "desktop_task", "browser_task", "mcp_call", "skill_manage"} {
		if has(offered, absent) {
			t.Errorf("work-order set offers %s without the capability behind it", absent)
		}
	}
	full := WorkOrderTools(WorkOrderOptions{Browser: true, Desktop: true, Skills: true})
	for _, need := range []string{"browser_task", "desktop_task", "mcp_call", "tool_search", "skill_manage"} {
		if !has(full, need) {
			t.Errorf("attached capability did not add %s", need)
		}
	}

	// The saving the set exists for: the definitions are sent with every call.
	size := func(tools []map[string]any) int {
		b, _ := json.Marshal(tools)
		return len(b)
	}
	if a, w := size(toolsFor(nil)), size(toolsFor(base)); w*10 > a*7 {
		t.Errorf("work-order tool definitions are %d bytes of %d: expected a cut of at least 30%%", w, a)
	}

	// The Layer 0 syscall list follows the same set.
	for _, sc := range syscallsFor(base) {
		if !has(base, sc.Name) {
			t.Errorf("syscall list offers %s outside the set", sc.Name)
		}
	}

	t.Setenv("SOMA_TOOLS", "all")
	if WorkOrderTools(WorkOrderOptions{}) != nil {
		t.Error("SOMA_TOOLS=all must restore the full list")
	}
}

func TestKernelSystemPromptForToolSet(t *testing.T) {
	full := kernelSystemPrompt(nil)
	if full != defaultKernelSystemPrompt() {
		t.Fatal("an unrestricted run must get the default prompt")
	}
	// The pieces that are cut must really be in the default prompt, or the cut is silently lost.
	for _, piece := range []string{promptToolSentence, promptDesktopPaths, promptDesktopRule} {
		if !strings.Contains(full, piece) {
			t.Fatalf("the default prompt no longer contains %.60q...", piece)
		}
	}
	lean := kernelSystemPrompt(WorkOrderTools(WorkOrderOptions{}))
	for _, gone := range []string{"Available workspace tools:", "desktop_task", "Virtual Desktop", "publish_finding"} {
		if strings.Contains(lean, gone) {
			t.Errorf("the work-order prompt still mentions %q", gone)
		}
	}
	for _, kept := range []string{"You are soma", "(1) Every turn is a round trip", "Use relative paths inside `/workspace` (e.g. `artifacts/...`).", "(6) Verify once", "(10) Make sure edits landed"} {
		if !strings.Contains(lean, kept) {
			t.Errorf("the work-order prompt lost %q", kept)
		}
	}
	withDesktop := kernelSystemPrompt(WorkOrderTools(WorkOrderOptions{Desktop: true}))
	if !strings.Contains(withDesktop, promptDesktopRule) || strings.Contains(withDesktop, "Available workspace tools:") {
		t.Error("a run with a desktop keeps the desktop rule and still drops the tool sentence")
	}
}

// A run whose tool runner has no broker router is not offered broker_call; one that has it is.
func TestBrokerCallIsOfferedOnlyWithABroker(t *testing.T) {
	has := func(names []string, want string) bool {
		for _, n := range names {
			if n == want {
				return true
			}
		}
		return false
	}
	without := &Executor{Tools: &LocalToolRunner{}}
	got := without.offeredTools()
	if got == nil || has(got, "broker_call") {
		t.Fatalf("broker_call offered without a broker: %v", got)
	}
	if !has(got, "exec") || !has(got, "fs_read") || len(got) != len(openAITools())-1 {
		t.Fatalf("only broker_call may be dropped, got %d of %d tools", len(got), len(openAITools()))
	}
	for _, sc := range syscallsFor(got) {
		if sc.Name == "broker_call" {
			t.Fatal("broker_call is still in the Layer 0 syscall list")
		}
	}
	with := &Executor{Tools: &LocalToolRunner{Broker: &broker.Router{}}}
	if with.offeredTools() != nil {
		t.Fatalf("a run with a broker must keep the full tool list, got %v", with.offeredTools())
	}
	restricted := &Executor{Tools: &LocalToolRunner{}, ToolSet: []string{"exec", "broker_call"}}
	if got := restricted.offeredTools(); len(got) != 1 || got[0] != "exec" {
		t.Fatalf("restricted set: %v", got)
	}
	// Scripted runners used by the conformance suites are left alone.
	if (&Executor{}).offeredTools() != nil {
		t.Fatal("an executor without a local tool runner must keep its tool set unchanged")
	}
}
