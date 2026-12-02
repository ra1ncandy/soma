package dag

import (
	"encoding/json"
	"fmt"
	"path/filepath"
	"regexp"
	"strings"
)

// maxCompletionNudges bounds how often one run can be sent back to work after the model stopped
// calling tools. Each reason is used once: a model that answers the same notice with another
// plain reply has made its decision.
const maxCompletionNudges = 2

// completionGuard watches a run's tool calls so that, when the model replies without a tool call
// (which ends the run), the kernel can tell "finished" from "stopped early". It costs nothing on
// runs that end cleanly: it only ever adds a turn where the run's own record says work is open.
//
// It looks at four things, all of them facts from the run rather than guesses about the task:
// code was written and never run; code was edited and the command run after it failed; the run
// stopped right after sending the same failing call twice; the final reply of a run that wrote
// something says in so many words that part of it is not done.
//
// Which facts count was settled by replaying 857 recorded arena runs: together these fire on
// about 1% of runs that passed their grader and on a quarter of those that failed. A failed last
// command alone is not enough (probes fail by design: grep finding nothing, a deliberate
// error-path check), so it only counts while there is an edit no command has passed since; and
// "I did not test X" in the reply is no signal at all, since passing runs say it just as often.
type completionGuard struct {
	// lastRunFailed: the latest command failed, and code was edited since a command last passed.
	lastRunFailed bool
	lastFailedCmd string
	// editedSincePass: code was edited and no command has passed since.
	editedSincePass bool
	// wrote: the run changed a file at all (the reply check is pointless for pure questions).
	wrote      bool
	unrunEdits []string
	// recentCalls holds the latest tool calls, to spot a failing one sent twice in a row of
	// attempts; repeatedFail names the tool while the run's last call is such a repeat.
	recentCalls  []guardCall
	repeatedFail string
	used         map[string]bool
}

type guardCall struct {
	key    string
	failed bool
}

// repeatWindow is how many of the latest tool calls are searched for an earlier failure of the
// call that has just failed again.
const repeatWindow = 6

const codeExtPattern = `(?:py|go|java|js|mjs|ts|tsx|c|h|cc|cpp|hpp|rs|rb|php|pl|sh|sql|kt|cs|lua)`

// execWritesCode spots a shell command that writes a code file: a redirect or tee whose target
// (the very next word) is a code file, or sed -i naming one. The file name is captured.
var execWritesCode = regexp.MustCompile(`(?i)(?:(?:^|[\s;&|(])\d?>>?\s*|\btee\s+(?:-a\s+)?|\bsed\s+-i\S*\s[^|;&\n]*?)([\w./~-]+\.` + codeExtPattern + `)(?:\s|$|[;&|)<])`)

// codeFileExts are files whose content is executed or compiled, so writing one without running
// anything afterwards leaves the change unchecked. Documents, data and configuration are not
// listed: there is often nothing to run for them.
var codeFileExts = map[string]bool{
	".py": true, ".go": true, ".java": true, ".js": true, ".mjs": true, ".cjs": true, ".ts": true, ".tsx": true, ".jsx": true,
	".c": true, ".h": true, ".cc": true, ".cpp": true, ".hpp": true, ".rs": true, ".rb": true, ".php": true, ".pl": true,
	".sh": true, ".bash": true, ".lua": true, ".kt": true, ".scala": true, ".swift": true, ".cs": true, ".ex": true, ".exs": true,
	".hs": true, ".ml": true, ".clj": true, ".sql": true, ".awk": true, ".zig": true, ".nim": true, ".r": true, ".jl": true,
}

func isCodeFile(path string) bool {
	base := strings.ToLower(filepath.Base(path))
	if base == "makefile" || base == "gnumakefile" || base == "dockerfile" {
		return true
	}
	return codeFileExts[filepath.Ext(base)]
}

