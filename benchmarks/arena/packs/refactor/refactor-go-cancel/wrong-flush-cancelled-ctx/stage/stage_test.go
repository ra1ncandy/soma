package stage

import (
	"context"
	"errors"
	"testing"
	"time"

	"etl/record"
)

func TestParseAndEnrich(t *testing.T) {
	ctx := context.Background()
	rec, err := ParseKV{}.Apply(ctx, record.Record{ID: 1, Raw: "a=1; b = 2;"})
	if err != nil || rec.Fields["a"] != "1" || rec.Fields["b"] != "2" {
		t.Fatalf("%v %v", rec, err)
	}
	out, err := Enrich{Key: "a", Into: "z", Lookup: func(_ context.Context, k string) (string, error) { return k + "!", nil }}.Apply(ctx, rec)
	if err != nil || out.Fields["z"] != "1!" {
		t.Fatalf("%v %v", out, err)
	}
	if _, ok := rec.Fields["z"]; ok {
		t.Fatal("input mutated")
	}
}

func TestDelayStopsOnCancel(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
	defer cancel()
	start := time.Now()
	_, err := (Delay{D: time.Minute}).Apply(ctx, record.Record{})
	if !errors.Is(err, context.DeadlineExceeded) || time.Since(start) > time.Second {
		t.Fatalf("err %v after %v", err, time.Since(start))
	}
}
