package stage_test

import (
	"context"
	"errors"
	"testing"
	"time"

	"etl/record"
	"etl/stage"
)

type key struct{}

func TestFuncPassesContext(t *testing.T) {
	ctx := context.WithValue(context.Background(), key{}, 7)
	st := stage.Func("f", func(c context.Context, r record.Record) (record.Record, error) {
		r.Raw = "seen"
		if c.Value(key{}) != 7 {
			t.Error("context not passed")
		}
		return r, nil
	})
	if st.Name() != "f" {
		t.Fatal(st.Name())
	}
	out, err := st.Apply(ctx, record.Record{ID: 1})
	if err != nil || out.Raw != "seen" {
		t.Fatal(out, err)
	}
}

func TestParseRequireEnrich(t *testing.T) {
	ctx := context.Background()
	rec, err := stage.ParseKV{}.Apply(ctx, record.Record{ID: 1, Raw: "a=1; b = 2;;"})
	if err != nil || rec.Fields["a"] != "1" || rec.Fields["b"] != "2" || len(rec.Fields) != 2 {
		t.Fatal(rec, err)
	}
	if _, err := (stage.ParseKV{}).Apply(ctx, record.Record{Raw: "a=1;oops"}); err == nil || err.Error() != `bad pair "oops"` {
		t.Fatal(err)
	}
	if _, err := (stage.Require{Keys: []string{"a", "z"}}).Apply(ctx, rec); err == nil || err.Error() != `missing "z"` {
		t.Fatal(err)
	}
	var got context.Context
	en := stage.Enrich{Key: "a", Into: "up", Lookup: func(c context.Context, k string) (string, error) {
		got = c
		return k + "!", nil
	}}
	cctx := context.WithValue(ctx, key{}, 1)
	out, err := en.Apply(cctx, rec)
	if err != nil || out.Fields["up"] != "1!" || got != cctx {
		t.Fatal(out, err)
	}
	if _, ok := rec.Fields["up"]; ok {
		t.Fatal("input mutated")
	}
	bad := errors.New("lookup down")
	_, err = stage.Enrich{Key: "a", Into: "x", Lookup: func(context.Context, string) (string, error) { return "", bad }}.Apply(ctx, rec)
	if !errors.Is(err, bad) {
		t.Fatal(err)
	}
}

func TestDelay(t *testing.T) {
	start := time.Now()
	if _, err := (stage.Delay{D: 30 * time.Millisecond}).Apply(context.Background(), record.Record{}); err != nil {
		t.Fatal(err)
	}
	if time.Since(start) < 25*time.Millisecond {
		t.Fatal("did not wait")
	}
	ctx, cancel := context.WithCancel(context.Background())
	go func() { time.Sleep(20 * time.Millisecond); cancel() }()
	start = time.Now()
	_, err := (stage.Delay{D: 5 * time.Second}).Apply(ctx, record.Record{ID: 9})
	if !errors.Is(err, context.Canceled) || time.Since(start) > 2*time.Second {
		t.Fatal(err, time.Since(start))
	}
	dead, cancel2 := context.WithCancel(context.Background())
	cancel2()
	start = time.Now()
	if _, err := (stage.Delay{D: 5 * time.Second}).Apply(dead, record.Record{}); !errors.Is(err, context.Canceled) || time.Since(start) > time.Second {
		t.Fatal(err)
	}
}