// pureCodeWrite reports the code file a shell command writes when writing it is all the command
// does (a heredoc or a redirect with nothing chained after it). Such a command is an edit, not a
// run of what it wrote.
func pureCodeWrite(command string) (path string, ok bool) {
	m := execWritesCode.FindStringSubmatch(command)
	if m == nil {
		return "", false
	}
	cmd := strings.TrimSpace(command)
	first, rest, multi := strings.Cut(cmd, "\n")
	if strings.Contains(first, "&&") || strings.Contains(first, "||") || strings.Contains(first, ";") {
		return m[1], false
	}
	if !multi {
		return m[1], true
	}
	// Several lines: a heredoc body, and nothing after the line that ends it. Anything further
	// (often a second heredoc that runs a test of the file) makes the command a run as well.
	hd := heredocTerminator.FindStringSubmatch(first)
	if hd == nil {
		return m[1], false
	}
	lines := strings.Split(rest, "\n")
	for i, line := range lines {
		if strings.TrimSpace(line) == hd[1] {
			return m[1], strings.TrimSpace(strings.Join(lines[i+1:], "")) == ""
		}
	}
	return m[1], false
}

var heredocTerminator = regexp.MustCompile(`<<-?\s*['"]?(\w+)['"]?`)

// bgExited reads the exit code out of a background job's status line.
var bgExited = regexp.MustCompile(`status=exited\(code=(-?\d+)\)`)

func (g *completionGuard) addUnrun(path string) {
	for _, p := range g.unrunEdits {
		if p == path {
			return
		}
	}
	g.unrunEdits = append(g.unrunEdits, path)
}

// ran records the outcome of a command that executed something.
func (g *completionGuard) ran(failed bool, command string) {
	g.unrunEdits = nil
	if !failed {
		g.lastRunFailed, g.lastFailedCmd, g.editedSincePass = false, "", false
		return
	}
	// A failure only counts against an edit nothing has passed since: after a passing run, a
	// non-zero exit is usually a probe (grep finding nothing, a deliberate error-path check).
	g.lastRunFailed = g.editedSincePass
	g.lastFailedCmd = firstLine(command, 160)
}

// observe records one executed tool call, in the order the calls ran.
func (g *completionGuard) observe(tool, argsJSON, observation string) {
	failed := observationFailed(observation)
	key := tool + "|" + strings.TrimSpace(argsJSON)
	// The run "stopped on a repeat" only while its latest call is a failure of a call that had
	// already failed, with nothing succeeding in between; any success means the model moved on.
	g.repeatedFail = ""
	if !failed {
		g.recentCalls = g.recentCalls[:0]
	} else {
		for _, c := range g.recentCalls {
			if c.key == key && c.failed {
				g.repeatedFail = tool
			}
		}
		g.recentCalls = append(g.recentCalls, guardCall{key: key, failed: true})
		if len(g.recentCalls) > repeatWindow {
			g.recentCalls = g.recentCalls[len(g.recentCalls)-repeatWindow:]
		}
	}

	var args struct {
		Path    string `json:"path"`
		Command string `json:"command"`
	}
	_ = json.Unmarshal([]byte(argsJSON), &args)

	switch tool {
	case "fs_write", "fs_patch":
		if failed {
			return
		}
		g.wrote = true
		if isCodeFile(args.Path) {
			g.editedSincePass = true
			g.addUnrun(args.Path)
		}
	case "exec", "execute_code":
		// A missing program (exit 127) is not something the model can fix by trying again: it is
		// not installed here, and sending the run back would only burn a turn.
		if path, pure := pureCodeWrite(args.Command); path != "" {
			g.wrote, g.editedSincePass = true, true
			if pure && !failed {
				g.addUnrun(path)
				return
			}
		}
		g.ran(failed && !commandUnavailable(observation), args.Command)
	case "bg_exec":
		// Only the start of a job: the poll that sees it exit decides pass or fail.
		if path, _ := pureCodeWrite(args.Command); path != "" {
			g.wrote, g.editedSincePass = true, true
		}
	case "bg_poll":
		m := bgExited.FindStringSubmatch(observation)
		if m == nil {
			return // still running, or no such job: nothing finished
		}
		g.ran(m[1] != "0" && m[1] != "127", "background job")
	}
}

