package dag

import (
	"encoding/json"
	"fmt"
	"os"
	"strings"

	"github.com/ra1ncandy/soma/internal/compiler"
)

// History compaction (experimental, SOMA_COMPACT_HISTORY=1).
//
// Every model call resends the whole conversation, and the largest part of it is not what tools
// returned but what the model itself wrote: file contents passed to fs_write and scripts passed
// to execute_code. In recorded runs those arguments were a third of all input tokens, and much
// of it was dead: a file body that a later fs_write replaced no longer exists anywhere, and a
// one-off script that already ran and exited 0 has done its job (its output stays).
//
// Compaction replaces exactly those two kinds of argument with a short stub when the request is
// assembled. The log itself is untouched, so traces and replay keep the full text.
//
// It is off by default because it changes bytes of earlier messages. A provider that discounts a
// cached prefix re-bills everything after the first changed message, and Anthropic binds
// thinking blocks to the conversation that produced them. To keep such changes rare, scripts are
// compacted in blocks (see compactBlockTurns), not one more on every turn.

const (
	// compactKeepTurns is how many of the latest turns are never touched.
	compactKeepTurns = 3
	// compactBlockTurns: the age boundary for scripts moves in steps of this many turns.
	compactBlockTurns = 6
	// compactMinBytes: arguments shorter than this are not worth a stub.
	compactMinBytes = 600
)

func compactHistoryEnabled() bool {
	switch strings.ToLower(strings.TrimSpace(os.Getenv("SOMA_COMPACT_HISTORY"))) {
	case "1", "true", "on", "yes":
		return true
	}
	return false
}

// compactedArgs returns, by entry index, the replacement arguments for tool calls whose original
// arguments need not be sent again. Entries not in the map are sent as recorded.
func compactedArgs(entries []compiler.LogEntry) map[int]string {
	out := map[int]string{}
	maxTurn := 0
	for _, e := range entries {
		if e.TurnIndex > maxTurn {
			maxTurn = e.TurnIndex
		}
	}
	// Scripts are compacted once they are older than the block boundary.
	boundary := ((maxTurn - compactKeepTurns) / compactBlockTurns) * compactBlockTurns

	// The last successful whole-file write of each path: earlier writes of that path are dead.
	lastFullWrite := map[string]int{}
	type write struct {
		path   string
		append bool
		ok     bool
	}
	writes := map[int]write{}
	for i, e := range entries {
		if e.Kind != "turn" || e.ToolName != "fs_write" {
			continue
		}
		var a struct {
			Path   string `json:"path"`
			Append any    `json:"append"`
		}
		if json.Unmarshal([]byte(e.ArgsJSON), &a) != nil || a.Path == "" {
			continue
		}
		w := write{path: a.Path, append: BoolArg(a.Append), ok: !observationFailed(e.Observation)}
		writes[i] = w
		if w.ok && !w.append {
			lastFullWrite[a.Path] = i
		}
	}

	for i, e := range entries {
		if e.Kind != "turn" || e.Masked || len(e.ArgsJSON) < compactMinBytes || e.TurnIndex > maxTurn-compactKeepTurns {
			continue
		}
		switch e.ToolName {
		case "fs_write":
			w, known := writes[i]
			if !known || !w.ok {
				continue
			}
			if last, ok := lastFullWrite[w.path]; ok && last > i {
				var a struct {
					Content string `json:"content"`
				}
				_ = json.Unmarshal([]byte(e.ArgsJSON), &a)
				stub := fmt.Sprintf("[soma: %d lines (%d bytes) written here; a later fs_write replaced this file, so the text is not repeated. fs_read %s shows the current file.]",
					strings.Count(a.Content, "\n")+1, len(a.Content), w.path)
				args := map[string]any{"path": w.path, "content": stub}
				if w.append {
					args["append"] = true
				}
				if b, err := json.Marshal(args); err == nil {
					out[i] = string(b)
				}
			}
		case "execute_code", "exec":
			if e.TurnIndex > boundary || observationFailed(e.Observation) || !strings.HasPrefix(strings.TrimSpace(e.Observation), "exit_code=0") {
				continue
			}
			var a map[string]any
			if json.Unmarshal([]byte(e.ArgsJSON), &a) != nil {
				continue
			}
			key := "command"
			if e.ToolName == "execute_code" {
				key = "code"
			}
			body, _ := a[key].(string)
			if len(body) < compactMinBytes {
				continue
			}
			lines := strings.Split(body, "\n")
			head := lines
			if len(head) > 3 {
				head = head[:3]
			}
			a[key] = fmt.Sprintf("%s\n# [soma: %d lines (%d bytes) ran here and exited 0; the rest is not repeated, its output is below.]",
				strings.Join(head, "\n"), len(lines), len(body))
			if b, err := json.Marshal(a); err == nil && len(b) < len(e.ArgsJSON) {
				out[i] = string(b)
			}
		}
	}
	return out
}
