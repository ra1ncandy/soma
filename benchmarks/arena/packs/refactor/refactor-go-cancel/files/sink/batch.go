package sink

import "etl/record"

// Batch buffers records and hands them to Out in groups of Size; Flush sends the remainder.
// Out is never called with an empty batch.
type Batch struct {
	Size int
	Out  func(batch []record.Record) error
	buf  []record.Record
}

func (b *Batch) Write(rec record.Record) error {
	b.buf = append(b.buf, rec)
	if len(b.buf) >= b.Size {
		return b.send()
	}
	return nil
}

func (b *Batch) Flush() error { return b.send() }

func (b *Batch) send() error {
	if len(b.buf) == 0 {
		return nil
	}
	batch := b.buf
	b.buf = nil
	return b.Out(batch)
}
