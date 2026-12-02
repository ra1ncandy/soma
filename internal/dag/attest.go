package dag

import (
	"context"
	"encoding/json"
	"fmt"
	"regexp"
	"sort"
	"strconv"
	"strings"

	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/workspace"
)

// Attestation is what a run's own record shows about whether its result was checked. The model
// has no say in it: it is computed from the action journal, the workspace checkpoints and the
// contract runs. It answers the question a final summary cannot be trusted to answer about
// itself: after the last change, did anything run, and what did it say?
//
// It reports facts, not a verdict on correctness. "checked" means a recognised test or build
// command exited 0 after the last change, not that the task is solved.
type Attestation struct {
	// Status is one of the Attest* constants.
	Status string `json:"status"`
	// Summary is one sentence stating the fact behind Status.
	Summary string `json:"summary"`
	// Changed lists files the run changed (capped; ChangedCount is the full number).
	Changed      []string `json:"changed,omitempty"`
	ChangedCount int      `json:"changed_count"`
	// Check is the command the status rests on, when there is one.
	Check *AttestCheck `json:"check,omitempty"`
	// RunsAfterChange counts commands executed after the last known change.
	RunsAfterChange int `json:"runs_after_change"`
}

// AttestCheck is one executed command.
type AttestCheck struct {
	// Command is the whole command as it was run.
	Command  string `json:"command"`
	ExitCode int    `json:"exit_code"`
	// Recognised: the command is a test runner, compiler or syntax check soma knows by name.
	Recognised bool `json:"recognised"`
	// FailedBefore / PassedBefore: the same command also ran before the run's first change.
	// Failing before and passing after is the strongest evidence a journal can hold.
	FailedBefore bool `json:"failed_before,omitempty"`
	PassedBefore bool `json:"passed_before,omitempty"`
	// ExitMasked: the check's own exit status never reached soma, because the command piped it
	// (`pytest | tail`) or ran something else after it (`pytest; ls`). The exit code recorded is
	// then the last command's, and says nothing about the check.
	ExitMasked bool `json:"exit_masked,omitempty"`
}

const (
	// AttestVerified: an external contract oracle passed.
	AttestVerified = "verified"
	// AttestChecked: a recognised test or build command exited 0 after the last change.
	AttestChecked = "checked"
	// AttestRan: commands exited 0 after the last change, none recognised as a test or build.
	AttestRan = "ran"
	// AttestUnchecked: files changed and nothing ran afterwards.
	AttestUnchecked = "unchecked"
	// AttestFailing: the deciding command, or an external oracle, failed.
	AttestFailing = "failing"
	// AttestNoChanges: the run changed no files; there is nothing to check.
	AttestNoChanges = "no_changes"
)

const attestMaxPaths = 5

// recognisedCheck matches commands whose exit status says something about the code: test
// runners, compilers, type checkers and syntax checks. Anything else (a script the model wrote,
// a demo run, ls) still counts as "ran", never as "checked". The name must be in command position
// (start of the line or after ; && || | and the like), so `echo go test` is not a check.
var recognisedCheck = regexp.MustCompile(`(?i)(?:^|[;&|(\n])\s*(?:(?:\w+=\S+|time|env|nice|timeout\s+\S+)\s+)*(?:` +
	`go\s+(?:test|vet|build)\b|` +
	`(?:python3?|py)\s+-m\s+(?:pytest|unittest|py_compile|compileall|mypy)\b|pytest\b|tox\b|mypy\b|ruff\s+check\b|` +
	`(?:npm|pnpm|yarn|bun)\s+(?:run\s+)?(?:test|build|lint|typecheck)\b|node\s+--test\b|jest\b|vitest\b|mocha\b|tsc\b|` +
	`cargo\s+(?:test|build|check|clippy)\b|` +
	`(?:mvn|\./mvnw)\s+[^|;&\n]*\b(?:test|verify|package|compile)\b|(?:gradle|\./gradlew)\s+[^|;&\n]*\b(?:test|check|build)\b|javac\b|` +
	`make\s+(?:[\w.-]+\s+)*(?:test|check|build|all)\b|ctest\b|cmake\s+--build\b|(?:gcc|g\+\+|clang|clang\+\+|cc)\s|` +
	`dotnet\s+(?:test|build)\b|rspec\b|phpunit\b|(?:mix|rake)\s+test\b|swift\s+(?:test|build)\b|zig\s+(?:test|build)\b|` +
	`(?:ba)?sh\s+-n\b|shellcheck\b` +
	`)`)

