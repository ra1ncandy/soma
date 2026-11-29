package sink_test

import (
	"bytes"
	"context"
	"errors"
	"testing"

	"etl/record"
	"etl/sink"
)

type key struct{}

func TestBatchContexts(t *testing.T) {
	var vals []any
	var sizes []int
	b := &sink.Batch{Size: 2, Out: func(ctx context.Context, batch []record.Record) error {
		vals = append(vals, ctx.Value(key{}))
		sizes = append(sizes, len(batch))
		return nil
	}}
	w := context.WithValue(context.Background(), key{}, "write")
	f := context.WithValue(context.Background(), key{}, "flush")
	for i := 1; i <= 3; i++ {
		if err := b.Write(w, record.Record{ID: i}); err != nil {
			t.Fatal(err)
		}
	}
	if len(sizes) != 1 || sizes[0] != 2 || vals[0] != "write" {
		t.Fatalf("%v %v", sizes, vals)
	}
	if err := b.Flush(f); err != nil || len(sizes) != 2 || sizes[1] != 1 || vals[1] != "flush" {
		t.Fatalf("%v %v %v", sizes, vals, err)
	}
	if err := b.Flush(f); err != nil || len(sizes) != 2 {
		t.Fatal("empty flush must not call Out")
	}
}

func TestBatchOutError(t *testing.T) {
	boom := errors.New("boom")
	b := &sink.Batch{Size: 1, Out: func(context.Context, []record.Record) error { return boom }}
	if err := b.Write(context.Background(), record.Record{ID: 1}); !errors.Is(err, boom) {
		t.Fatal(err)
	}
}

func TestMemoryAndJSONL(t *testing.T) {
	ctx := context.Background()
	m := &sink.Memory{}
	m.Write(ctx, record.Record{ID: 1})
	if err := m.Flush(ctx); err != nil || len(m.Records) != 1 {
		t.Fatal(err)
	}
	var buf bytes.Buffer
	j := sink.JSONL{W: &buf}
	if err := j.Write(ctx, record.Record{ID: 5, Fields: map[string]string{"b": "2", "a": "1"}}); err != nil {
		t.Fatal(err)
	}
	if err := j.Flush(ctx); err != nil {
		t.Fatal(err)
	}
	if buf.String() != "{\"id\":5,\"fields\":{\"a\":\"1\",\"b\":\"2\"}}\n" {
		t.Fatalf("%q", buf.String())
	}
}
