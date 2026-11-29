// Package stage holds the processing steps a record goes through.
package stage

import (
	"context"

	"etl/record"
)

// Stage transforms one record. A returned error fails that record only (unless the context is
// done, which ends the run).
type Stage interface {
	Name() string
	Apply(ctx context.Context, rec record.Record) (record.Record, error)
}

type funcStage struct {
	name string
	fn   func(context.Context, record.Record) (record.Record, error)
}

func (f funcStage) Name() string { return f.name }
func (f funcStage) Apply(ctx context.Context, r record.Record) (record.Record, error) {
	return f.fn(ctx, r)
}

// Func adapts a function to a Stage.
func Func(name string, fn func(context.Context, record.Record) (record.Record, error)) Stage {
	return funcStage{name: name, fn: fn}
}
