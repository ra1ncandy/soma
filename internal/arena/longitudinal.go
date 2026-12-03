package arena

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"sort"
	"strings"
	"time"

	"github.com/ra1ncandy/soma/internal/memory"
	"github.com/ra1ncandy/soma/internal/store"
)

// The longitudinal tier measures what the other tiers cannot see: whether soma does later
// tasks in a repository better for having done earlier ones there (RFC-0003 §8, phase P3).
//
// A sequence is an ordered list of different tasks in one small repository:
//
//	<root>/<sequence-id>/
//	  sequence.json        id, description and the step directories in order
//	  steps/<nn-name>/     an ordinary pack task (see packs.go), plus
//	    case.md            the note an operator would save once that step was solved and checked
//
// Every step starts from its own fixed tree (the repository after the reference solutions of
// the steps before it), never from what the agent produced earlier. So the arms of a run differ
// in one thing only, what soma's store holds when a step starts:
//
//	off   an empty store: each step is done as if it were the first
//	kept  the store soma itself left behind after the earlier steps of the sequence
//	case  an empty store plus the case notes of the earlier steps, added as operator memory
//
// Step 1 is the same in every arm (nothing has happened yet), so differences between arms on
// step 1 show the run's noise.

// Arms of a longitudinal run.
const (
	ArmOff  = "off"
	ArmKept = "kept"
	ArmCase = "case"
)

// Sequence is an ordered list of tasks in one repository.
type Sequence struct {
	ID          string
	Description string
	Dir         string
	Steps       []SequenceStep
}

// SequenceStep is one task of a sequence and the note saved once it is solved.
type SequenceStep struct {
	Task Task
	// Case is case.md: verified facts about the repository learned in this step.
	Case string
}

type sequenceFile struct {
	ID          string   `json:"id"`
	Description string   `json:"description"`
	Steps       []string `json:"steps"`
}

// maxCaseNote bounds a case note: it is a note, not a copy of the solution.
const maxCaseNote = 800

