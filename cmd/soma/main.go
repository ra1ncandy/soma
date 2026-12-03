package main

import (
	"fmt"
	"os"

	"github.com/ra1ncandy/soma/internal/cli"
	"github.com/ra1ncandy/soma/internal/crashlog"
	"github.com/ra1ncandy/soma/internal/sandbox"
)

func main() {
	// Inside a networked sandbox, soma itself is the egress forwarder (see sandbox/egress.go).
	if len(os.Args) > 1 && os.Args[1] == sandbox.ForwarderCommand {
		os.Exit(sandbox.RunNetForwarder(os.Args[2:]))
	}
	if exe, err := os.Executable(); err == nil {
		sandbox.ForwarderBinary = exe
	}
	root := cli.NewRootCmd()

	// Crash report: only the registered subcommand name is recorded, never
	// arguments (cobra's Find resolves to a command we defined, or to root).
	command := "soma"
	if sub, _, err := root.Find(os.Args[1:]); err == nil && sub != nil {
		command = sub.CommandPath()
	}
	dir := crashlog.DefaultDir()
	if prev, ok := crashlog.NoticeNewest(dir); ok {
		fmt.Fprintf(os.Stderr, "soma: a previous run crashed; report saved at %s (see `soma doctor`)\n", prev)
	}
	cleanup := crashlog.Install(dir, cli.CurrentVersion(), command)

	err := root.Execute()
	cleanup()
	if err != nil {
		os.Exit(1)
	}
}
