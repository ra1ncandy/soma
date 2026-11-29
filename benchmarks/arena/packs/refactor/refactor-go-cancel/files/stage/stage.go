// Package stage holds the processing steps a record goes through.
package stage

import "etl/record"

// Stage transforms one record. A returned error fails that record only.
type Stage interface {
	Name() string
	Apply(rec record.Record) (record.Record, error)
}

type funcStage struct {
	name string
	fn   func(record.Record) (record.Record, error)
}

func (f funcStage) Name() string                                      { return f.name }
func (f funcStage) Apply(r record.Record) (record.Record, error) { return f.fn(r) }

// Func adapts a function to a Stage.
func Func(name string, fn func(record.Record) (record.Record, error)) Stage {
	return funcStage{name: name, fn: fn}
}
