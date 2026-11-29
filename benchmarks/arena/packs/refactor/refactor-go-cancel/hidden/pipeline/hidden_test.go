package pipeline_test

import (
	"context"
	"errors"
	"io"
	"runtime"
	"strings"
	"testing"
	"time"

	"etl/pipeline"
	"etl/record"
	"etl/sink"
	"etl/source"
	"etl/stage"
)

type ctxKey struct{}

// probeSink records what Run does to it.
type probeSink struct {
	written      []int
	flushes      int
	flushErr     error
	writeErr     error
	flushCtxLive bool
	flushCtxVal  any
}

func (p *probeSink) Write(_ context.Context, r record.Record) error {
	if p.writeErr != nil {
		return p.writeErr
	}
	p.written = append(p.written, r.ID)
	return nil
}

func (p *probeSink) Flush(ctx context.Context) error {
	p.flushes++
	p.flushCtxLive = ctx.Err() == nil
	p.flushCtxVal = ctx.Value(ctxKey{})
	return p.flushErr
}

type countingSource struct {
	inner source.Source
	calls int
}

func (c *countingSource) Next(ctx context.Context) (record.Record, error) {
	c.calls++
	return c.inner.Next(ctx)
}

func lines(n int) source.Source {
	l := make([]string, n)
	for i := range l {
		l[i] = "a=1"
	}
	return source.NewLines(l)
}

func cancelAt(id int, cancel context.CancelFunc, ran *[]int) stage.Stage {
	return stage.Func("cancel", func(_ context.Context, r record.Record) (record.Record, error) {
		*ran = append(*ran, r.ID)
		if r.ID == id {
			cancel()
		}
		return r, nil
	})
}

func TestNormalRunUnchanged(t *testing.T) {
	sk := &probeSink{}
	stages := []stage.Stage{stage.ParseKV{}, stage.Require{Keys: []string{"id"}}}
	rep, err := pipeline.Run(context.Background(), source.NewLines([]string{"id=1", "name=x", "id=3;a", "id=4"}), stages, sk)
	if err != nil {
		t.Fatal(err)
	}
	if rep.Read != 4 || rep.Written != 2 || rep.Failed != 2 || rep.Cancelled || len(rep.Errors) != 2 {
		t.Fatalf("report %+v", rep)
	}
	if rep.Errors[0].ID != 2 || rep.Errors[0].Stage != "require" || rep.Errors[1].ID != 3 || rep.Errors[1].Stage != "parse" {
		t.Fatalf("errors %+v", rep.Errors)
	}
	if len(sk.written) != 2 || sk.written[0] != 1 || sk.written[1] != 4 || sk.flushes != 1 || !sk.flushCtxLive {
		t.Fatalf("sink %+v", sk)
	}
}

func TestPreCancelled(t *testing.T) {
	ctx, cancel := context.WithCancel(context.WithValue(context.Background(), ctxKey{}, "v"))
	cancel()
	src := &countingSource{inner: lines(3)}
	sk := &probeSink{}
	rep, err := pipeline.Run(ctx, src, nil, sk)
	if !errors.Is(err, context.Canceled) || err != context.Canceled {
		t.Fatalf("err %v", err)
	}
	if src.calls != 0 || rep.Read != 0 || rep.Written != 0 || !rep.Cancelled {
		t.Fatalf("src %d rep %+v", src.calls, rep)
	}
	if sk.flushes != 1 || !sk.flushCtxLive || sk.flushCtxVal != "v" {
		t.Fatalf("flush: %+v", sk)
	}
}

func TestCancelMidStageDropsInFlightRecord(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	var ran, after []int
	third := stage.Func("third", func(_ context.Context, r record.Record) (record.Record, error) {
		after = append(after, r.ID)
		return r, nil
	})
	sk := &probeSink{}
	rep, err := pipeline.Run(ctx, lines(10), []stage.Stage{cancelAt(4, cancel, &ran), third}, sk)
	if !errors.Is(err, context.Canceled) {
		t.Fatalf("err %v", err)
	}
	if rep.Read != 4 || rep.Written != 3 || rep.Failed != 0 || !rep.Cancelled || len(rep.Errors) != 0 {
		t.Fatalf("rep %+v", rep)
	}
	if len(ran) != 4 || len(after) != 3 {
		t.Fatalf("ran %v after %v", ran, after)
	}
	if len(sk.written) != 3 || sk.flushes != 1 || !sk.flushCtxLive {
		t.Fatalf("sink %+v", sk)
	}
}

