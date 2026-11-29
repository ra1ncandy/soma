// Package pipeline runs records from a source through stages into a sink.
package pipeline

import (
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
	Read    int // records obtained from the source
	Written int // records written to the sink
	Failed  int // records a stage rejected
	Errors  []RecordError
}

// Run processes every record. A stage error fails that record and the run goes on. A source or
// sink error ends the run. The sink is always flushed before Run returns, so buffered records are
// not lost; a flush error is reported only if there was no earlier error.
func Run(src source.Source, stages []stage.Stage, sk sink.Sink) (Report, error) {
	var rep Report
	var runErr error
loop:
	for {
		rec, err := src.Next()
		if err == io.EOF {
			break
		}
		if err != nil {
			runErr = fmt.Errorf("source: %w", err)
			break
		}
		rep.Read++
		id := rec.ID
		for _, st := range stages {
			rec, err = st.Apply(rec)
			if err != nil {
				rep.Failed++
				rep.Errors = append(rep.Errors, RecordError{ID: id, Stage: st.Name(), Err: err})
				continue loop
			}
		}
		if err := sk.Write(rec); err != nil {
			runErr = fmt.Errorf("sink: %w", err)
			break
		}
		rep.Written++
	}
	if ferr := sk.Flush(); ferr != nil && runErr == nil {
		runErr = fmt.Errorf("flush: %w", ferr)
	}
	return rep, runErr
}
