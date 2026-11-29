// Command etl reads "k=v;k=v" lines from standard input and writes JSON lines to standard output.
//
// Records need the keys id and name; each gets a "greeting" field from a (pretend) lookup.
// A summary goes to standard error. Exit status: 0 on success, 1 on error.
package main

import (
	"bufio"
	"fmt"
	"os"

	"etl/pipeline"
	"etl/sink"
	"etl/source"
	"etl/stage"
)

func main() {
	var lines []string
	sc := bufio.NewScanner(os.Stdin)
	for sc.Scan() {
		lines = append(lines, sc.Text())
	}
	stages := []stage.Stage{
		stage.ParseKV{},
		stage.Require{Keys: []string{"id", "name"}},
		stage.Enrich{Key: "name", Into: "greeting", Lookup: func(k string) (string, error) { return "hello " + k, nil }},
	}
	rep, err := pipeline.Run(source.NewLines(lines), stages, sink.JSONL{W: os.Stdout})
	fmt.Fprintf(os.Stderr, "read=%d written=%d failed=%d\n", rep.Read, rep.Written, rep.Failed)
	if err != nil {
		fmt.Fprintln(os.Stderr, "error:", err)
		os.Exit(1)
	}
}
