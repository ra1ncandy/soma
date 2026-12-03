package memory

import (
	"context"
	"encoding/json"
	"sort"

	"github.com/ra1ncandy/soma/internal/store"
)

// RunEnd is how one run ended, as far as soma's own records show.
type RunEnd struct {
	RunID string `json:"run_id"`
	Goal  string `json:"goal"`
	// Status is the run's stored status (completed, stopped, failed, ...).
	Status string `json:"status"`
	// AppliedByOperator: an operator merged the run's changes into the project from the
	// dashboard or the chat REPL. `soma ask` applying on its own does not count.
	AppliedByOperator bool `json:"applied_by_operator"`
	// Verification is the run's last attestation status ("verified", "checked", "ran",
	// "unchecked", "failing"), or "" when the run changed no files.
	Verification string `json:"verification,omitempty"`
	CreatedAt    int64  `json:"created_at"`
}

// Checked reports whether a test, build or oracle passed after the run's last change.
func (r RunEnd) Checked() bool { return r.Verification == "verified" || r.Verification == "checked" }

// Failing reports whether the run failed outright or ended with its check failing.
func (r RunEnd) Failing() bool { return r.Verification == "failing" || r.Status == "failed" }

// Tally counts run endings.
type Tally struct {
	Runs              int `json:"runs"`
	AppliedByOperator int `json:"applied_by_operator"`
	Checked           int `json:"checked"`
	Failing           int `json:"failing"`
}

func (t *Tally) add(r RunEnd) {
	t.Runs++
	if r.AppliedByOperator {
		t.AppliedByOperator++
	}
	if r.Checked() {
		t.Checked++
	}
	if r.Failing() {
		t.Failing++
	}
}

// MemoryUse is one memory and the runs whose prompt contained it.
type MemoryUse struct {
	Node     store.MemoryNode `json:"node"`
	Tally    Tally            `json:"tally"`
	LastUsed int64            `json:"last_used,omitempty"`
	Uses     []Use            `json:"uses,omitempty"`
}

// Use is one run whose prompt contained the memory.
type Use struct {
	RunEnd
	// Rank is the memory's position in the prompt; Cosine its similarity to the run's goal
	// (zero for rules and preferences, which are included without scoring).
	Rank   int     `json:"rank"`
	Cosine float64 `json:"cosine"`
	At     int64   `json:"at"`
}

// Report is what the store shows about memory and its use.
type Report struct {
	Scope string `json:"scope,omitempty"`
	// Counts of memory nodes by lifecycle.
	Active   int `json:"active"`
	Proposed int `json:"proposed"`
	Disabled int `json:"disabled"`
	Retired  int `json:"retired"`
	// WithMemory and WithoutMemory tally runs by whether any memory was in their prompt. They
	// describe ordinary use: the two groups are different runs, so a gap between them is not
	// the effect of memory.
	WithMemory    Tally       `json:"with_memory"`
	WithoutMemory Tally       `json:"without_memory"`
	Memories      []MemoryUse `json:"memories"`
}

// BuildReport joins memory nodes with the exposures and outcomes recorded for live runs. With a
// scope it lists that scope's memories only; the run tallies always cover the whole store. It
// reads and never writes.
func (s *Service) BuildReport(ctx context.Context, scope string) (Report, error) {
	rep := Report{Scope: scope}
	nodes, err := s.store.ListAllMemoryNodes(ctx, scope)
	if err != nil {
		return rep, err
	}
	runs, err := s.store.ListRuns(ctx)
	if err != nil {
		return rep, err
	}
	outcomes, err := s.store.ListAllOutcomes(ctx)
	if err != nil {
		return rep, err
	}
	exposures, err := s.store.ListAllMemoryExposures(ctx)
	if err != nil {
		return rep, err
	}

	ends := make(map[string]*RunEnd, len(runs))
	for _, r := range runs {
		ends[r.ID] = &RunEnd{RunID: r.ID, Goal: r.GoalSpec, Status: r.Status, CreatedAt: r.CreatedAt}
	}
	for _, o := range outcomes { // oldest first, so the last attestation wins
		e := ends[o.RunID]
		if e == nil {
			continue
		}
		switch o.Signal {
		case store.OutcomeApplied:
			if o.Source == store.OutcomeSourceWeb || o.Source == store.OutcomeSourceREPL {
				e.AppliedByOperator = true
			}
		case store.OutcomeAttested:
			var d struct {
				Status string `json:"status"`
			}
			if json.Unmarshal([]byte(o.DetailJSON), &d) == nil && d.Status != "" {
				e.Verification = d.Status
			}
		}
	}

	// One use per (memory, run): a run that rolled over to a later epoch still used it once.
	type key struct{ mem, run string }
	uses := map[key]*Use{}
	exposedRuns := map[string]bool{}
	for _, x := range exposures {
		if x.Arm != "" && x.Arm != "exposed" {
			continue
		}
		e := ends[x.RunID]
		if e == nil {
			continue
		}
		exposedRuns[x.RunID] = true
		k := key{x.MemoryID, x.RunID}
		if u := uses[k]; u == nil {
			uses[k] = &Use{RunEnd: *e, Rank: x.Rank, Cosine: x.Cosine, At: x.CreatedAt}
		} else if x.CreatedAt > u.At {
			u.At = x.CreatedAt
		}
	}

	for _, r := range runs {
		e := *ends[r.ID]
		if exposedRuns[r.ID] {
			rep.WithMemory.add(e)
		} else {
			rep.WithoutMemory.add(e)
		}
	}

	byMem := map[string][]Use{}
	for k, u := range uses {
		byMem[k.mem] = append(byMem[k.mem], *u)
	}
	for _, n := range nodes {
		switch {
		case n.ValidTo != nil || n.Status == "archived" || n.Status == "superseded" || n.Status == "merged":
			rep.Retired++
		case n.Status == "active" && n.Enabled:
			rep.Active++
		case n.Status == "active":
			rep.Disabled++
		default:
			rep.Proposed++
		}
		mu := MemoryUse{Node: n, Uses: byMem[n.ID]}
		sort.Slice(mu.Uses, func(i, j int) bool { return mu.Uses[i].At > mu.Uses[j].At })
		for _, u := range mu.Uses {
			mu.Tally.add(u.RunEnd)
			if u.At > mu.LastUsed {
				mu.LastUsed = u.At
			}
		}
		rep.Memories = append(rep.Memories, mu)
	}
	sort.SliceStable(rep.Memories, func(i, j int) bool {
		a, b := rep.Memories[i], rep.Memories[j]
		if a.Tally.Runs != b.Tally.Runs {
			return a.Tally.Runs > b.Tally.Runs
		}
		return a.LastUsed > b.LastUsed
	})
	return rep, nil
}
