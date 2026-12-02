package cli

import (
	"context"

	"github.com/ra1ncandy/soma/internal/dag"
	"github.com/ra1ncandy/soma/internal/store"
)

// attestationLine is the kernel's one-line record of whether a run's result was checked, for
// printing under the model's answer. A completed run carries it; for a run that stopped early it
// is computed here from the same journal. Empty when the run changed no files.
func attestationLine(ctx context.Context, st *store.Store, branchID string, res *dag.BranchResult) string {
	if res != nil && res.Attestation != nil {
		return res.Attestation.Line()
	}
	if st == nil || branchID == "" {
		return ""
	}
	att, err := dag.Attest(ctx, st, branchID)
	if err != nil {
		return ""
	}
	return att.Line()
}
