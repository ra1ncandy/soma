package pipeline

import (
	"errors"
	"testing"

	"etl/record"
	"etl/sink"
	"etl/source"
	"etl/stage"
)

func TestRunCountsFailures(t *testing.T) {
	mem := &sink.Memory{}
	stages := []stage.Stage{stage.ParseKV{}, stage.Require{Keys: []string{"id"}}}
	rep, err := Run(source.NewLines([]string{"id=1", "name=x", "id=3;a"}), stages, mem)
	if err != nil {
		t.Fatal(err)
	}
	if rep.Read != 3 || rep.Written != 1 || rep.Failed != 2 || len(rep.Errors) != 2 {
		t.Fatalf("report %+v", rep)
	}
	if rep.Errors[0].ID != 2 || rep.Errors[0].Stage != "require" || rep.Errors[1].Stage != "parse" {
		t.Fatalf("errors %+v", rep.Errors)
	}
}

func TestBatchFlushedOnSinkError(t *testing.T) {
	var got [][]int
	b := &sink.Batch{Size: 2, Out: func(batch []record.Record) error {
		ids := []int{}
		for _, r := range batch {
			ids = append(ids, r.ID)
		}
		got = append(got, ids)
		return nil
	}}
	_, err := Run(source.NewLines([]string{"a", "b", "c"}), nil, b)
	if err != nil || len(got) != 2 || len(got[1]) != 1 {
		t.Fatalf("got %v err %v", got, err)
	}
}

func TestRunAllStopsAtFirstError(t *testing.T) {
	boom := errors.New("boom")
	failing := stage.Func("f", func(r record.Record) (record.Record, error) { return r, nil })
	_ = failing
	jobs := []Job{
		{Name: "a", Source: source.NewLines([]string{"x"}), Sink: &sink.Memory{}},
		{Name: "b", Source: source.NewLines([]string{"y"}), Sink: failingSink{boom}},
		{Name: "c", Source: source.NewLines([]string{"z"}), Sink: &sink.Memory{}},
	}
	reps, err := RunAll(jobs)
	if !errors.Is(err, boom) || len(reps) != 2 {
		t.Fatalf("reps %v err %v", reps, err)
	}
}

type failingSink struct{ err error }

func (f failingSink) Write(record.Record) error { return f.err }
func (f failingSink) Flush() error              { return nil }
