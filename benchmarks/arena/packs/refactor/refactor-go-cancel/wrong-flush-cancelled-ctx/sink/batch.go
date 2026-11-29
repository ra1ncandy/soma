package sink

import (
	"context"

	"etl/record"
)

// Batch buffers records and hands them to Out in groups of Size; Flush sends the remainder.
// Out is never called with an empty batch and receives the context of the Write or Flush call
// that triggered it.
type Batch struct {
	Size int
	Out  func(ctx context.Context, batch []record.Record) error
	buf  []record.Record
}

func (b *Batch) Write(ctx context.Context, rec record.Record) error {
	b.buf = append(b.buf, rec)
	if len(b.buf) >= b.Size {
		return b.send(ctx)
	}
	return nil
}

func (b *Batch) Flush(ctx context.Context) error { return b.send(ctx) }

func (b *Batch) send(ctx context.Context) error {
	if len(b.buf) == 0 {
		return nil
	}
	batch := b.buf
	b.buf = nil
	return b.Out(ctx, batch)
}
