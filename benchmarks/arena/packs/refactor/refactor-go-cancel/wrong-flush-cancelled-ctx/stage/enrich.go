package stage

import (
	"context"

	"etl/record"
)

// Enrich stores Lookup(ctx, Fields[Key]) in Fields[Into]. Lookup may be slow (a network call in
// real deployments) and should stop when ctx is done.
type Enrich struct {
	Key, Into string
	Lookup    func(ctx context.Context, key string) (string, error)
}

func (Enrich) Name() string { return "enrich" }

func (e Enrich) Apply(ctx context.Context, rec record.Record) (record.Record, error) {
	v, err := e.Lookup(ctx, rec.Fields[e.Key])
	if err != nil {
		return rec, err
	}
	out := rec.Clone()
	out.Fields[e.Into] = v
	return out, nil
}
