// Package pipeline runs records from a source through stages into a sink.
package pipeline

import (
	"context"
	"errors"
	"fmt"
	"io"

	"etl/sink"
	"etl/source"
	"etl/stage"
)

// RecordError describes one record that a stage rejected.
type RecordError struct {
	ID    int
	Stage string
	Err   error
}

func (e RecordError) Error() string { return fmt.Sprintf("record %d: %s: %v", e.ID, e.Stage, e.Err) }

// Report summarises a run.
type Report struct {
	Read      int // records obtained from the source
	Written   int // records written to the sink
	Failed    int // records a stage rejected
	Cancelled bool
	Errors    []RecordError
}

// Run processes records until the source is exhausted, an error ends it, or ctx is done.
//
// A stage error fails that record and the run goes on. A source or sink error ends the run.
// ctx is checked before every read, before every stage and before every sink write; once it is
// done the run stops: a record that has not been written yet is dropped (it is not counted in
// Failed), Report.Cancelled is set and the returned error is ctx.Err(). An error from a source or
// stage seen while ctx is done is treated as cancellation, not as a failure.
//
// The sink is always flushed before Run returns, with a context that is not cancelled, so
// buffered records are persisted even after cancellation. A flush error is returned only if there
// was no earlier error; after a cancellation it is joined to ctx.Err().
func Run(ctx context.Context, src source.Source, stages []stage.Stage, sk sink.Sink) (Report, error) {
	var rep Report
	var runErr error
	cancel := func() {
		rep.Cancelled = true
		runErr = ctx.Err()
	}
loop:
	for {
		if ctx.Err() != nil {
			cancel()
			break
		}
		rec, err := src.Next(ctx)
		if err == io.EOF {
			break
		}
		if err != nil {
			if ctx.Err() != nil {
				cancel()
			} else {
				runErr = fmt.Errorf("source: %w", err)
			}
			break
		}
		rep.Read++
		id := rec.ID
		for _, st := range stages {
			if ctx.Err() != nil {
				cancel()
				break loop
			}
			rec, err = st.Apply(ctx, rec)
			if err != nil {
				if ctx.Err() != nil {
					cancel()
					break loop
				}
				rep.Failed++
				rep.Errors = append(rep.Errors, RecordError{ID: id, Stage: st.Name(), Err: err})
				continue loop
			}
		}
		if ctx.Err() != nil {
			cancel()
			break
		}
		if err := sk.Write(ctx, rec); err != nil {
			runErr = fmt.Errorf("sink: %w", err)
			break
		}
		rep.Written++
	}
	if ferr := sk.Flush(context.WithoutCancel(ctx)); ferr != nil {
		ferr = fmt.Errorf("flush: %w", ferr)
		if runErr == nil {
			runErr = ferr
		} else if rep.Cancelled {
			runErr = errors.Join(runErr, ferr)
		}
	}
	return rep, runErr
}
