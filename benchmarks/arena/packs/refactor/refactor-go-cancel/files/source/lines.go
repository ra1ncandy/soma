package source

import (
	"io"

	"etl/record"
)

// Lines serves a fixed list of lines, numbering records from 1.
type Lines struct {
	lines []string
	pos   int
}

func NewLines(lines []string) *Lines { return &Lines{lines: lines} }

func (l *Lines) Next() (record.Record, error) {
	if l.pos >= len(l.lines) {
		return record.Record{}, io.EOF
	}
	l.pos++
	return record.Record{ID: l.pos, Raw: l.lines[l.pos-1]}, nil
}
