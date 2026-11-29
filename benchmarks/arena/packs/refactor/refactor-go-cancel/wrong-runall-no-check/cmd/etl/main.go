// Command etl reads "k=v;k=v" lines from standard input and writes JSON lines to standard output.
//
// Records need the keys id and name; each gets a "greeting" field from a (pretend) lookup.
// A summary goes to standard error. Interrupt (Ctrl-C) stops the run cleanly: buffered output is
// flushed and the partial summary is printed. Exit status: 0 on success, 130 when interrupted,
// 1 on any other error.
package main

import (
	"bufio"
	"context"
	"errors"
	"fmt"
	"os"
	"os/signal"

	"etl/pipeline"
	"etl/sink"
	"etl/source"
	"etl/stage"
)

func main() {
	ctx, stop := signal.NotifyContext(context.Background(), os.Interrupt)
	defer stop()
	var lines []string
	sc := bufio.NewScanner(os.Stdin)
	for sc.Scan() {
		lines = append(lines, sc.Text())
	}
	stages := []stage.Stage{
		stage.ParseKV{},
		stage.Require{Keys: []string{"id", "name"}},
		stage.Enrich{Key: "name", Into: "greeting", Lookup: func(_ context.Context, k string) (string, error) {
			return "hello " + k, nil
		}},
	}
	rep, err := pipeline.Run(ctx, source.NewLines(lines), stages, sink.JSONL{W: os.Stdout})
	fmt.Fprintf(os.Stderr, "read=%d written=%d failed=%d cancelled=%v\n", rep.Read, rep.Written, rep.Failed, rep.Cancelled)
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		if errors.Is(err, context.Canceled) {
			os.Exit(130)
		}
		os.Exit(1)
	}
}
