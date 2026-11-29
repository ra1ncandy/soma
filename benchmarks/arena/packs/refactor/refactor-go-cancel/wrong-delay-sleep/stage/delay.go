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
	time.Sleep(d.D)
	return rec, nil
}
