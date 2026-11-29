// Package sink consumes finished records.
package sink

import (
	"context"

	"etl/record"
)

// Sink receives records in order. Flush must persist anything still buffered.
type Sink interface {
	Write(ctx context.Context, rec record.Record) error
	Flush(ctx context.Context) error
}

// Memory keeps records in a slice.
type Memory struct{ Records []record.Record }

func (m *Memory) Write(_ context.Context, rec record.Record) error {
	m.Records = append(m.Records, rec)
	return nil
}

func (m *Memory) Flush(context.Context) error { return nil }
