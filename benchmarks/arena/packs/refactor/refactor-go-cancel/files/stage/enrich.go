package stage

import "etl/record"

// Enrich stores Lookup(Fields[Key]) in Fields[Into]. Lookup may be slow (a network call in real
// deployments).
type Enrich struct {
	Key, Into string
	Lookup    func(key string) (string, error)
}

func (Enrich) Name() string { return "enrich" }

func (e Enrich) Apply(rec record.Record) (record.Record, error) {
	v, err := e.Lookup(rec.Fields[e.Key])
	if err != nil {
		return rec, err
	}
	out := rec.Clone()
	out.Fields[e.Into] = v
	return out, nil
}
