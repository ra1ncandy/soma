package store

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

// Outcome signals (RFC-0003 §4.1). Contract results stay in contract_runs and a stopped run in
// runs.status; this table holds what no other table records.
const (
	// OutcomeApplied: the branch's changes were merged into the project folder. Source says who
	// decided: OutcomeSourceWeb and OutcomeSourceREPL are an operator's decision,
	// OutcomeSourceAuto is `soma ask` applying on its own when the run ends.
	OutcomeApplied = "applied"

	OutcomeSourceWeb  = "web"
	OutcomeSourceREPL = "repl"
	OutcomeSourceAuto = "cli_auto"
)

// RunOutcome is one piece of evidence about whether a branch's result was accepted.
type RunOutcome struct {
	ID         int64
	RunID      string
	BranchID   string
	Signal     string
	Source     string
	DetailJSON string
	CreatedAt  int64
}

// MemoryExposure records that a memory was placed in (arm "exposed") an epoch's frozen prompt.
type MemoryExposure struct {
	SnapshotID string
	MemoryID   string
	RunID      string
	BranchID   string
	Epoch      int
	Arm        string
	Kind       string
	Rank       int
	Cosine     float64
	BM25       float64
	CreatedAt  int64
}

// RecordOutcome appends an outcome signal for a branch.
func (s *Store) RecordOutcome(ctx context.Context, o RunOutcome) error {
	if o.RunID == "" || o.BranchID == "" || o.Signal == "" {
		return errors.New("store: outcome requires run, branch and signal")
	}
	if o.CreatedAt == 0 {
		o.CreatedAt = time.Now().Unix()
	}
	if o.DetailJSON == "" {
		o.DetailJSON = "{}"
	}
	return s.WithWriteTx(ctx, func(conn *sql.Conn) error {
		_, err := conn.ExecContext(ctx, `
			INSERT INTO run_outcomes (run_id, branch_id, signal, source, detail_json, created_at)
			VALUES (?, ?, ?, ?, ?, ?)`,
			o.RunID, o.BranchID, o.Signal, o.Source, o.DetailJSON, o.CreatedAt,
		)
		return err
	})
}

// ListOutcomes returns a branch's outcome signals, oldest first.
func (s *Store) ListOutcomes(ctx context.Context, branchID string) ([]RunOutcome, error) {
	rows, err := s.reader.QueryContext(ctx, `
		SELECT id, run_id, branch_id, signal, source, detail_json, created_at
		FROM run_outcomes WHERE branch_id = ? ORDER BY id ASC`, branchID)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	var out []RunOutcome
	for rows.Next() {
		var o RunOutcome
		if err := rows.Scan(&o.ID, &o.RunID, &o.BranchID, &o.Signal, &o.Source, &o.DetailJSON, &o.CreatedAt); err != nil {
			return nil, err
		}
		out = append(out, o)
	}
	return out, rows.Err()
}

// RecordMemoryExposures stores which memories an epoch snapshot contains. A snapshot's content
// never changes, so recording it again (a resumed branch) is a no-op.
func (s *Store) RecordMemoryExposures(ctx context.Context, exposures []MemoryExposure) error {
	if len(exposures) == 0 {
		return nil
	}
	now := time.Now().Unix()
	return s.WithWriteTx(ctx, func(conn *sql.Conn) error {
		for _, x := range exposures {
			if x.SnapshotID == "" || x.MemoryID == "" {
				continue
			}
			if x.Arm == "" {
				x.Arm = "exposed"
			}
			if x.CreatedAt == 0 {
				x.CreatedAt = now
			}
			if _, err := conn.ExecContext(ctx, `
				INSERT OR IGNORE INTO memory_exposures (
					snapshot_id, memory_id, run_id, branch_id, epoch, arm, kind, rank, cosine, bm25, created_at
				) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
				x.SnapshotID, x.MemoryID, x.RunID, x.BranchID, x.Epoch, x.Arm, x.Kind, x.Rank, x.Cosine, x.BM25, x.CreatedAt,
			); err != nil {
				return err
			}
		}
		return nil
	})
}

// ListMemoryExposures returns the exposures recorded for a run, by snapshot and prompt position.
func (s *Store) ListMemoryExposures(ctx context.Context, runID string) ([]MemoryExposure, error) {
	rows, err := s.reader.QueryContext(ctx, `
		SELECT snapshot_id, memory_id, run_id, branch_id, epoch, arm, kind, rank, cosine, bm25, created_at
		FROM memory_exposures WHERE run_id = ? ORDER BY snapshot_id ASC, rank ASC, memory_id ASC`, runID)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	var out []MemoryExposure
	for rows.Next() {
		var x MemoryExposure
		if err := rows.Scan(&x.SnapshotID, &x.MemoryID, &x.RunID, &x.BranchID, &x.Epoch, &x.Arm, &x.Kind, &x.Rank, &x.Cosine, &x.BM25, &x.CreatedAt); err != nil {
			return nil, err
		}
		out = append(out, x)
	}
	return out, rows.Err()
}

// OutcomeAttested: what the run's own journal shows about whether its result was checked
// (dag.Attest), recorded by the kernel when a branch completes. Source is OutcomeSourceKernel.
const (
	OutcomeAttested     = "attested"
	OutcomeSourceKernel = "kernel"
)

// ListBranchActions returns every journal entry of a branch in the order the calls were made.
func (s *Store) ListBranchActions(ctx context.Context, branchID string) ([]ActionJournalEntry, error) {
	rows, err := s.reader.QueryContext(ctx,
		`SELECT `+actionSelectCols+` FROM action_journal WHERE branch_id = ? ORDER BY turn_index ASC, rowid ASC`, branchID)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	var out []ActionJournalEntry
	for rows.Next() {
		e, err := scanAction(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, e)
	}
	return out, rows.Err()
}

// ListAllMemoryExposures returns every recorded exposure, oldest first.
func (s *Store) ListAllMemoryExposures(ctx context.Context) ([]MemoryExposure, error) {
	rows, err := s.reader.QueryContext(ctx, `
		SELECT snapshot_id, memory_id, run_id, branch_id, epoch, arm, kind, rank, cosine, bm25, created_at
		FROM memory_exposures ORDER BY created_at ASC, snapshot_id ASC, rank ASC, memory_id ASC`)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	var out []MemoryExposure
	for rows.Next() {
		var x MemoryExposure
		if err := rows.Scan(&x.SnapshotID, &x.MemoryID, &x.RunID, &x.BranchID, &x.Epoch, &x.Arm, &x.Kind, &x.Rank, &x.Cosine, &x.BM25, &x.CreatedAt); err != nil {
			return nil, err
		}
		out = append(out, x)
	}
	return out, rows.Err()
}

// ListAllOutcomes returns every outcome signal of every branch, oldest first.
func (s *Store) ListAllOutcomes(ctx context.Context) ([]RunOutcome, error) {
	rows, err := s.reader.QueryContext(ctx, `
		SELECT id, run_id, branch_id, signal, source, detail_json, created_at
		FROM run_outcomes ORDER BY id ASC`)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	var out []RunOutcome
	for rows.Next() {
		var o RunOutcome
		if err := rows.Scan(&o.ID, &o.RunID, &o.BranchID, &o.Signal, &o.Source, &o.DetailJSON, &o.CreatedAt); err != nil {
			return nil, err
		}
		out = append(out, o)
	}
	return out, rows.Err()
}
