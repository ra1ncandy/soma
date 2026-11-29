package stage

import (
	"context"
	"fmt"
	"strings"

	"etl/record"
)

// ParseKV turns Raw like "a=1;b=2" into Fields. An item without "=" is an error.
type ParseKV struct{}

func (ParseKV) Name() string { return "parse" }

func (ParseKV) Apply(_ context.Context, rec record.Record) (record.Record, error) {
	fields := map[string]string{}
	for _, part := range strings.Split(rec.Raw, ";") {
		part = strings.TrimSpace(part)
		if part == "" {
			continue
		}
		k, v, ok := strings.Cut(part, "=")
		if !ok {
			return rec, fmt.Errorf("bad pair %q", part)
		}
		fields[strings.TrimSpace(k)] = strings.TrimSpace(v)
	}
	out := rec.Clone()
	out.Fields = fields
	return out, nil
}
