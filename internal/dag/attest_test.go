package dag

import (
	"context"
	"encoding/json"
	"fmt"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/vmem"
)

func act(tool string, args map[string]any, result string) store.ActionJournalEntry {
	raw, _ := json.Marshal(args)
	return store.ActionJournalEntry{ToolName: tool, ArgsJSON: string(raw), Status: "recorded", ResultSummary: result}
}

func execAct(cmd string, exit string) store.ActionJournalEntry {
	return act("exec", map[string]any{"command": cmd}, "exit_code="+exit+"\noutput")
}

func writeAct(path string) store.ActionJournalEntry {
	return act("fs_patch", map[string]any{"path": path}, "patched "+path)
}

func TestAttestJournal(t *testing.T) {
	cases := []struct {
		name        string
		actions     []store.ActionJournalEntry
		extra, late []string
		status      string
		inSummary   string
		failedPrior bool
		passedPrior bool
	}{
		{
			name:    "a question changes nothing",
			actions: []store.ActionJournalEntry{act("fs_read", map[string]any{"path": "a.go"}, "package a"), execAct("ls", "0")},
			status:  AttestNoChanges,
		},
		{
			name:      "edit with nothing run afterwards",
			actions:   []store.ActionJournalEntry{execAct("go test ./...", "0"), writeAct("a.go")},
			status:    AttestUnchecked,
			inSummary: "a.go",
		},
		{
			name:        "test fails before the change and passes after",
			actions:     []store.ActionJournalEntry{execAct("go test ./...", "1"), writeAct("a.go"), execAct("go  test ./...", "0")},
			status:      AttestChecked,
			inSummary:   "it failed before the change",
			failedPrior: true,
		},
		{
			name:        "test passed before the change too",
			actions:     []store.ActionJournalEntry{execAct("pytest -q", "0"), writeAct("a.py"), execAct("pytest -q", "0")},
			status:      AttestChecked,
			inSummary:   "may not exercise",
			passedPrior: true,
		},
		{
			name:      "test fails after the change",
			actions:   []store.ActionJournalEntry{writeAct("a.go"), execAct("go test ./...", "2")},
			status:    AttestFailing,
			inSummary: "exited 2",
		},
		{
			name:      "a trailing probe that exits non-zero does not outvote the test",
			actions:   []store.ActionJournalEntry{writeAct("a.go"), execAct("go test ./...", "0"), execAct("grep -r TODO .", "1")},
			status:    AttestChecked,
			inSummary: "go test",
		},
		{
			name:      "only an unrecognised script ran",
			actions:   []store.ActionJournalEntry{writeAct("demo.py"), execAct("python3 demo.py", "0")},
			status:    AttestRan,
			inSummary: "none of them a recognised test",
		},
		{
			name:      "every unrecognised command failed",
			actions:   []store.ActionJournalEntry{writeAct("demo.py"), execAct("python3 demo.py", "1")},
			status:    AttestFailing,
			inSummary: "Every command",
		},
		{
			name:      "an edit after the passing test resets it",
			actions:   []store.ActionJournalEntry{writeAct("a.go"), execAct("go test ./...", "0"), writeAct("b.go")},
			status:    AttestUnchecked,
			inSummary: "nothing was run afterwards",
		},
		{
			name: "a heredoc that only writes a file is an edit, not a run",
			actions: []store.ActionJournalEntry{
				execAct("cat > solve.py <<'EOF'\nprint(1)\nEOF", "0"),
			},
			status:    AttestUnchecked,
			inSummary: "solve.py",
		},
		{
			name:    "a missing program checks nothing",
			actions: []store.ActionJournalEntry{writeAct("a.py"), execAct("pytest -q", "127")},
			status:  AttestUnchecked,
		},
		{
			name:      "a failed write is not a change",
			actions:   []store.ActionJournalEntry{act("fs_patch", map[string]any{"path": "a.go"}, "TOOL ERROR: no match"), execAct("go test ./...", "0")},
			status:    AttestNoChanges,
			inSummary: "no files",
		},
		{
			name:      "the checkpoints show a file changed after the last command",
			actions:   []store.ActionJournalEntry{writeAct("a.go"), execAct("go test ./...", "0")},
			late:      []string{"b.go"},
			status:    AttestUnchecked,
			inSummary: "changed after the last command ran",
		},
		{
			name:      "a piped test hides its exit status",
			actions:   []store.ActionJournalEntry{writeAct("a.py"), execAct("python3 -m unittest tests/test_a.py 2>&1 | tail -4", "0")},
			status:    AttestRan,
			inSummary: "hid its exit status",
		},
		{
			name:      "a command after the test hides its exit status",
			actions:   []store.ActionJournalEntry{writeAct("a.go"), execAct("go test ./...; ls -la", "0")},
			status:    AttestRan,
			inSummary: "hid its exit status",
		},
		{
			name:      "an unmasked test outranks a later masked one",
			actions:   []store.ActionJournalEntry{writeAct("a.go"), execAct("cd pkg && go test ./... && echo ok", "0"), execAct("go test ./... | tail -3", "0")},
			status:    AttestChecked,
			inSummary: "cd pkg && go test",
		},
		{
			name:      "changes only the checkpoints know of still need a run",
			actions:   []store.ActionJournalEntry{execAct("sed -i s/a/b/ notes.txt && make test", "0")},
			extra:     []string{"notes.txt"},
			status:    AttestChecked,
			inSummary: "make test",
		},
	}
	for _, tc := range cases {
		t.Run(tc.name, func(t *testing.T) {
			att := attestJournal(readJournal(tc.actions), tc.extra, tc.late)
			if att.Status != tc.status {
				t.Fatalf("status %q, want %q (%s)", att.Status, tc.status, att.Summary)
			}
			if tc.inSummary != "" && !strings.Contains(att.Summary, tc.inSummary) {
				t.Fatalf("summary %q does not mention %q", att.Summary, tc.inSummary)
			}
			if att.Check != nil && (att.Check.FailedBefore != tc.failedPrior || att.Check.PassedBefore != tc.passedPrior) {
				t.Fatalf("before-the-change flags = failed %v passed %v, want %v %v", att.Check.FailedBefore, att.Check.PassedBefore, tc.failedPrior, tc.passedPrior)
			}
			if tc.status == AttestNoChanges && att.Line() != "" {
				t.Fatalf("a run that changed nothing must print no footer, got %q", att.Line())
			}
			if tc.status != AttestNoChanges && !strings.HasPrefix(att.Line(), "verification: "+tc.status) {
				t.Fatalf("Line() = %q", att.Line())
			}
		})
	}
}

