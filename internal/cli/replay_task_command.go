package cli

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"path/filepath"
	"strings"
	"time"

	"github.com/spf13/cobra"

	"github.com/ra1ncandy/soma/internal/sandbox"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/trial"
)

// sandboxRunner runs a replay task's check the way the agent's exec tool would: /bin/sh -c in
// the OS sandbox, without network. With no sandbox backend it fails closed.
func sandboxRunner() trial.Runner {
	sbx := sandbox.NewManager()
	return func(ctx context.Context, dir, command string, timeout time.Duration) (int, string, error) {
		res, err := sbx.Exec(ctx, sandbox.ExecSpec{
			WorkspaceDir: dir,
			Command:      "/bin/sh",
			Args:         []string{"-c", command},
			Timeout:      timeout,
		})
		if errors.Is(err, sandbox.ErrCommandTimeout) {
			return -1, string(res.Combined), nil
		}
		if err != nil {
			return 0, "", err
		}
		return res.ExitCode, string(res.Combined), nil
	}
}

func newReplayTaskCmd() *cobra.Command {
	root := &cobra.Command{
		Use:   "replay-task",
		Short: "Build and check replay tasks: this project's own benchmark, made from accepted runs",
		Long: "A replay task freezes a run you accepted: the tree it started from, its goal, and a test or build\n" +
			"command that failed before the change and passes after it. Building and verifying tasks makes no\n" +
			"model calls. See docs/rfcs/0003-proven-memory.md.",
	}

	var buildDir string
	var buildUnreviewed bool
	buildCmd := &cobra.Command{
		Use:   "build",
		Short: "Create tasks from finished runs that were accepted and have a usable check",
		RunE: func(cmd *cobra.Command, _ []string) error {
			st, err := openStoreAt(buildDir)
			if err != nil {
				return err
			}
			defer func() { _ = st.Close() }()
			rep, err := trial.Build(cmd.Context(), st, trial.BuildOptions{IncludeUnreviewed: buildUnreviewed})
			if err != nil {
				return err
			}
			out := cmd.OutOrStdout()
			fmt.Fprintf(out, "Looked at %d branches, built %d replay tasks.\n", rep.Considered, len(rep.Built))
			for _, t := range rep.Built {
				fmt.Fprintf(out, "  %s  %s  check: %s\n", t.ID, t.Acceptance, oneLine(t.CheckCommand, 80))
			}
			for _, reason := range []string{trial.SkipExists, trial.SkipNotDone, trial.SkipNotAccepted, trial.SkipNoChange, trial.SkipNoCheck, trial.SkipNoTrees} {
				if n := rep.Skipped[reason]; n > 0 {
					fmt.Fprintf(out, "  skipped %d: %s\n", n, reason)
				}
			}
			if len(rep.Built) > 0 {
				fmt.Fprintln(out, "Run `soma replay-task verify --all` to check which of them tell the change apart.")
			}
			return nil
		},
	}
	buildCmd.Flags().StringVar(&buildDir, "dir", ".", "Project directory")
	buildCmd.Flags().BoolVar(&buildUnreviewed, "include-unreviewed", false, "Also take completed runs nobody reviewed (their checks are the run's own, unreviewed work)")

	var listDir string
	var listJSON bool
	listCmd := &cobra.Command{
		Use:   "list",
		Short: "List replay tasks and whether their checks discriminate",
		RunE: func(cmd *cobra.Command, _ []string) error {
			st, err := openStoreAt(listDir)
			if err != nil {
				return err
			}
			defer func() { _ = st.Close() }()
			tasks, err := st.ListReplayTasks(cmd.Context(), "")
			if err != nil {
				return err
			}
			out := cmd.OutOrStdout()
			if listJSON {
				enc := json.NewEncoder(out)
				enc.SetIndent("", "  ")
				return enc.Encode(tasks)
			}
			counts := map[string]int{}
			for _, t := range tasks {
				counts[t.Status]++
			}
			fmt.Fprintf(out, "Replay tasks: %d (%d ready, %d unverified, %d rejected)\n",
				len(tasks), counts[store.ReplayTaskReady], counts[store.ReplayTaskUnverified], counts[store.ReplayTaskRejected])
			for _, t := range tasks {
				fmt.Fprintf(out, "  %s  %-10s  %-12s  %s\n      check: %s\n", t.ID, t.Status, t.Acceptance, oneLine(t.Goal, 70), oneLine(t.CheckCommand, 90))
				var bl trial.Baseline
				if t.Status == store.ReplayTaskRejected && json.Unmarshal([]byte(t.BaselineJSON), &bl) == nil && bl.Reason != "" {
					fmt.Fprintf(out, "      rejected: %s\n", bl.Reason)
				}
			}
			return nil
		},
	}
	listCmd.Flags().StringVar(&listDir, "dir", ".", "Project directory")
	listCmd.Flags().BoolVar(&listJSON, "json", false, "Print the tasks as JSON")

	var verifyDir string
	var verifyAll bool
	var verifyTimeout time.Duration
	verifyCmd := &cobra.Command{
		Use:   "verify [task_id...]",
		Short: "Run each task's check on its starting tree and its accepted tree, in the sandbox",
		RunE: func(cmd *cobra.Command, args []string) error {
			st, err := openStoreAt(verifyDir)
			if err != nil {
				return err
			}
			defer func() { _ = st.Close() }()
			ids := args
			if verifyAll {
				tasks, err := st.ListReplayTasks(cmd.Context(), "")
				if err != nil {
					return err
				}
				ids = ids[:0]
				for _, t := range tasks {
					ids = append(ids, t.ID)
				}
			}
			if len(ids) == 0 {
				return errors.New("name a task id, or pass --all")
			}
			out := cmd.OutOrStdout()
			runner := sandboxRunner()
			ready := 0
			for _, id := range ids {
				task, bl, err := trial.Verify(cmd.Context(), st, id, runner, verifyTimeout)
				if err != nil {
					fmt.Fprintf(out, "  %s  error: %v\n", id, err)
					continue
				}
				if task.Status == store.ReplayTaskReady {
					ready++
					fmt.Fprintf(out, "  %s  ready     fails before (exit %d), passes after\n", id, bl.BaseExit)
				} else {
					fmt.Fprintf(out, "  %s  rejected  %s (before: exit %d, after: exit %d)\n", id, bl.Reason, bl.BaseExit, bl.AcceptedExit)
				}
			}
			fmt.Fprintf(out, "%d of %d tasks are ready.\n", ready, len(ids))
			return nil
		},
	}
	verifyCmd.Flags().StringVar(&verifyDir, "dir", ".", "Project directory")
	verifyCmd.Flags().BoolVar(&verifyAll, "all", false, "Verify every task")
	verifyCmd.Flags().DurationVar(&verifyTimeout, "timeout", trial.DefaultCheckTimeout, "Time limit for one run of a check")

	root.AddCommand(buildCmd, listCmd, verifyCmd)
	return root
}

func openStoreAt(dir string) (*store.Store, error) {
	abs, err := filepath.Abs(dir)
	if err != nil {
		return nil, err
	}
	return openStore(abs)
}

func oneLine(s string, max int) string {
	s = strings.Join(strings.Fields(s), " ")
	if r := []rune(s); len(r) > max {
		return string(r[:max]) + "…"
	}
	return s
}
