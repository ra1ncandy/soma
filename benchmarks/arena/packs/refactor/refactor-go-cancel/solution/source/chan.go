package source

import (
	"context"
	"io"

	"etl/record"
)

// Chan serves lines as they arrive on a channel, numbering records from 1. Next blocks until a
// line arrives; a closed channel is the end of input.
type Chan struct {
	c   <-chan string
	pos int
}

func NewChan(c <-chan string) *Chan { return &Chan{c: c} }

func (s *Chan) Next(ctx context.Context) (record.Record, error) {
	select {
	case <-ctx.Done():
		return record.Record{}, ctx.Err()
	case line, ok := <-s.c:
		if !ok {
			return record.Record{}, io.EOF
		}
		s.pos++
		return record.Record{ID: s.pos, Raw: line}, nil
	}
}
