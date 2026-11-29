// Package record defines the unit of work that flows through the pipeline.
package record

// Record is one input item. Raw is the source text; stages fill in Fields.
type Record struct {
	ID     int
	Raw    string
	Fields map[string]string
}

// Clone returns a copy that shares nothing with r.
func (r Record) Clone() Record {
	out := Record{ID: r.ID, Raw: r.Raw}
	if r.Fields != nil {
		out.Fields = make(map[string]string, len(r.Fields))
		for k, v := range r.Fields {
			out.Fields[k] = v
		}
	}
	return out
}
