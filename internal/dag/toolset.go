package dag

import (
	"os"
	"sort"
	"strings"

	"github.com/ra1ncandy/soma/internal/compiler"
)

// WorkOrderOptions says which optional capabilities a one-shot run has, so their tools are
// offered only when they can work.
type WorkOrderOptions struct {
	Browser bool // a browser MCP server is attached (browser_task)
	Desktop bool // the virtual desktop is attached (desktop_task)
	MCP     bool // any MCP server is attached (mcp_call, tool_search)
	Skills  bool // the project or the user has skills to read (skill_manage)
}

// workOrderCore is what a one-shot work order needs: files, shell, paged output, the web, a look
// at an image and a read of project memory. The to-do list is left out: in recorded runs it was
// used as a progress log, one model call per update (2.7% of all calls), and nobody is watching a
// one-shot run's list.
var workOrderCore = []string{
	"bg_exec", "bg_kill", "bg_poll", "exec", "execute_code",
	"fs_grep", "fs_list", "fs_patch", "fs_read", "fs_write",
	"memory_search", "page_grep", "page_search", "page_slice",
	"vision_analyze", "web_extract", "web_search",
}

// WorkOrderTools is the tool set for a one-shot work order (`soma ask`).
//
// Every tool definition is sent with every model call. In recorded arena runs soma offered 31
// tools and the models used 11; the definitions and the kernel prompt together were 44% of all
// input tokens on a provider that bills them each time. So a work order is offered the tools it
// can use, and the rest stay with the surfaces they are for: asking the user a question
// (clarify: nobody is there to answer, and the run would end waiting), schedules, skill and
// memory authoring, branching, the cross-agent blackboard, payment brokers, and delegation.
//
// SOMA_TOOLS=all restores the full list.
func WorkOrderTools(o WorkOrderOptions) []string {
	if strings.EqualFold(strings.TrimSpace(os.Getenv("SOMA_TOOLS")), "all") {
		return nil
	}
	set := append([]string(nil), workOrderCore...)
	if o.Browser {
		set = append(set, "browser_task")
	}
	if o.Desktop {
		set = append(set, "desktop_task")
	}
	if o.MCP || o.Browser || o.Desktop {
		set = append(set, "mcp_call", "tool_search")
	}
	if o.Skills {
		set = append(set, "skill_manage")
	}
	sort.Strings(set)
	return set
}

// offeredTools is the tool set a run is offered: ToolSet, minus tools that cannot work in it.
//
// broker_call needs a broker router on the tool runner, and no surface configures one yet, so a
// run without one is not offered a tool whose every call would fail. Each definition is sent
// with every model call.
func (e *Executor) offeredTools() []string {
	lr, ok := e.Tools.(*LocalToolRunner)
	if !ok || lr == nil || lr.Broker != nil {
		return e.ToolSet
	}
	if e.ToolSet == nil {
		all := openAITools()
		out := make([]string, 0, len(all))
		for _, t := range all {
			if n := wireToolName(t); n != "broker_call" {
				out = append(out, n)
			}
		}
		return out
	}
	out := make([]string, 0, len(e.ToolSet))
	for _, n := range e.ToolSet {
		if n != "broker_call" {
			out = append(out, n)
		}
	}
	return out
}

// HasSkills reports whether a run in this workspace would be shown a skill index.
func HasSkills(workspacePath, somaDir string) bool {
	return len(skillIndexFor(workspacePath, somaDir)) > 0
}

func allowedSet(allowed []string) map[string]bool {
	if allowed == nil {
		return nil
	}
	m := make(map[string]bool, len(allowed))
	for _, n := range allowed {
		m[n] = true
	}
	return m
}

// toolsFor is the wire tool list restricted to allowed names (nil means every tool). The order
// is the canonical one, so the list is byte-stable for a given set.
func toolsFor(allowed []string) []map[string]any {
	all := openAITools()
	set := allowedSet(allowed)
	if set == nil {
		return all
	}
	out := make([]map[string]any, 0, len(set))
	for _, t := range all {
		if set[wireToolName(t)] {
			out = append(out, t)
		}
	}
	return out
}

// syscallsFor is the Layer 0 syscall list restricted the same way.
func syscallsFor(allowed []string) []compiler.SyscallDef {
	all := CoreSyscalls()
	set := allowedSet(allowed)
	if set == nil {
		return all
	}
	out := make([]compiler.SyscallDef, 0, len(set))
	for _, sc := range all {
		if set[sc.Name] {
			out = append(out, sc)
		}
	}
	return out
}