func TestCancelAfterLastStageStillDropsBeforeWrite(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	var ran []int
	sk := &probeSink{}
	rep, err := pipeline.Run(ctx, lines(5), []stage.Stage{cancelAt(2, cancel, &ran)}, sk)
	if !errors.Is(err, context.Canceled) || rep.Read != 2 || rep.Written != 1 || rep.Failed != 0 {
		t.Fatalf("rep %+v err %v", rep, err)
	}
}

func TestStageErrorAfterCancelIsNotAFailure(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	st := stage.Func("boom", func(_ context.Context, r record.Record) (record.Record, error) {
		if r.ID == 3 {
			cancel()
			return r, errors.New("unrelated failure")
		}
		return r, nil
	})
	sk := &probeSink{}
	rep, err := pipeline.Run(ctx, lines(6), []stage.Stage{st}, sk)
	if !errors.Is(err, context.Canceled) || rep.Failed != 0 || len(rep.Errors) != 0 || rep.Read != 3 || rep.Written != 2 {
		t.Fatalf("rep %+v err %v", rep, err)
	}
}

func TestOrdinaryStageErrorStillFailsOnlyThatRecord(t *testing.T) {
	st := stage.Func("odd", func(_ context.Context, r record.Record) (record.Record, error) {
		if r.ID%2 == 1 {
			return r, errors.New("odd")
		}
		return r, nil
	})
	sk := &probeSink{}
	rep, err := pipeline.Run(context.Background(), lines(5), []stage.Stage{st}, sk)
	if err != nil || rep.Failed != 3 || rep.Written != 2 || rep.Cancelled {
		t.Fatalf("rep %+v err %v", rep, err)
	}
}

func TestBlockedChanSourceReturnsPromptlyWithPartialResults(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	defer cancel()
	ch := make(chan string, 2)
	ch <- "a=1"
	ch <- "a=2"
	mem := &sink.Memory{}
	type result struct {
		rep pipeline.Report
		err error
	}
	done := make(chan result, 1)
	go func() {
		rep, err := pipeline.Run(ctx, source.NewChan(ch), []stage.Stage{stage.ParseKV{}}, mem)
		done <- result{rep, err}
	}()
	time.Sleep(50 * time.Millisecond)
	cancel()
	select {
	case r := <-done:
		if !errors.Is(r.err, context.Canceled) || r.rep.Read != 2 || r.rep.Written != 2 || !r.rep.Cancelled {
			t.Fatalf("rep %+v err %v", r.rep, r.err)
		}
		if len(mem.Records) != 2 || mem.Records[1].Fields["a"] != "2" {
			t.Fatalf("records %+v", mem.Records)
		}
	case <-time.After(3 * time.Second):
		t.Fatal("Run did not return after cancellation")
	}
}

func TestDelayStageDeadline(t *testing.T) {
	before := runtime.NumGoroutine()
	ctx, cancel := context.WithTimeout(context.Background(), 40*time.Millisecond)
	defer cancel()
	sk := &probeSink{}
	start := time.Now()
	rep, err := pipeline.Run(ctx, lines(3), []stage.Stage{stage.Delay{D: 5 * time.Second}}, sk)
	if !errors.Is(err, context.DeadlineExceeded) || time.Since(start) > 3*time.Second {
		t.Fatalf("err %v after %v", err, time.Since(start))
	}
	if rep.Read != 1 || rep.Written != 0 || rep.Failed != 0 || !rep.Cancelled || sk.flushes != 1 || !sk.flushCtxLive {
		t.Fatalf("rep %+v sink %+v", rep, sk)
	}
	time.Sleep(50 * time.Millisecond)
	if after := runtime.NumGoroutine(); after > before {
		t.Fatalf("goroutines %d -> %d", before, after)
	}
}

func TestEnrichLookupSeesContext(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.WithValue(context.Background(), ctxKey{}, 42), 40*time.Millisecond)
	defer cancel()
	var seen any
	en := stage.Enrich{Key: "a", Into: "b", Lookup: func(c context.Context, k string) (string, error) {
		seen = c.Value(ctxKey{})
		<-c.Done()
		return "", c.Err()
	}}
	sk := &probeSink{}
	rep, err := pipeline.Run(ctx, lines(2), []stage.Stage{stage.ParseKV{}, en}, sk)
	if !errors.Is(err, context.DeadlineExceeded) || seen != 42 || rep.Failed != 0 || rep.Read != 1 || !rep.Cancelled {
		t.Fatalf("rep %+v err %v seen %v", rep, err, seen)
	}
}

