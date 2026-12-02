package dag

import (
	"context"
	"encoding/json"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/taint"
)

const (
	obsWroteA = "wrote 1 bytes to a.py"
	obsPass   = "exit_code=0\nok"
	obsFail   = "exit_code=1\n2 failed"
)

func TestCompletionGuardCheck(t *testing.T) {
	writeA := func(g *completionGuard) { g.observe("fs_write", `{"path":"a.py","content":"x"}`, obsWroteA) }

	t.Run("clean run ends", func(t *testing.T) {
		var g completionGuard
		writeA(&g)
		g.observe("exec", `{"command":"python3 a.py"}`, obsPass)
		if n := g.check("Fixed the parser and ran the tests.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
	})

	t.Run("failed command after an edit", func(t *testing.T) {
		var g completionGuard
		writeA(&g)
		g.observe("exec", `{"command":"python3 -m pytest -q\necho done"}`, obsFail)
		n := g.check("Done.", 5)
		if !strings.Contains(n, "python3 -m pytest -q") || !strings.Contains(n, "failed") {
			t.Fatalf("notice does not name the failed command: %q", n)
		}
		// The same reason is not used twice: a second plain reply is the model's decision.
		if n := g.check("The failure is expected.", 4); n != "" {
			t.Fatalf("nudged twice for the same reason: %s", n)
		}
	})

	t.Run("a failed probe is not a reason", func(t *testing.T) {
		// No edit at all: a question answered with grep.
		var g completionGuard
		g.observe("exec", `{"command":"grep -c ERROR app.log"}`, "exit_code=1\n0")
		if n := g.check("There are no ERROR lines in the log.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
		// Edit, tests pass, then a deliberate error-path check exits non-zero.
		g = completionGuard{}
		writeA(&g)
		g.observe("exec", `{"command":"python3 -m unittest"}`, obsPass)
		g.observe("exec", `{"command":"python3 a.py --bad-flag"}`, "exit_code=2\nusage: a.py")
		if n := g.check("Done; the bad flag exits 2 as required.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
	})

	t.Run("a later passing command clears the failure", func(t *testing.T) {
		var g completionGuard
		writeA(&g)
		g.observe("exec", `{"command":"make test"}`, "exit_code=2\nboom")
		g.observe("exec", `{"command":"make test"}`, obsPass)
		if n := g.check("Done.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
	})

	t.Run("a missing program is not a failure to fix", func(t *testing.T) {
		var g completionGuard
		g.observe("fs_write", `{"path":"src/lib.rs","content":"x"}`, "wrote 1 bytes to src/lib.rs")
		g.observe("exec", `{"command":"cargo build"}`, "exit_code=127\nsh: cargo: command not found")
		if n := g.check("Rust is not installed here, so the crate could not be built.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
	})

	t.Run("code written and never run", func(t *testing.T) {
		var g completionGuard
		g.observe("exec", `{"command":"ls"}`, "exit_code=0\n")
		g.observe("fs_write", `{"path":"src/Main.java","content":"class Main {}"}`, "wrote 13 bytes to src/Main.java")
		n := g.check("Ported the module to Java.", 5)
		if !strings.Contains(n, "src/Main.java") || !strings.Contains(n, "cannot run in this sandbox") {
			t.Fatalf("notice = %q", n)
		}
	})

	t.Run("code written through the shell and never run", func(t *testing.T) {
		for _, cmd := range []string{
			"cat > solve.py <<'EOF'\nprint(1)\nEOF",
			"printf 'echo hi\\n' > run.sh",
		} {
			var g completionGuard
			args, _ := json.Marshal(map[string]string{"command": cmd})
			g.observe("exec", string(args), "exit_code=0")
			if n := g.check("Done.", 5); !strings.Contains(n, "never been executed") {
				t.Errorf("%q: notice = %q", cmd, n)
			}
		}
		// Writing and running in one command is a run.
		for _, cmd := range []string{
			"cat > solve.py <<'EOF'\nprint(1)\nEOF\npython3 solve.py",
			"cat > solve.py <<'E'\nprint(1)\nE\npython3 - <<'E'\nimport subprocess\nsubprocess.run(['python3','solve.py'])\nE",
			"echo 'print(1)' > solve.py && python3 solve.py",
		} {
			var g completionGuard
			args, _ := json.Marshal(map[string]string{"command": cmd})
			g.observe("exec", string(args), "exit_code=0\n1")
			if n := g.check("Done.", 5); n != "" {
				t.Errorf("%q: unexpected notice %q", cmd, n)
			}
		}
	})

	t.Run("commands that only mention a code file are not edits", func(t *testing.T) {
		for _, cmd := range []string{
			"grep -n '->' a.go",
			"python3 -c 'print(1>0)' x.py",
			"python3 a.py > a.py.log 2>&1",
			"python3 a.py 2>&1",
		} {
			if path, _ := pureCodeWrite(cmd); path != "" {
				t.Errorf("%q treated as writing %q", cmd, path)
			}
		}
	})

	t.Run("documents and data need no run", func(t *testing.T) {
		var g completionGuard
		g.observe("fs_write", `{"path":"NOTES.md","content":"x"}`, "wrote 1 bytes to NOTES.md")
		g.observe("fs_patch", `{"path":"settings.json","search":"a","replace":"b"}`, "patched settings.json (1 hunk(s) applied, 9 bytes)")
		if n := g.check("Wrote the notes.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
	})

	t.Run("a failed write is not an edit", func(t *testing.T) {
		var g completionGuard
		g.observe("fs_patch", `{"path":"a.py","search":"a","replace":"b"}`, "TOOL ERROR: search text not found")
		if n := g.check("Nothing to change.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
	})

	t.Run("stopped after sending the same failing call twice", func(t *testing.T) {
		var g completionGuard
		patch := `{"path":"a.txt","search":"x","replace":"y"}`
		g.observe("fs_patch", patch, "TOOL ERROR: search text not found")
		g.observe("fs_patch", patch, "TOOL ERROR: search text not found")
		if n := g.check("I could not apply the change.", 5); !strings.Contains(n, "fs_patch call that had already failed") {
			t.Fatalf("notice = %q", n)
		}
	})

	t.Run("a repeat that was recovered from is not a reason", func(t *testing.T) {
		// test, fix, test, fix, test: the same command fails twice and then passes.
		var g completionGuard
		for _, obs := range []string{obsFail, obsFail, obsPass} {
			writeA(&g)
			g.observe("exec", `{"command":"python3 -m pytest"}`, obs)
		}
		if n := g.check("All tests pass now.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
		// Two failed patches, then a corrected one and a passing run.
		g = completionGuard{}
		g.observe("fs_patch", `{"path":"a.py","search":"x","replace":"y"}`, "TOOL ERROR: search text not found")
		g.observe("fs_patch", `{"path":"a.py","search":"x","replace":"y"}`, "TOOL ERROR: search text not found")
		g.observe("fs_patch", `{"path":"a.py","search":"z","replace":"y"}`, "patched a.py (1 hunk(s) applied, 9 bytes)")
		g.observe("exec", `{"command":"python3 a.py"}`, obsPass)
		if n := g.check("Done.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
	})

	t.Run("background jobs", func(t *testing.T) {
		// Started and still running: nothing has finished, so the code counts as not run.
		var g completionGuard
		writeA(&g)
		g.observe("bg_exec", `{"command":"python3 -m pytest"}`, `job_id=j1 label="" status=running elapsed=0s bytes=0`)
		g.observe("bg_poll", `{"job_id":"j1"}`, `job_id=j1 label="" status=running elapsed=5s bytes=0`)
		if n := g.check("Started the tests.", 5); !strings.Contains(n, "never been executed") {
			t.Fatalf("notice = %q", n)
		}
		// Exited non-zero after an edit: a failed run.
		g = completionGuard{}
		writeA(&g)
		g.observe("bg_poll", `{"job_id":"j1"}`, `job_id=j1 label="" status=exited(code=2) elapsed=9s bytes=120`)
		if n := g.check("Done.", 5); !strings.Contains(n, "failed") {
			t.Fatalf("notice = %q", n)
		}
		// Exited zero: a passing run.
		g = completionGuard{}
		writeA(&g)
		g.observe("bg_poll", `{"job_id":"j1"}`, `job_id=j1 label="" status=exited(code=0) elapsed=9s bytes=120`)
		if n := g.check("Done.", 5); n != "" {
			t.Fatalf("unexpected notice: %s", n)
		}
	})

	t.Run("reply admits open work", func(t *testing.T) {
		for _, text := range []string{
			"The tokenizer is written. Still to write: the parser and the evaluator.",
			"I wrote a stub; the diff algorithm is not yet implemented.",
			"The file is left in a failing state.",
			"The port doesn’t compile yet: Parser.java is missing.",
			"Remaining work: the hunk merging.",
		} {
			g := completionGuard{wrote: true}
			if n := g.check(text, 5); n == "" {
				t.Errorf("no notice for %q", text)
			}
		}
		for _, text := range []string{
			"Implemented the diff and verified it against the examples in the spec.",
			"There were no remaining failures after the fix.",
			"The TODO comment in the README was not part of the task, so I left it.",
			"The old parser doesn't work on empty input; I rewrote it and the tests pass.",
			"The import could not work before the fix; scoring an incomplete game raises IndexError as the tests expect.",
			"I did not run the held-out conformance suite.",
		} {
			g := completionGuard{wrote: true}
			if n := g.check(text, 5); n != "" {
				t.Errorf("unexpected notice for %q: %s", text, n)
			}
		}
		// A run that changed nothing is answering a question: its wording is not about its own work.
		var g completionGuard
		if n := g.check("POST /refund is not yet implemented; the other endpoints are.", 5); n != "" {
			t.Errorf("unexpected notice for a question: %s", n)
		}
	})

	t.Run("bounded, and needs two turns", func(t *testing.T) {
		var g completionGuard
		writeA(&g)
		g.observe("exec", `{"command":"python3 a.py"}`, obsFail)
		for _, left := range []int{0, 1} {
			if n := g.check("Done.", left); n != "" {
				t.Fatalf("nudged with %d turn(s) left: %s", left, n)
			}
		}
		if g.check("Done.", 9) == "" {
			t.Fatal("first nudge missing")
		}
		g.observe("fs_write", `{"path":"a.py","content":"y"}`, obsWroteA)
		if g.check("Done.", 8) == "" {
			t.Fatal("second nudge (different reason) missing")
		}
		g.observe("exec", `{"command":"python3 b.py"}`, obsFail)
		if n := g.check("Still to write: everything.", 7); n != "" {
			t.Fatalf("more than %d nudges in one run: %s", maxCompletionNudges, n)
		}
	})
}

// A reply without a tool call normally ends the run. With the guard on, a run whose last command
// failed after an edit is sent back once, told why, and ends when the model has dealt with it.
func TestExecutorCompletionGuard(t *testing.T) {
	ctx := context.Background()
	type outcome struct {
		res   *BranchResult
		calls int
		seen  []string
		st    *store.Store
		br    string
	}
	run := func(t *testing.T, guardOn bool, maxTurns int) outcome {
		st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
		if err != nil {
			t.Fatal(err)
		}
		t.Cleanup(func() { _ = st.Close() })
		setupAccount(t, st, "acc_cg")
		execs := 0
		tools := &funcToolRunner{fn: func(c ToolCall) (ToolOutput, error) {
			execs++
			out := "exit_code=0\n1 passed"
			if execs == 1 {
				// Long enough to be paged: the model sees a manifest, and the failure must
				// still be recognised from the output itself.
				out = "exit_code=1\nFAILED test_parse\n" + strings.Repeat("trace line\n", 2000)
			}
			return ToolOutput{NameHint: c.Name, Content: []byte(out), TrustTier: "trusted_repo"}, nil
		}}
		o := outcome{st: st}
		prov := &scriptedProvider{fn: func(_ int, req GenerateRequest) (*GenerateResponse, error) {
			o.calls++
			o.seen = append(o.seen, req.Frame.Layer2)
			switch o.calls {
			case 1, 3:
				return &GenerateResponse{
					ToolCall:  &ToolCallSpec{Name: "exec", ArgsJSON: `{"command":"sed -i s/a/b/ parser.py; python3 -m unittest"}`, EffectClass: taint.EffectWorkspaceWrite},
					StateHash: "exec" + string(rune('0'+o.calls)),
				}, nil
			default:
				return &GenerateResponse{Done: true, FinalSummary: "All done.", StateHash: "done" + string(rune('0'+o.calls))}, nil
			}
		}}
		ex := NewExecutor(st, prov, tools, compiler.WorkerProfile())
		ex.CompletionGuard = guardOn
		_, br, err := ex.StartRun(ctx, RunRequest{WorkspacePath: t.TempDir(), GoalSpec: "fix the parser", AccountIDs: []string{"acc_cg"}})
		if err != nil {
			t.Fatal(err)
		}
		o.br = br
		o.res, err = ex.ExecuteBranch(ctx, br, maxTurns)
		if err != nil {
			t.Fatal(err)
		}
		return o
	}

	t.Run("off: the first plain reply ends the run", func(t *testing.T) {
		o := run(t, false, 10)
		if o.res.Status != StatusCompleted || o.calls != 2 {
			t.Fatalf("status=%s model calls=%d, want completed after 2", o.res.Status, o.calls)
		}
	})

	t.Run("on: sent back once, then completes", func(t *testing.T) {
		o := run(t, true, 10)
		if o.res.Status != StatusCompleted || o.calls != 4 {
			t.Fatalf("status=%s model calls=%d, want completed after 4", o.res.Status, o.calls)
		}
		if !strings.Contains(o.seen[2], "NOT FINISHED") || !strings.Contains(o.seen[2], "python3 -m unittest") {
			t.Fatalf("the model was not told why it was sent back; L2=%q", o.seen[2])
		}
		if strings.Count(o.seen[3], "NOT FINISHED") != 1 {
			t.Fatalf("the notice must stay in the log exactly once; L2=%q", o.seen[3])
		}
		if o.res.FinalSummary != "All done." || o.res.TurnsExecuted != 4 {
			t.Fatalf("res=%+v", o.res)
		}
	})

	t.Run("the notice is part of the step's record, so a resumed branch still has it", func(t *testing.T) {
		// Three turns: exec (fails), plain reply (guard fires), exec. The budget ends there, and
		// the head step's ancestry must carry the notice for whoever resumes the branch.
		o := run(t, true, 4)
		steps, err := o.st.ListBranchSteps(ctx, o.br)
		if err != nil {
			t.Fatal(err)
		}
		found := false
		for _, s := range steps {
			raw, gErr := o.st.Blobs().Get(s.EmittedBlobHash)
			if gErr != nil {
				t.Fatal(gErr)
			}
			var em EmittedPayload
			if err := json.Unmarshal(raw, &em); err != nil {
				t.Fatal(err)
			}
			for _, le := range em.ResultingLogEntries {
				if le.Action == "completion_guard" && strings.Contains(le.Observation, "NOT FINISHED") {
					found = true
				}
			}
		}
		if !found {
			t.Fatal("no step's emitted log entries hold the guard notice")
		}
	})

	t.Run("out of turns after a nudge: the earlier summary is still reported", func(t *testing.T) {
		o := run(t, true, 3) // exec, reply (guard: 1 turn left is not enough, so no nudge)
		if o.res.Status != StatusCompleted || o.calls != 2 {
			t.Fatalf("with one turn left the reply must end the run: status=%s calls=%d", o.res.Status, o.calls)
		}
		o = run(t, true, 4) // exec, reply (nudge), exec, reply
		if o.res.FinalSummary != "All done." {
			t.Fatalf("FinalSummary = %q", o.res.FinalSummary)
		}
	})
}
