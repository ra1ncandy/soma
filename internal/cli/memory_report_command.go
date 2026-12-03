package cli

import (
	"encoding/json"
	"fmt"
	"io"
	"path/filepath"
	"strings"
	"time"

	"github.com/spf13/cobra"

	"github.com/ra1ncandy/soma/internal/memory"
)

// newMemoryReportCmd shows what soma remembers and which runs each memory was used in.
func newMemoryReportCmd() *cobra.Command {
	var dir, scope string
	var asJSON bool
	cmd := &cobra.Command{
		Use:   "report",
		Short: "Show what soma remembers, how often each memory was used, and how those runs ended",
		Long: `Lists every memory with the runs whose prompt contained it and how those runs ended,
taken from soma's own records. It reads and never changes anything.

The with/without table counts ordinary runs. It is not a controlled comparison: runs that
got memory are different runs from those that did not.`,
		RunE: func(cmd *cobra.Command, _ []string) error {
			absDir, err := filepath.Abs(dir)
			if err != nil {
				return err
			}
			st, err := openStore(absDir)
			if err != nil {
				return err
			}
			defer func() { _ = st.Close() }()
			rep, err := memory.NewService(st).BuildReport(cmd.Context(), scope)
			if err != nil {
				return err
			}
			out := cmd.OutOrStdout()
			if asJSON {
				enc := json.NewEncoder(out)
				enc.SetIndent("", "  ")
				return enc.Encode(rep)
			}
			printMemoryReport(out, rep)
			return nil
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	cmd.Flags().StringVar(&scope, "scope", "", "List only this scope's memories")
	cmd.Flags().BoolVar(&asJSON, "json", false, "Print the report as JSON")
	return cmd
}

func printMemoryReport(out io.Writer, rep memory.Report) {
	fmt.Fprintf(out, "Memories: %d active", rep.Active)
	if rep.Proposed > 0 {
		fmt.Fprintf(out, ", %d awaiting review (soma inbox)", rep.Proposed)
	}
	if rep.Disabled > 0 {
		fmt.Fprintf(out, ", %d switched off", rep.Disabled)
	}
	if rep.Retired > 0 {
		fmt.Fprintf(out, ", %d retired", rep.Retired)
	}
	fmt.Fprintln(out)

	fmt.Fprintf(out, "\n%-24s %5s %10s %9s %8s\n", "Runs", "count", "you applied", "checked", "failing")
	row := func(label string, t memory.Tally) {
		fmt.Fprintf(out, "%-24s %5d %10d %9d %8d\n", label, t.Runs, t.AppliedByOperator, t.Checked, t.Failing)
	}
	row("with memory in prompt", rep.WithMemory)
	row("without", rep.WithoutMemory)
	fmt.Fprintln(out, "Counts from ordinary use, not a controlled comparison.")
	fmt.Fprintln(out, `"checked": a test, build or oracle passed after the run's last change.`)

	var unused []memory.MemoryUse
	printed := false
	for _, m := range rep.Memories {
		if m.Tally.Runs == 0 {
			unused = append(unused, m)
			continue
		}
		if !printed {
			fmt.Fprintf(out, "\n%-5s %-8s %-8s %-11s %s\n", "runs", "checked", "failing", "last used", "memory")
			printed = true
		}
		fmt.Fprintf(out, "%-5d %-8d %-8d %-11s %s\n", m.Tally.Runs, m.Tally.Checked, m.Tally.Failing,
			time.Unix(m.LastUsed, 0).Format("2006-01-02"), memoryLabel(m))
	}
	if len(unused) > 0 {
		fmt.Fprintf(out, "\nNever in a prompt (%d):\n", len(unused))
		for _, m := range unused {
			fmt.Fprintf(out, "  %s\n", memoryLabel(m))
		}
	}
	if len(rep.Memories) == 0 {
		fmt.Fprintln(out, "\nNothing remembered yet. Add a note with: soma memory add --content \"...\"")
		return
	}
	fmt.Fprintln(out, "\nSee the runs behind one memory with: soma memory why <id>")
}

func memoryLabel(m memory.MemoryUse) string {
	state := ""
	switch {
	case m.Node.ValidTo != nil:
		state = " (retired)"
	case m.Node.Status != "active":
		state = " (" + m.Node.Status + ")"
	case !m.Node.Enabled:
		state = " (off)"
	}
	return fmt.Sprintf("[%s] %s/%s%s: %s", m.Node.ID, m.Node.Scope, m.Node.Kind, state, oneLineTrunc(m.Node.Content, 90))
}

// newMemoryWhyCmd lists the runs one memory was used in.
func newMemoryWhyCmd() *cobra.Command {
	var dir string
	cmd := &cobra.Command{
		Use:   "why <memory_id>",
		Short: "Show the runs whose prompt contained one memory and how each ended",
		Args:  cobra.ExactArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			absDir, err := filepath.Abs(dir)
			if err != nil {
				return err
			}
			st, err := openStore(absDir)
			if err != nil {
				return err
			}
			defer func() { _ = st.Close() }()
			rep, err := memory.NewService(st).BuildReport(cmd.Context(), "")
			if err != nil {
				return err
			}
			id := strings.TrimSpace(args[0])
			out := cmd.OutOrStdout()
			for _, m := range rep.Memories {
				if m.Node.ID != id {
					continue
				}
				fmt.Fprintf(out, "%s\n  trust=%s added=%s\n", memoryLabel(m), m.Node.TrustTier,
					time.Unix(m.Node.IngestedAt, 0).Format("2006-01-02"))
				if m.Node.ProvenanceStepID != "" {
					fmt.Fprintf(out, "  written during step %s\n", m.Node.ProvenanceStepID)
				}
				if len(m.Uses) == 0 {
					fmt.Fprintln(out, "It has not been in any run's prompt yet.")
					return nil
				}
				fmt.Fprintf(out, "In the prompt of %d run(s):\n", len(m.Uses))
				for _, u := range m.Uses {
					end := u.Status
					if u.Verification != "" {
						end += ", " + u.Verification
					}
					if u.AppliedByOperator {
						end += ", applied by you"
					}
					match := "always included"
					if u.Cosine > 0 {
						match = fmt.Sprintf("match %.2f", u.Cosine)
					}
					fmt.Fprintf(out, "  %s  %s  [%s; %s]\n    %s\n", time.Unix(u.At, 0).Format("2006-01-02"), u.RunID, end, match, oneLineTrunc(u.Goal, 90))
				}
				return nil
			}
			return fmt.Errorf("no memory with id %q (list them with: soma memory report)", id)
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	return cmd
}