func commandUnavailable(observation string) bool {
	return strings.HasPrefix(strings.TrimSpace(observation), "exit_code=127")
}

func firstLine(s string, max int) string {
	s = strings.TrimSpace(s)
	if i := strings.IndexByte(s, '\n'); i >= 0 {
		s = s[:i]
	}
	if r := []rune(s); len(r) > max {
		s = string(r[:max]) + "…"
	}
	return s
}

// admitsUnfinished matches a final reply that says, in its own words, that part of the work is
// not done. It is only consulted for runs that wrote something.
//
// Broader wording was tried on recorded runs and rejected: "could not", "TODO", "incomplete",
// "next step", "I will ..." and "does not work" appear in passing runs describing the code or
// the bug they fixed.
var admitsUnfinished = regexp.MustCompile(`(?i)(` +
	`\b(still|yet)\s+(to\s+(write|add|implement|build|port|do)|missing|not\s+(written|done|implemented|finished|complete))|` +
	`\bnot\s+(yet|finished|done|complete|completed)\b|` +
	`\b(failing state|work in progress)\b|` +
	`\b(doesn['’]?t|does not|won['’]?t|will not)\s+(yet\s+)?(compile|build)\b|` +
	`\b(remaining\s+(work|pieces?|parts?|steps?)|still\s+to\s+(be\s+)?(write|written|do|done))\b|` +
	`\b(I['’]?m\s+stopping|stopping\s+here)\b` +
	`)`)

// check is called when the model replies without a tool call. It returns the notice to send
// instead of ending the run, or "" when the run should end. turnsLeft is how many turns remain
// after this one; the guard needs two, one to act on the notice and one to answer.
func (g *completionGuard) check(finalText string, turnsLeft int) string {
	if turnsLeft < 2 || len(g.used) >= maxCompletionNudges {
		return ""
	}
	reason, notice := "", ""
	switch {
	case g.repeatedFail != "" && !g.used["repeated_fail"]:
		reason = "repeated_fail"
		notice = fmt.Sprintf("the last thing you did was send a %s call that had already failed with the same arguments, and it failed again. Sending it a third time will fail the same way: read the error, take a different approach, and finish the task.", g.repeatedFail)
	case g.lastRunFailed && !g.used["failed_run"]:
		reason = "failed_run"
		cmd := ""
		if g.lastFailedCmd != "" {
			cmd = " (`" + g.lastFailedCmd + "`)"
		}
		notice = fmt.Sprintf("the last command you ran%s failed, after you edited code that nothing has passed with since. If that failure is the expected result of a deliberate check, finish and say so; otherwise fix the cause and run it again.", cmd)
	case len(g.unrunEdits) > 0 && !g.used["unrun_edit"]:
		reason = "unrun_edit"
		notice = fmt.Sprintf("you wrote %s and nothing has been run since, so that code has never been executed. Run it once (the project's tests, a compile, or a short script that exercises what the task asks for) and fix what that shows. If it cannot run in this sandbox or must not be run (a deployment script, a migration), check it without executing it (a syntax check, a dry run) and say in your summary that it was not run.", strings.Join(quoteAll(g.unrunEdits, 4), ", "))
	case g.wrote && !g.used["admits_unfinished"] && admitsUnfinished.MatchString(finalText):
		reason = "admits_unfinished"
		notice = fmt.Sprintf("your reply says something is still open (%q). If it is part of the task, do it now; if the task does not ask for it or it cannot be done here, finish again and say that in one sentence.", firstLine(admitsUnfinished.FindString(finalText), 80))
	}
	if reason == "" {
		return ""
	}
	if g.used == nil {
		g.used = map[string]bool{}
	}
	g.used[reason] = true
	return "[soma] NOT FINISHED: " + notice + " A reply without a tool call ends the run."
}

func quoteAll(paths []string, max int) []string {
	out := make([]string, 0, len(paths))
	for i, p := range paths {
		if i == max {
			out = append(out, fmt.Sprintf("%d more", len(paths)-max))
			break
		}
		out = append(out, "`"+p+"`")
	}
	return out
}