var exitCodePrefix = regexp.MustCompile(`^exit_code=(-?\d+)`)

type attestRun struct {
	idx        int
	turn       int
	command    string
	exit       int
	recognised bool
	// masked: a recognised check whose exit status the rest of the command hides.
	masked bool
}

// checkIn finds a recognised check in a shell command and reports whether its exit status is
// what the whole command exits with. It is when nothing follows the check but && chains: a pipe,
// a ; or newline with more commands, or || after it all replace the check's status with
// something else's. In recorded runs models write `python3 -m unittest ... 2>&1 | tail -4; ls`
// as a matter of habit, and such a command exits 0 whether or not the tests passed.
func checkIn(command string) (recognised, masked bool) {
	loc := recognisedCheck.FindStringIndex(command)
	if loc == nil {
		return false, false
	}
	rest := strings.TrimSpace(command[loc[1]:])
	if i := strings.IndexAny(rest, "|;\n"); i >= 0 {
		return true, true
	}
	return true, false
}

// journalFacts is what the journal alone shows: which files known write tools changed, when the
// last such change was, and every command that executed with its exit code.
type journalFacts struct {
	changed    map[string]bool
	firstWrite int // index of the first change, -1 when none
	lastWrite  int // index of the last change, -1 when none
	runs       []attestRun
}

func readJournal(actions []store.ActionJournalEntry) journalFacts {
	f := journalFacts{changed: map[string]bool{}, firstWrite: -1, lastWrite: -1}
	wrote := func(idx int, path string) {
		if f.firstWrite < 0 {
			f.firstWrite = idx
		}
		f.lastWrite = idx
		if path != "" {
			f.changed[strings.TrimPrefix(path, "./")] = true
		}
	}
	for i, a := range actions {
		if a.Status != "recorded" && a.Status != "committed" && a.Status != "reconciled" {
			continue
		}
		obs := strings.TrimSpace(a.ResultSummary)
		toolFailed := a.ErrorText != "" || strings.HasPrefix(obs, "TOOL ERROR:") || strings.HasPrefix(obs, "POLICY DENY:")
		var args struct {
			Path    string `json:"path"`
			Command string `json:"command"`
			Code    string `json:"code"`
		}
		_ = json.Unmarshal([]byte(a.ArgsJSON), &args)
		switch a.ToolName {
		case "fs_write", "fs_patch":
			if !toolFailed {
				wrote(i, args.Path)
			}
		case "delegate_task":
			// Children's file changes are merged into this workspace when they finish.
			if !toolFailed {
				wrote(i, "")
			}
		case "exec", "execute_code":
			m := exitCodePrefix.FindStringSubmatch(obs)
			if toolFailed || m == nil {
				continue
			}
			exit, _ := strconv.Atoi(m[1])
			cmd := args.Command
			if a.ToolName == "execute_code" {
				cmd = "execute_code script"
			}
			if path, pure := pureCodeWrite(args.Command); path != "" {
				if exit == 0 {
					wrote(i, path)
				}
				if pure {
					continue // only wrote a file: an edit, not a run of anything
				}
			}
			if exit == 127 {
				continue // the program is not installed here: nothing was checked either way
			}
			recognised, masked := checkIn(cmd)
			f.runs = append(f.runs, attestRun{idx: i, turn: a.TurnIndex, command: cmd, exit: exit, recognised: recognised, masked: masked})
		case "bg_poll":
			m := bgExited.FindStringSubmatch(obs)
			if m == nil || m[1] == "127" {
				continue
			}
			exit, _ := strconv.Atoi(m[1])
			f.runs = append(f.runs, attestRun{idx: i, turn: a.TurnIndex, command: "background job", exit: exit})
		}
	}
	return f
}

