package sink

import (
	"context"
	"encoding/json"
	"io"
	"sort"

	"etl/record"
)

// JSONL writes one JSON object per record: {"id":N,"fields":{...}} with keys sorted.
type JSONL struct{ W io.Writer }

func (j JSONL) Write(_ context.Context, rec record.Record) error {
	keys := make([]string, 0, len(rec.Fields))
	for k := range rec.Fields {
		keys = append(keys, k)
	}
	sort.Strings(keys)
	fields := make(map[string]string, len(keys))
	for _, k := range keys {
		fields[k] = rec.Fields[k]
	}
	line, err := json.Marshal(struct {
		ID     int               `json:"id"`
		Fields map[string]string `json:"fields"`
	}{rec.ID, fields})
	if err != nil {
		return err
	}
	_, err = j.W.Write(append(line, '\n'))
	return err
}

func (j JSONL) Flush(context.Context) error { return nil }
