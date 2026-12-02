package store

import (
	"context"
	"database/sql"
	"errors"
	"time"
)

// Replay task statuses.
const (
	// ReplayTaskUnverified: built from the record, its check not yet run on either tree.
	ReplayTaskUnverified = "unverified"
	// ReplayTaskReady: the check fails on the starting tree and passes on the accepted one.
	ReplayTaskReady = "ready"
	// ReplayTaskRejected: the check does not tell the two trees apart, or does not pass on the
	// accepted tree here.
	ReplayTaskRejected = "rejected"
)

// ReplayTask is a frozen task built from an accepted run (RFC-0003 §4.2).
type ReplayTask struct {
	ID             string
	Scope          string
	SourceRunID    string
	SourceBranchID string
	Goal           string
	// BaseManifest and AcceptedManifest are workspace checkpoint manifest hashes: the tree the
	// run started from and the tree that was accepted.
	BaseManifest     string
	AcceptedManifest string
	CheckCommand     string
	// PinnedJSON lists files (JSON array) the run itself wrote that the check depends on, such
	// as its tests; they are laid over the starting tree before the check runs there.
	PinnedJSON string
	// Acceptance says why the source run counts as accepted ("applied:web", "oracle", ...).
	Acceptance   string
	Status       string
	BaselineJSON string
	CreatedAt    int64
	VerifiedAt   int64
}

const replayTaskCols = `id, scope, source_run_id, source_branch_id, goal, base_manifest, accepted_manifest,
	check_command, pinned_json, acceptance, status, baseline_json, created_at, verified_at`

func scanReplayTask(sc rowScanner) (ReplayTask, error) {
	var t ReplayTask
	err := sc.Scan(&t.ID, &t.Scope, &t.SourceRunID, &t.SourceBranchID, &t.Goal, &t.BaseManifest, &t.AcceptedManifest,
		&t.CheckCommand, &t.PinnedJSON, &t.Acceptance, &t.Status, &t.BaselineJSON, &t.CreatedAt, &t.VerifiedAt)
	return t, err
}

// AddReplayTask stores a task. A branch yields at most one task: adding a second for the same
// source branch is a no-op and reports false.
func (s *Store) AddReplayTask(ctx context.Context, t ReplayTask) (bool, error) {
	if t.ID == "" || t.SourceRunID == "" || t.SourceBranchID == "" || t.CheckCommand == "" {
		return false, errors.New("store: replay task requires id, source run, source branch and check")
	}
	if t.CreatedAt == 0 {
		t.CreatedAt = time.Now().Unix()
	}
	if t.Status == "" {
		t.Status = ReplayTaskUnverified
	}
	if t.PinnedJSON == "" {
		t.PinnedJSON = "[]"
	}
	if t.BaselineJSON == "" {
		t.BaselineJSON = "{}"
	}
	added := false
	err := s.WithWriteTx(ctx, func(conn *sql.Conn) error {
		res, err := conn.ExecContext(ctx, `
			INSERT OR IGNORE INTO replay_tasks (`+replayTaskCols+`)
			VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)`,
			t.ID, t.Scope, t.SourceRunID, t.SourceBranchID, t.Goal, t.BaseManifest, t.AcceptedManifest,
			t.CheckCommand, t.PinnedJSON, t.Acceptance, t.Status, t.BaselineJSON, t.CreatedAt, t.VerifiedAt)
		if err != nil {
			return err
		}
		n, _ := res.RowsAffected()
		added = n > 0
		return nil
	})
	return added, err
}

// GetReplayTask returns one task by id.
func (s *Store) GetReplayTask(ctx context.Context, id string) (ReplayTask, error) {
	t, err := scanReplayTask(s.reader.QueryRowContext(ctx, `SELECT `+replayTaskCols+` FROM replay_tasks WHERE id = ?`, id))
	if errors.Is(err, sql.ErrNoRows) {
		return ReplayTask{}, ErrNotFound
	}
	return t, err
}

// ListReplayTasks returns tasks, oldest first; an empty scope lists every scope.
func (s *Store) ListReplayTasks(ctx context.Context, scope string) ([]ReplayTask, error) {
	q := `SELECT ` + replayTaskCols + ` FROM replay_tasks`
	var args []any
	if scope != "" {
		q += ` WHERE scope = ?`
		args = append(args, scope)
	}
	q += ` ORDER BY created_at ASC, id ASC`
	rows, err := s.reader.QueryContext(ctx, q, args...)
	if err != nil {
		return nil, err
	}
	defer func() { _ = rows.Close() }()
	var out []ReplayTask
	for rows.Next() {
		t, err := scanReplayTask(rows)
		if err != nil {
			return nil, err
		}
		out = append(out, t)
	}
	return out, rows.Err()
}

// HasReplayTaskForBranch reports whether a task was already built from branchID.
func (s *Store) HasReplayTaskForBranch(ctx context.Context, branchID string) (bool, error) {
	var one int
	err := s.reader.QueryRowContext(ctx, `SELECT 1 FROM replay_tasks WHERE source_branch_id = ? LIMIT 1`, branchID).Scan(&one)
	if errors.Is(err, sql.ErrNoRows) {
		return false, nil
	}
	return err == nil, err
}

// SetReplayTaskBaseline records the result of running a task's check on both trees.
func (s *Store) SetReplayTaskBaseline(ctx context.Context, id, status, baselineJSON string) error {
	return s.WithWriteTx(ctx, func(conn *sql.Conn) error {
		res, err := conn.ExecContext(ctx,
			`UPDATE replay_tasks SET status = ?, baseline_json = ?, verified_at = ? WHERE id = ?`,
			status, baselineJSON, time.Now().Unix(), id)
		if err != nil {
			return err
		}
		if n, _ := res.RowsAffected(); n == 0 {
			return ErrNotFound
		}
		return nil
	})
}
