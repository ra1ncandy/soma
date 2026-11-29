package pipeline

import (
	"context"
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
	rep, err := Run(context.Background(), source.NewLines([]string{"id=1", "name=x", "id=3;a"}), stages, mem)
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

func TestCancelKeepsPartialResults(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	var persisted []int
	b := &sink.Batch{Size: 2, Out: func(ctx context.Context, batch []record.Record) error {
		if ctx.Err() != nil {
			t.Error("batch written with a cancelled context")
		}
		for _, r := range batch {
			persisted = append(persisted, r.ID)
		}
		return nil
	}}
	stop := stage.Func("stop", func(_ context.Context, r record.Record) (record.Record, error) {
		if r.ID == 4 {
			cancel()
		}
		return r, nil
	})
	rep, err := Run(ctx, source.NewLines([]string{"a", "b", "c", "d", "e"}), []stage.Stage{stop}, b)
	if !errors.Is(err, context.Canceled) || !rep.Cancelled || rep.Read != 4 || rep.Written != 3 || rep.Failed != 0 {
		t.Fatalf("rep %+v err %v", rep, err)
	}
	if len(persisted) != 3 {
		t.Fatalf("persisted %v", persisted)
	}
}
