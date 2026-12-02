package dag

import (
	"encoding/json"
	"fmt"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
)

func writeEntry(turn int, path, content string, appendMode bool, obs string) compiler.LogEntry {
	args := map[string]any{"path": path, "content": content}
	if appendMode {
		args["append"] = true
	}
	b, _ := json.Marshal(args)
	if obs == "" {
		obs = fmt.Sprintf("wrote %d bytes to %s", len(content), path)
	}
	return compiler.LogEntry{Kind: "turn", TurnIndex: turn, ToolName: "fs_write", ToolCallID: fmt.Sprintf("w%d", turn), ArgsJSON: string(b), Observation: obs}
}

func codeEntry(turn int, tool, body, obs string) compiler.LogEntry {
	key := "command"
	if tool == "execute_code" {
		key = "code"
	}
	b, _ := json.Marshal(map[string]any{key: body})
	return compiler.LogEntry{Kind: "turn", TurnIndex: turn, ToolName: tool, ToolCallID: fmt.Sprintf("c%d", turn), ArgsJSON: string(b), Observation: obs}
}

func TestCompactedArgs(t *testing.T) {
	big := strings.Repeat("line of code\n", 200)
	script := strings.Repeat("print('check')\n", 100)
	entries := []compiler.LogEntry{
		writeEntry(1, "app.py", big, false, ""),                                                             // 0: replaced at turn 4: dead
		writeEntry(2, "lib.py", big, false, ""),                                                             // 1: never replaced: kept
		codeEntry(3, "execute_code", script, "exit_code=0 tool_calls=0\nok"),                                // 2: old, passed: compacted
		writeEntry(4, "app.py", big+"more\n", false, ""),                                                    // 3: current version: kept
		codeEntry(5, "execute_code", script, "exit_code=1\nTraceback"),                                      // 4: failed: kept
		writeEntry(6, "notes.py", big, false, "TOOL ERROR: path escapes workspace"),                         // 5: failed write: kept
		writeEntry(7, "notes.py", big, false, ""),                                                           // 6
		codeEntry(8, "exec", "ls", "exit_code=0\na b"),                                                      // 7: short: kept
		codeEntry(14, "execute_code", script, "exit_code=0 tool_calls=0\nok"),                               // 8: recent: kept
		writeEntry(15, "lib.py", "x = 1\n", true, "appended 6 bytes to lib.py (now 2606 bytes, 201 lines)"), // 9: an append does not replace lib.py
		codeEntry(16, "exec", "true", "exit_code=0"),                                                        // 10
	}
	got := compactedArgs(entries)
	for _, kept := range []int{1, 3, 4, 5, 6, 7, 8, 9, 10} {
		if _, ok := got[kept]; ok {
			t.Errorf("entry %d must be sent as recorded, got stub %q", kept, got[kept])
		}
	}
	for _, idx := range []int{0, 2} {
		stub, ok := got[idx]
		if !ok {
			t.Fatalf("entry %d was not compacted", idx)
		}
		var obj map[string]any
		if err := json.Unmarshal([]byte(stub), &obj); err != nil {
			t.Fatalf("stub %d is not a JSON object: %q", idx, stub)
		}
		if len(stub) > 500 {
			t.Errorf("stub %d is %d bytes: too long to be worth it", idx, len(stub))
		}
	}
	if !strings.Contains(got[0], `"path":"app.py"`) || !strings.Contains(got[0], "200 lines") && !strings.Contains(got[0], "201 lines") {
		t.Errorf("the write stub must keep the path and say how much was written: %s", got[0])
	}
	if !strings.Contains(got[2], "print('check')") || !strings.Contains(got[2], "exited 0") {
		t.Errorf("the script stub must keep its first lines and say it passed: %s", got[2])
	}

	// A short conversation is never touched.
	if n := len(compactedArgs(entries[:3])); n != 0 {
		t.Errorf("nothing is old enough in a 3-turn log, got %d stubs", n)
	}
}

// The script boundary moves in blocks: adding one turn must not change which earlier messages
// are stubbed, except when a block boundary is crossed.
func TestCompactedArgsBoundaryMovesInBlocks(t *testing.T) {
	script := strings.Repeat("print('check')\n", 100)
	var entries []compiler.LogEntry
	changes := 0
	prev := ""
	for turn := 1; turn <= 30; turn++ {
		entries = append(entries, codeEntry(turn, "execute_code", script, "exit_code=0 tool_calls=0\nok"))
		got := compactedArgs(entries)
		sig := fmt.Sprint(len(got))
		if sig != prev {
			changes++
			prev = sig
		}
	}
	if changes > 30/compactBlockTurns+1 {
		t.Errorf("the set of stubbed scripts changed %d times in 30 turns; want at most once per %d turns", changes, compactBlockTurns)
	}
}

func TestBuildMessagesCompactsOnlyWhenEnabled(t *testing.T) {
	big := strings.Repeat("line of code\n", 200)
	frame := compiler.CompiledFrame{Layer0: "sys", Structured: true, Layer2Entries: []compiler.LogEntry{
		writeEntry(1, "app.py", big, false, ""),
		writeEntry(2, "app.py", big, false, ""),
		codeEntry(3, "exec", "true", "exit_code=0"),
		codeEntry(4, "exec", "true", "exit_code=0"),
		codeEntry(5, "exec", "true", "exit_code=0"),
	}}
	size := func() int {
		b, _ := json.Marshal(buildMessages(frame, false, false))
		return len(b)
	}
	t.Setenv("SOMA_COMPACT_HISTORY", "")
	full := size()
	t.Setenv("SOMA_COMPACT_HISTORY", "1")
	lean := size()
	if lean >= full-2000 {
		t.Fatalf("compaction saved %d of %d bytes: the replaced write was not stubbed", full-lean, full)
	}
}