// LoadSequences loads every sequence under root (a directory holding sequence.json), by id.
func LoadSequences(root string) ([]Sequence, error) {
	entries, err := os.ReadDir(root)
	if err != nil {
		return nil, fmt.Errorf("sequences: %w", err)
	}
	var out []Sequence
	seenTask := map[string]string{}
	for _, e := range entries {
		dir := filepath.Join(root, e.Name())
		raw, err := os.ReadFile(filepath.Join(dir, "sequence.json"))
		if errors.Is(err, os.ErrNotExist) {
			continue
		}
		if err != nil {
			return nil, err
		}
		var sf sequenceFile
		if err := json.Unmarshal(raw, &sf); err != nil {
			return nil, fmt.Errorf("%s/sequence.json: %w", dir, err)
		}
		if sf.ID == "" {
			sf.ID = e.Name()
		}
		if len(sf.Steps) < 2 {
			return nil, fmt.Errorf("%s: a sequence needs at least two steps", dir)
		}
		abs, err := filepath.Abs(dir)
		if err != nil {
			return nil, err
		}
		seq := Sequence{ID: sf.ID, Description: sf.Description, Dir: abs}
		for _, name := range sf.Steps {
			stepDir := filepath.Join(abs, "steps", name)
			t, err := loadPackTask(stepDir)
			if err != nil {
				return nil, fmt.Errorf("%s: %w", stepDir, err)
			}
			t.Tier, t.Category = "longitudinal", "longitudinal"
			if other, dup := seenTask[t.ID]; dup {
				return nil, fmt.Errorf("task id %q is used by both %s and %s", t.ID, other, stepDir)
			}
			seenTask[t.ID] = stepDir
			note, err := os.ReadFile(filepath.Join(stepDir, "case.md"))
			if err != nil {
				return nil, fmt.Errorf("%s: case.md: %w", stepDir, err)
			}
			text := strings.Join(strings.Fields(string(note)), " ")
			switch {
			case text == "":
				return nil, fmt.Errorf("%s: case.md is empty", stepDir)
			case len(text) > maxCaseNote:
				return nil, fmt.Errorf("%s: case.md is %d characters; keep it under %d", stepDir, len(text), maxCaseNote)
			}
			seq.Steps = append(seq.Steps, SequenceStep{Task: t, Case: text})
		}
		out = append(out, seq)
	}
	if len(out) == 0 {
		return nil, fmt.Errorf("sequences: no sequence.json under %s", root)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out, nil
}

// SequenceTasks lists the tasks of the given sequences, for validation.
func SequenceTasks(seqs []Sequence) []Task {
	var out []Task
	for _, s := range seqs {
		for _, st := range s.Steps {
			out = append(out, st.Task)
		}
	}
	return out
}

// LongResult is one attempt of one step in one arm.
type LongResult struct {
	Result
	Sequence string `json:"sequence"`
	// Step is the task's position in its sequence, from 1.
	Step int    `json:"step"`
	Arm  string `json:"arm"`
	// MemoriesAvailable is how many active memories the store held when the step started;
	// MemoriesInPrompt is how many of them soma placed in the run's prompt. -1: not read.
	MemoriesAvailable int `json:"memories_available"`
	MemoriesInPrompt  int `json:"memories_in_prompt"`
}

func (r LongResult) key() string {
	return fmt.Sprintf("%s|%d|%s|%d", r.Sequence, r.Step, r.Arm, r.Repeat)
}

// LongitudinalRunner runs sequences for soma in several arms.
type LongitudinalRunner struct {
	Proxy  *Proxy
	Config RunConfig
	// Soma is the soma under test. Its binary also saves the case notes.
	Soma SomaContestant
	// Agent and AddMemory replace Soma in tests; both are nil in a real run.
	Agent     Contestant
	AddMemory func(ctx context.Context, ws, kind, note string) error
	Sequences []Sequence
	Arms      []string
	Repeats   int
	// CaseKind is the memory kind case notes are added as: "fact" (matched to each goal by the
	// relevance gate, as a note from real use would be) or "rule" (always in the prompt).
	CaseKind string
	Log      func(string)
	KeepDir  string
	OnResult func(LongResult)
	// Done holds results of an interrupted run being resumed.
	Done []LongResult
}

// ValidArm reports whether name is an arm this runner knows.
func ValidArm(name string) bool { return name == ArmOff || name == ArmKept || name == ArmCase }

// Run makes every attempt, one at a time, and stops early when the spend cap is reached.
//
// A sequence in the kept arm is one unit: its steps share a store, so a resumed run makes the
// whole sequence again unless every step of it was recorded.
func (r *LongitudinalRunner) Run(ctx context.Context) ([]LongResult, error) {
	repeats := r.Repeats
	if repeats <= 0 {
		repeats = 1
	}
	kind := r.CaseKind
	if kind == "" {
		kind = "fact"
	}
	done := map[string]LongResult{}
	for _, d := range r.Done {
		done[d.key()] = d
	}
	inner := &Runner{Proxy: r.Proxy, Config: r.Config, Log: r.Log, KeepDir: r.KeepDir}
	var results []LongResult
	for rep := 1; rep <= repeats; rep++ {
		for _, seq := range r.Sequences {
			// Rotate the arm order so no arm always runs first (or at the same time of day).
			arms := append([]string(nil), r.Arms...)
			for i := 0; i < (rep-1)%len(arms); i++ {
				arms = append(arms[1:], arms[0])
			}
			for _, arm := range arms {
				if prior, ok := sequenceDone(done, seq, arm, rep); ok {
					results = append(results, prior...)
					continue
				}
				got, err := r.runSequence(ctx, inner, seq, arm, kind, rep)
				results = append(results, got...)
				if err != nil {
					return results, err
				}
				if r.Proxy.CapReached() {
					return results, errors.New("spend cap reached")
				}
				if ctx.Err() != nil {
					return results, ctx.Err()
				}
			}
		}
	}
	return results, nil
}

func sequenceDone(done map[string]LongResult, seq Sequence, arm string, rep int) ([]LongResult, bool) {
	var out []LongResult
	for i := range seq.Steps {
		d, ok := done[LongResult{Sequence: seq.ID, Step: i + 1, Arm: arm, Result: Result{Repeat: rep}}.key()]
		if !ok {
			return nil, false
		}
		out = append(out, d)
	}
	return out, true
}

// runSequence does the steps of one sequence, in order, in one workspace directory. The
// directory keeps its path for the whole sequence, because soma scopes memory to it.
func (r *LongitudinalRunner) runSequence(ctx context.Context, inner *Runner, seq Sequence, arm, kind string, rep int) ([]LongResult, error) {
	ws, err := os.MkdirTemp("", "arena-long-"+seq.ID+"-")
	if err != nil {
		return nil, err
	}
	defer func() { _ = os.RemoveAll(ws) }()
	var out []LongResult
	for i, step := range seq.Steps {
		if err := resetWorkspace(ws, arm == ArmKept); err != nil {
			return out, err
		}
		if err := step.Task.Seed(ws); err != nil {
			return out, fmt.Errorf("seed %s: %w", step.Task.ID, err)
		}
		if arm == ArmCase {
			for _, earlier := range seq.Steps[:i] {
				if err := r.addMemory(ctx, ws, kind, earlier.Case); err != nil {
					return out, fmt.Errorf("add case note before %s: %w", step.Task.ID, err)
				}
			}
		}
		available := countActiveMemories(ws)
		var agent Contestant = r.Soma
		if r.Agent != nil {
			agent = r.Agent
		}
		c := armContestant{Contestant: agent, arm: arm}
		keepAs := filepath.Join(seq.ID, fmt.Sprintf("%s-%d", arm, rep), fmt.Sprintf("%02d", i+1))
		res, err := r.attemptWithRetry(ctx, inner, c, step.Task, rep, ws, keepAs)
		if err != nil {
			return out, err
		}
		lr := LongResult{Result: res, Sequence: seq.ID, Step: i + 1, Arm: arm,
			MemoriesAvailable: available, MemoriesInPrompt: memoriesInLastPrompt(ws)}
		out = append(out, lr)
		if r.OnResult != nil {
			r.OnResult(lr)
		}
		if r.Log != nil {
			verdict := "FAIL"
			if res.Passed {
				verdict = "pass"
			}
			r.Log(fmt.Sprintf("%-4s %s step %d/%d #%d  %s  calls=%d cost=$%.4f wall=%.0fs  memories in prompt: %d of %d",
				arm, seq.ID, i+1, len(seq.Steps), rep, verdict, res.Usage.Calls, res.Usage.CostUSD, res.WallSec, lr.MemoriesInPrompt, available))
		}
		if r.Proxy.CapReached() || ctx.Err() != nil {
			return out, nil
		}
	}
	return out, nil
}

// attemptWithRetry repeats an attempt in which soma never reached the model (it could not
// start), like Runner.attempt does. Such an attempt changed nothing the next one depends on.
func (r *LongitudinalRunner) attemptWithRetry(ctx context.Context, inner *Runner, c Contestant, task Task, rep int, ws, keepAs string) (Result, error) {
	for try := 0; ; try++ {
		res, err := inner.attemptIn(ctx, r.Proxy, c, task, rep, ws, keepAs)
		if err != nil {
			return res, err
		}
		res.StartupRetries = try
		if res.Usage.Calls > 0 || res.Usage.Refused > 0 || ctx.Err() != nil || r.Proxy.CapReached() {
			return res, nil
		}
		if try >= len(startupRetryWaits) {
			res.Void, res.Passed = true, false
			return res, nil
		}
		select {
		case <-time.After(startupRetryWaits[try]):
		case <-ctx.Done():
			return res, nil
		}
	}
}

// armContestant is soma labelled with its arm, so sessions and kept attempts do not collide.
type armContestant struct {
	Contestant
	arm string
}

func (c armContestant) Name() string { return c.Contestant.Name() + "[" + c.arm + "]" }

// resetWorkspace empties ws for the next step. keepStore leaves soma's own state (.soma) in
// place; everything else, including what the agent wrote, goes.
func resetWorkspace(ws string, keepStore bool) error {
	entries, err := os.ReadDir(ws)
	if err != nil {
		return err
	}
	for _, e := range entries {
		if keepStore && e.Name() == ".soma" {
			continue
		}
		p := filepath.Join(ws, e.Name())
		// A sandboxed run can leave read-only directories behind.
		_ = filepath.WalkDir(p, func(q string, d os.DirEntry, err error) error {
			if err == nil && d.IsDir() {
				_ = os.Chmod(q, 0o755)
			}
			return nil
		})
		if err := os.RemoveAll(p); err != nil {
			return err
		}
	}
	return nil
}

// addMemory saves note as operator memory in ws's store, through soma's own command.
func (r *LongitudinalRunner) addMemory(ctx context.Context, ws, kind, note string) error {
	if r.AddMemory != nil {
		return r.AddMemory(ctx, ws, kind, note)
	}
	cmd := exec.CommandContext(ctx, r.Soma.Bin, "memory", "add", "--dir", ws, "--scope", "global", "--kind", kind, "--content", note)
	cmd.Env = cleanEnv()
	if out, err := cmd.CombinedOutput(); err != nil {
		return fmt.Errorf("%w: %s", err, strings.TrimSpace(string(out)))
	}
	return nil
}

// countActiveMemories reads how many active memories ws's store holds. -1: could not be read.
func countActiveMemories(ws string) int {
	somaDir := filepath.Join(ws, ".soma")
	if _, err := os.Stat(somaDir); err != nil {
		return 0
	}
	st, err := store.Open(somaDir)
	if err != nil {
		return -1
	}
	defer func() { _ = st.Close() }()
	nodes, err := st.ListActiveMemory(context.Background(), "", nil)
	if err != nil {
		return -1
	}
	n := 0
	for _, m := range nodes {
		if m.Kind != "negative_path" {
			n++
		}
	}
	return n
}

// memoriesInLastPrompt reads, from soma's own exposure record, how many distinct memories the
// newest run in ws had in its prompt. -1: could not be read.
func memoriesInLastPrompt(ws string) int {
	st, err := store.Open(filepath.Join(ws, ".soma"))
	if err != nil {
		return -1
	}
	defer func() { _ = st.Close() }()
	ctx := context.Background()
	runs, err := st.ListRuns(ctx)
	if err != nil || len(runs) == 0 {
		return -1
	}
	newest := runs[0]
	for _, run := range runs {
		if run.CreatedAt > newest.CreatedAt {
			newest = run
		}
	}
	exposures, err := st.ListMemoryExposures(ctx, newest.ID)
	if err != nil {
		return -1
	}
	seen := map[string]bool{}
	for _, x := range exposures {
		if x.Arm == "" || x.Arm == "exposed" {
			seen[x.MemoryID] = true
		}
	}
	return len(seen)
}

// GatePreview says, for one step, which earlier case notes soma's relevance gate would put in
// the prompt for that step's goal. It makes no model call.
type GatePreview struct {
	Sequence string
	Step     int
	Task     string
	// Notes has one entry per earlier step, in order.
	Notes []GateNote
}

// GateNote is one earlier step's note and whether the gate selects it.
type GateNote struct {
	FromStep int
	Selected bool
	Cosine   float64
}

// PreviewGate runs soma's memory selection over each step's goal with the earlier steps' case
// notes stored as kind, in a scratch store, so a run is not paid for only to find that the
// notes never reached a prompt.
func PreviewGate(ctx context.Context, seqs []Sequence, kind string) ([]GatePreview, error) {
	if kind == "" {
		kind = "fact"
	}
	var out []GatePreview
	for _, seq := range seqs {
		for i := 1; i < len(seq.Steps); i++ {
			dir, err := os.MkdirTemp("", "arena-gate-")
			if err != nil {
				return nil, err
			}
			st, err := store.Open(dir)
			if err != nil {
				_ = os.RemoveAll(dir)
				return nil, err
			}
			svc := memory.NewService(st)
			ids := map[string]int{}
			for j, earlier := range seq.Steps[:i] {
				node, err := svc.Propose(ctx, memory.ProposeRequest{Scope: "global", Kind: kind, Content: earlier.Case, TrustTier: "trusted_user", Status: "active"})
				if err != nil {
					_ = st.Close()
					_ = os.RemoveAll(dir)
					return nil, err
				}
				ids[node.ID] = j + 1
			}
			sel, err := svc.Select(ctx, []string{"global", "workspace"}, seq.Steps[i].Task.Goal, memory.PolicyFromEnv(memory.SelectPolicy{MaxTotal: 25}))
			_ = st.Close()
			_ = os.RemoveAll(dir)
			if err != nil {
				return nil, err
			}
			gp := GatePreview{Sequence: seq.ID, Step: i + 1, Task: seq.Steps[i].Task.ID}
			chosen := map[int]float64{}
			for _, s := range sel {
				if from, ok := ids[s.Node.ID]; ok {
					chosen[from] = s.Cosine
				}
			}
			for j := 1; j <= i; j++ {
				cos, ok := chosen[j]
				gp.Notes = append(gp.Notes, GateNote{FromStep: j, Selected: ok, Cosine: cos})
			}
			out = append(out, gp)
		}
	}
	return out, nil
}