func TestRecognisedCheck(t *testing.T) {
	yes := []string{
		"go test ./...", "cd pkg && go vet ./...", "python3 -m unittest discover -s tests", "pytest -q tests/",
		"npm test", "npm run build", "cargo test --all", "make test", "make -j4 all", "mvn -q test", "./gradlew check",
		"tsc --noEmit", "gcc -Wall main.c -o main", "bash -n deploy.sh", "python -m py_compile a.py",
	}
	no := []string{"ls -la", "python3 demo.py", "cat go.mod", "git status", "echo go test", "./run.sh", "grep -r pytest ."}
	for _, c := range yes {
		if !recognisedCheck.MatchString(c) {
			t.Errorf("%q should be recognised as a check", c)
		}
	}
	for _, c := range no {
		if recognisedCheck.MatchString(c) {
			t.Errorf("%q should not be recognised as a check", c)
		}
	}
}

// A real run: the attestation comes from the journal and checkpoints, lands on the result and is
// recorded as an outcome tied to the completing step.
func TestCompletedRunCarriesAndRecordsItsAttestation(t *testing.T) {
	ctx := context.Background()
	project := t.TempDir()
	if err := os.WriteFile(filepath.Join(project, "keep.txt"), []byte("original\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(filepath.Join(project, ".soma"))
	if err != nil {
		t.Fatalf("store.Open: %v", err)
	}
	defer func() { _ = st.Close() }()
	setupAccount(t, st, "acc_att")

	run := func(calls []ToolCallSpec) (*BranchResult, string) {
		t.Helper()
		prov := &scriptedProvider{fn: func(turn int, _ GenerateRequest) (*GenerateResponse, error) {
			if turn <= len(calls) {
				c := calls[turn-1]
				return &GenerateResponse{ToolCall: &c, StateHash: fmt.Sprintf("t%d", turn)}, nil
			}
			return &GenerateResponse{Done: true, FinalSummary: "All done and fully tested.", StateHash: "done"}, nil
		}}
		ex := NewExecutor(st, prov, NewUnsandboxedToolRunner(vmem.NewManager(st)), compiler.WorkerProfile())
		_, brID, err := ex.StartRun(ctx, RunRequest{WorkspacePath: project, GoalSpec: "edit", AccountIDs: []string{"acc_att"}, WorkspaceStrategy: "copy_snapshot"})
		if err != nil {
			t.Fatal(err)
		}
		res, err := ex.ExecuteBranch(ctx, brID, 10)
		if err != nil || res.Status != StatusCompleted {
			t.Fatalf("run: %+v %v", res, err)
		}
		return res, brID
	}

	// The model claims it tested; the record says nothing ran after the edit.
	res, brID := run([]ToolCallSpec{{Name: "fs_write", ArgsJSON: `{"path":"calc.go","content":"package calc\n"}`}})
	if res.Attestation == nil || res.Attestation.Status != AttestUnchecked {
		t.Fatalf("attestation = %+v, want unchecked", res.Attestation)
	}
	if len(res.Attestation.Changed) != 1 || res.Attestation.Changed[0] != "calc.go" {
		t.Fatalf("changed = %v, want [calc.go]", res.Attestation.Changed)
	}
	outs, err := st.ListOutcomes(ctx, brID)
	if err != nil || len(outs) != 1 || outs[0].Signal != store.OutcomeAttested || outs[0].Source != store.OutcomeSourceKernel {
		t.Fatalf("outcomes = %+v err=%v", outs, err)
	}
	var d AttestedDetail
	if err := json.Unmarshal([]byte(outs[0].DetailJSON), &d); err != nil || d.StepID != res.HeadStepID || d.Status != AttestUnchecked {
		t.Fatalf("recorded detail %s (err=%v) does not match step %s", outs[0].DetailJSON, err, res.HeadStepID)
	}

	// An edit followed by a command that is not a known test: "ran", never "checked".
	res, _ = run([]ToolCallSpec{
		{Name: "fs_write", ArgsJSON: `{"path":"calc.go","content":"package calc\n\nconst X = 1\n"}`},
		{Name: "exec", ArgsJSON: `{"command":"echo looks fine"}`},
	})
	if res.Attestation == nil || res.Attestation.Status != AttestRan || res.Attestation.RunsAfterChange != 1 {
		t.Fatalf("attestation = %+v, want ran with one command", res.Attestation)
	}

	// A run that only reads leaves no footer and no outcome.
	res, brID = run([]ToolCallSpec{{Name: "fs_read", ArgsJSON: `{"path":"keep.txt"}`}})
	if res.Attestation == nil || res.Attestation.Status != AttestNoChanges || res.Attestation.Line() != "" {
		t.Fatalf("attestation = %+v, want no_changes", res.Attestation)
	}
	if outs, _ := st.ListOutcomes(ctx, brID); len(outs) != 0 {
		t.Fatalf("a run that changed nothing recorded outcomes: %+v", outs)
	}
}