// attestJournal derives an Attestation from journal facts. lateChanges are code files that the
// workspace checkpoints show changed after the turn of the last command (changes no write tool
// reported, such as a later shell edit); extraChanged are further changed files the checkpoints
// know of.
func attestJournal(f journalFacts, extraChanged, lateChanges []string) Attestation {
	changed := map[string]bool{}
	for p := range f.changed {
		changed[p] = true
	}
	for _, p := range extraChanged {
		changed[p] = true
	}
	paths := make([]string, 0, len(changed))
	for p := range changed {
		paths = append(paths, p)
	}
	sort.Strings(paths)
	att := Attestation{ChangedCount: len(paths)}
	if len(paths) > attestMaxPaths {
		att.Changed = paths[:attestMaxPaths]
	} else {
		att.Changed = paths
	}
	if len(paths) == 0 && f.lastWrite < 0 {
		att.Status = AttestNoChanges
		att.Summary = "The run changed no files."
		return att
	}

	var after []attestRun
	for _, r := range f.runs {
		if r.idx > f.lastWrite {
			after = append(after, r)
		}
	}
	att.RunsAfterChange = len(after)
	if len(lateChanges) > 0 {
		att.Status = AttestUnchecked
		att.Summary = fmt.Sprintf("%s changed after the last command ran, so nothing has run against the final files.", describePaths(lateChanges))
		return att
	}
	if len(after) == 0 {
		att.Status = AttestUnchecked
		att.Summary = fmt.Sprintf("%s changed and nothing was run afterwards.", describePaths(paths))
		return att
	}

	// The deciding command is the last recognised one, when there is one: a trailing probe that
	// exits non-zero by design (grep finding nothing) must not outvote the test run before it.
	decide, maskedCheck := -1, -1
	for i := len(after) - 1; i >= 0; i-- {
		if after[i].recognised && !after[i].masked {
			decide = i
			break
		}
		if after[i].recognised && maskedCheck < 0 {
			maskedCheck = i
		}
	}
	if decide < 0 && maskedCheck >= 0 {
		// A test or build did run, but its result never reached soma. Say exactly that.
		m := after[maskedCheck]
		att.Check = &AttestCheck{Command: capCommand(m.command), ExitCode: m.exit, Recognised: true, ExitMasked: true}
		att.Status = AttestRan
		att.Summary = fmt.Sprintf("`%s` ran after the last change, but a pipe or a following command hid its exit status, so the record does not show whether it passed.", firstLine(m.command, 120))
		return att
	}
	if decide < 0 {
		last := after[len(after)-1]
		passed := 0
		for _, r := range after {
			if r.exit == 0 {
				passed++
			}
		}
		att.Check = &AttestCheck{Command: capCommand(last.command), ExitCode: last.exit}
		shown := firstLine(last.command, 120)
		if passed == 0 {
			att.Status = AttestFailing
			att.Summary = fmt.Sprintf("Every command run after the last change failed; the last was `%s` (exit %d).", shown, last.exit)
			return att
		}
		att.Status = AttestRan
		att.Summary = fmt.Sprintf("%s after the last change, none of them a recognised test or build; the last was `%s` (exit %d).",
			plural(passed, "command exited 0", "commands exited 0"), shown, last.exit)
		return att
	}

	d := after[decide]
	check := &AttestCheck{Command: capCommand(d.command), ExitCode: d.exit, Recognised: true}
	shown := firstLine(d.command, 120)
	key := strings.Join(strings.Fields(d.command), " ")
	for _, r := range f.runs {
		if r.idx >= f.firstWrite {
			break
		}
		if strings.Join(strings.Fields(r.command), " ") == key {
			check.FailedBefore = r.exit != 0
			check.PassedBefore = r.exit == 0
		}
	}
	att.Check = check
	if d.exit != 0 {
		att.Status = AttestFailing
		att.Summary = fmt.Sprintf("`%s` exited %d after the last change.", shown, d.exit)
		return att
	}
	att.Status = AttestChecked
	att.Summary = fmt.Sprintf("`%s` exited 0 after the last change", shown)
	switch {
	case check.FailedBefore:
		att.Summary += "; it failed before the change."
	case check.PassedBefore:
		att.Summary += "; it also passed before the change, so it may not exercise what changed."
	default:
		att.Summary += "."
	}
	return att
}

// capCommand keeps a command whole (it may be run again as a replay task's check) up to a size
// no real check command reaches.
func capCommand(c string) string {
	c = strings.TrimSpace(c)
	if len(c) > 4000 {
		return c[:4000]
	}
	return c
}

func describePaths(paths []string) string {
	shown := paths
	if len(shown) > attestMaxPaths {
		shown = shown[:attestMaxPaths]
	}
	s := plural(len(paths), "file", "files")
	if len(shown) > 0 {
		s += " (" + strings.Join(shown, ", ")
		if len(paths) > len(shown) {
			s += ", …"
		}
		s += ")"
	}
	return s
}

func plural(n int, one, many string) string {
	if n == 1 {
		return "1 " + one
	}
	return fmt.Sprintf("%d %s", n, many)
}