func TestFlushErrors(t *testing.T) {
	boom := errors.New("disk full")
	sk := &probeSink{flushErr: boom}
	rep, err := pipeline.Run(context.Background(), lines(2), nil, sk)
	if !errors.Is(err, boom) || !strings.HasPrefix(err.Error(), "flush: ") || rep.Written != 2 || rep.Cancelled {
		t.Fatalf("rep %+v err %v", rep, err)
	}
	ctx, cancel := context.WithCancel(context.Background())
	var ran []int
	sk = &probeSink{flushErr: boom}
	rep, err = pipeline.Run(ctx, lines(5), []stage.Stage{cancelAt(1, cancel, &ran)}, sk)
	if !errors.Is(err, context.Canceled) || !errors.Is(err, boom) || !rep.Cancelled || sk.flushes != 1 {
		t.Fatalf("rep %+v err %v", rep, err)
	}
}

func TestSinkAndSourceErrors(t *testing.T) {
	boom := errors.New("write failed")
	sk := &probeSink{writeErr: boom}
	rep, err := pipeline.Run(context.Background(), lines(3), nil, sk)
	if !errors.Is(err, boom) || !strings.HasPrefix(err.Error(), "sink: ") || rep.Read != 1 || rep.Written != 0 || rep.Cancelled || sk.flushes != 1 {
		t.Fatalf("rep %+v err %v flushes %d", rep, err, sk.flushes)
	}
	bad := errors.New("source broke")
	sk = &probeSink{}
	rep, err = pipeline.Run(context.Background(), failingSource{bad}, nil, sk)
	if !errors.Is(err, bad) || !strings.HasPrefix(err.Error(), "source: ") || rep.Cancelled || sk.flushes != 1 {
		t.Fatalf("rep %+v err %v", rep, err)
	}
}

type failingSource struct{ err error }

func (f failingSource) Next(context.Context) (record.Record, error) { return record.Record{}, f.err }

func TestRunAll(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	var ran []int
	sa, sb, sc := &probeSink{}, &probeSink{}, &probeSink{}
	srcC := &countingSource{inner: lines(2)}
	jobs := []pipeline.Job{
		{Name: "a", Source: lines(2), Sink: sa},
		{Name: "b", Source: lines(4), Stages: []stage.Stage{cancelAt(2, cancel, &ran)}, Sink: sb},
		{Name: "c", Source: srcC, Sink: sc},
	}
	reps, err := pipeline.RunAll(ctx, jobs)
	if !errors.Is(err, context.Canceled) || !strings.HasPrefix(err.Error(), "job b: ") {
		t.Fatalf("err %v", err)
	}
	if len(reps) != 2 || reps[0].Written != 2 || reps[1].Written != 1 || !reps[1].Cancelled {
		t.Fatalf("reps %+v", reps)
	}
	if srcC.calls != 0 || sc.flushes != 0 || sa.flushes != 1 || sb.flushes != 1 {
		t.Fatalf("c calls %d flushes a%d b%d c%d", srcC.calls, sa.flushes, sb.flushes, sc.flushes)
	}
}

func TestRunAllAlreadyCancelledAndNormal(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	cancel()
	sk := &probeSink{}
	reps, err := pipeline.RunAll(ctx, []pipeline.Job{{Name: "a", Source: lines(1), Sink: sk}})
	if err != context.Canceled || len(reps) != 0 || sk.flushes != 0 {
		t.Fatalf("reps %v err %v flushes %d", reps, err, sk.flushes)
	}
	boom := errors.New("boom")
	reps, err = pipeline.RunAll(context.Background(), []pipeline.Job{
		{Name: "a", Source: lines(1), Sink: &probeSink{}},
		{Name: "b", Source: lines(1), Sink: &probeSink{writeErr: boom}},
		{Name: "c", Source: lines(1), Sink: &probeSink{}},
	})
	if !errors.Is(err, boom) || !strings.HasPrefix(err.Error(), "job b: ") || len(reps) != 2 {
		t.Fatalf("reps %v err %v", reps, err)
	}
	reps, err = pipeline.RunAll(context.Background(), []pipeline.Job{{Name: "a", Source: lines(2), Sink: &probeSink{}}})
	if err != nil || len(reps) != 1 || reps[0].Written != 2 {
		t.Fatalf("reps %v err %v", reps, err)
	}
}

var _ = io.EOF
