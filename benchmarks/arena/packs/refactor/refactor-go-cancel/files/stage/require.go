package stage

import (
	"fmt"

	"etl/record"
)

// Require fails records that lack any of Keys.
type Require struct{ Keys []string }

func (Require) Name() string { return "require" }

func (r Require) Apply(rec record.Record) (record.Record, error) {
	for _, k := range r.Keys {
		if _, ok := rec.Fields[k]; !ok {
			return rec, fmt.Errorf("missing %q", k)
		}
	}
	return rec, nil
}
