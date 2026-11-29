package stage

import (
	"time"

	"etl/record"
)

// Delay waits D before passing each record on; it throttles a pipeline that feeds a rate-limited
// service.
type Delay struct{ D time.Duration }

func (Delay) Name() string { return "delay" }

func (d Delay) Apply(rec record.Record) (record.Record, error) {
	time.Sleep(d.D)
	return rec, nil
}
