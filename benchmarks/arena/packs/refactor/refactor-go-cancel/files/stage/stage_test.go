package stage

import (
	"testing"
	"time"

	"etl/record"
)

func TestParseAndEnrich(t *testing.T) {
	rec, err := ParseKV{}.Apply(record.Record{ID: 1, Raw: "a=1; b = 2;"})
	if err != nil || rec.Fields["a"] != "1" || rec.Fields["b"] != "2" {
		t.Fatalf("%v %v", rec, err)
	}
	out, err := Enrich{Key: "a", Into: "z", Lookup: func(k string) (string, error) { return k + "!", nil }}.Apply(rec)
	if err != nil || out.Fields["z"] != "1!" {
		t.Fatalf("%v %v", out, err)
	}
	if _, ok := rec.Fields["z"]; ok {
		t.Fatal("input mutated")
	}
}

func TestDelay(t *testing.T) {
	start := time.Now()
	if _, err := (Delay{D: 20 * time.Millisecond}).Apply(record.Record{}); err != nil {
		t.Fatal(err)
	}
	if time.Since(start) < 15*time.Millisecond {
		t.Fatal("did not wait")
	}
}