// Attest computes branchID's Attestation from the store.
func Attest(ctx context.Context, st *store.Store, branchID string) (Attestation, error) {
	br, err := st.GetBranch(ctx, branchID)
	if err != nil {
		return Attestation{}, err
	}
	actions, err := st.ListBranchActions(ctx, branchID)
	if err != nil {
		return Attestation{}, err
	}
	facts := readJournal(actions)

	// Checkpoints see changes no write tool reported (a shell command editing files).
	var extraChanged, lateChanges []string
	if latest, lErr := st.LatestCheckpoint(ctx, branchID); lErr == nil {
		final, fErr := workspace.LoadCheckpoint(st.Blobs(), latest.ManifestHash)
		if start, sErr := st.GetCheckpoint(ctx, branchID, ""); sErr == nil && fErr == nil {
			if base, bErr := workspace.LoadCheckpoint(st.Blobs(), start.ManifestHash); bErr == nil {
				extraChanged = workspace.ChangedPaths(base, final)
			}
		}
		if n := len(facts.runs); n > 0 && fErr == nil {
			lastRun := facts.runs[n-1]
			if lastRun.idx > facts.lastWrite {
				if stepID := stepAtTurn(ctx, st, branchID, lastRun.turn); stepID != "" {
					if cp, cErr := st.GetCheckpoint(ctx, branchID, stepID); cErr == nil && cp.ManifestHash != latest.ManifestHash {
						if atRun, aErr := workspace.LoadCheckpoint(st.Blobs(), cp.ManifestHash); aErr == nil {
							for _, p := range workspace.ChangedPaths(atRun, final) {
								if isCodeFile(p) {
									lateChanges = append(lateChanges, p)
								}
							}
						}
					}
				}
			}
		}
	}
	att := attestJournal(facts, extraChanged, lateChanges)

	// An external oracle outranks anything the run did to check itself.
	contracts, cErr := st.ListRunContracts(ctx, br.RunID)
	cruns, rErr := st.ListBranchContractRuns(ctx, branchID)
	if cErr == nil && rErr == nil && len(contracts) > 0 && len(cruns) > 0 {
		latestByContract := map[string]store.ContractRun{}
		for _, r := range cruns {
			if prev, ok := latestByContract[r.ContractID]; !ok || r.CreatedAt >= prev.CreatedAt {
				latestByContract[r.ContractID] = r
			}
		}
		required, passed, failed := 0, 0, 0
		for _, c := range contracts {
			if !c.Required {
				continue
			}
			required++
			if r, ok := latestByContract[c.ID]; ok {
				if r.Passed {
					passed++
				} else {
					failed++
				}
			}
		}
		switch {
		case failed > 0:
			att.Status = AttestFailing
			att.Summary = fmt.Sprintf("%s failed.", plural(failed, "external oracle", "external oracles"))
		case required > 0 && passed == required:
			att.Status = AttestVerified
			att.Summary = fmt.Sprintf("%s passed.", plural(passed, "external oracle", "external oracles"))
		}
	}
	return att, nil
}

// stepAtTurn finds the step a branch recorded for a turn index ("" when there is none).
func stepAtTurn(ctx context.Context, st *store.Store, branchID string, turn int) string {
	steps, err := st.ListBranchSteps(ctx, branchID)
	if err != nil {
		return ""
	}
	id := ""
	for _, s := range steps {
		if s.TurnIndex == turn {
			id = s.ID
		}
	}
	return id
}

// Line renders the attestation for a terminal or a chat reply. It is empty when the run changed
// nothing, so answers to plain questions carry no footer.
func (a Attestation) Line() string {
	if a.Status == "" || a.Status == AttestNoChanges {
		return ""
	}
	return "verification: " + a.Status + " — " + a.Summary
}

// AttestedDetail is the detail_json of an "attested" outcome: the attestation and the step the
// branch had reached when it was made.
type AttestedDetail struct {
	StepID string `json:"step_id"`
	Attestation
}

// attestAndRecord computes the branch's attestation at completion and stores it as an outcome
// (RFC-0003 §4.1), so every surface shows the same record and later phases can use it. A run
// that changed nothing is not recorded. It never fails the run.
func (e *Executor) attestAndRecord(ctx context.Context, runID, branchID, stepID string) *Attestation {
	att, err := Attest(ctx, e.Store, branchID)
	if err != nil {
		return nil
	}
	if att.Status != AttestNoChanges {
		detail, _ := json.Marshal(AttestedDetail{StepID: stepID, Attestation: att})
		_ = e.Store.RecordOutcome(context.WithoutCancel(ctx), store.RunOutcome{
			RunID:      runID,
			BranchID:   branchID,
			Signal:     store.OutcomeAttested,
			Source:     store.OutcomeSourceKernel,
			DetailJSON: string(detail),
		})
	}
	return &att
}
