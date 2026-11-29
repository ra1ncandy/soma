package stage

import (
	"context"
	"time"

	"etl/record"
)

// Delay waits D before passing each record on; it throttles a pipeline that feeds a rate-limited
// service. The wait ends early, with ctx.Err(), when the context is done.
type Delay struct{ D time.Duration }

func (Delay) Name() string { return "delay" }

func (d Delay) Apply(ctx context.Context, rec record.Record) (record.Record, error) {
	t := time.NewTimer(d.D)
	defer t.Stop()
	select {
	case <-t.C:
		return rec, nil
	case <-ctx.Done():
		return rec, ctx.Err()
	}
}
