package workspace

import (
	"context"
	"encoding/json"

	"github.com/ra1ncandy/soma/internal/store"
)

// RecordApplied notes that br's changes were merged into the project (RFC-0003 §4.1). source is
// one of the store.OutcomeSource* values and says whether an operator decided or soma applied on
// its own; branchStatus is the branch's status at that moment, so partial work applied from a
// stopped run can be told apart from a completed one. Call it only after a successful apply.
// Recording is evidence, not control flow: a failure is returned for logging and must not undo
// or block the apply.
func RecordApplied(ctx context.Context, st *store.Store, br store.Branch, source, branchStatus string, rep MergeReport) error {
	if st == nil || br.ID == "" || br.RunID == "" {
		return nil
	}
	detail, _ := json.Marshal(map[string]any{
		"branch_status":    branchStatus,
		"added":            len(rep.AddedFiles),
		"modified":         len(rep.ModifiedFiles),
		"deleted":          len(rep.DeletedFiles),
		"three_way_merged": len(rep.ThreeWayMerged),
	})
	return st.RecordOutcome(ctx, store.RunOutcome{
		RunID:      br.RunID,
		BranchID:   br.ID,
		Signal:     store.OutcomeApplied,
		Source:     source,
		DetailJSON: string(detail),
	})
}
