package cli

import (
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/spf13/cobra"

	"github.com/ra1ncandy/soma/internal/dag"
	"github.com/ra1ncandy/soma/internal/embed"
	"github.com/ra1ncandy/soma/internal/oracle"
	"github.com/ra1ncandy/soma/internal/replay"
	"github.com/ra1ncandy/soma/internal/sandbox"
	"github.com/ra1ncandy/soma/internal/shadow"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/vmem"
)

func configureEmbedderFromEnv(exec *dag.Executor) {
	if exec == nil {
		return
	}
	model := strings.TrimSpace(os.Getenv("SOMA_EMBED_MODEL"))
	baseURL := strings.TrimSpace(os.Getenv("SOMA_EMBED_URL"))
	if model == "" && baseURL == "" {
		return
	}
	if baseURL == "" {
		baseURL = strings.TrimSpace(os.Getenv("SOMA_API_BASE"))
		if baseURL == "" {
			baseURL = "http://127.0.0.1:11434/v1"
		}
	}
	if model == "" {
		model = "qwen3-embedding:0.6b"
	}
	apiKey := strings.TrimSpace(os.Getenv("SOMA_EMBED_KEY"))
	if apiKey == "" {
		apiKey = strings.TrimSpace(os.Getenv("SOMA_API_KEY"))
	}
	exec.SetEmbedder(embed.NewOpenAICompatEmbedder(baseURL, apiKey, model, embed.DefaultMatryoshkaDims))
}

func newShadowCmd() *cobra.Command {
	shCmd := &cobra.Command{
		Use:   "shadow",
		Short: "Run and format the deterministic Suite B6 kernel conformance gauntlet (scripted provider, no LLM)",
	}

	var dir, baselinePath, outMD, outJSON string
	runCmd := &cobra.Command{
		Use:   "run",
		Short: "Run all 4 scenarios with each kernel mechanism enabled and disabled, and print/write the scorecard",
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

			var base *shadow.BaselineMetrics
			if strings.TrimSpace(baselinePath) != "" {
				base, err = shadow.LoadBaselineJSON(baselinePath)
				if err != nil {
					return err
				}
			}

			rep, err := shadow.NewRunner(st, sandbox.NewManager(), CurrentVersion()).RunGauntlet(cmd.Context(), base)
			if err != nil {
				return err
			}

			if outMD != "" || outJSON != "" {
				if err := shadow.WriteReport(rep, outMD, outJSON); err != nil {
					return err
				}
			}

			out := cmd.OutOrStdout()
			sc := rep.Scorecard
			fmt.Fprintf(out, "Conformance Gauntlet Complete (gate_passed=%v; scripted provider, no LLM)\n", sc.GatePassed)
			fmt.Fprintf(out, "  Verified with mechanism enabled:  %d/%d\n", sc.KernelVerified, sc.Tasks)
			fmt.Fprintf(out, "  Verified with mechanism disabled: %d/%d\n", sc.AblationVerified, sc.Tasks)
			fmt.Fprintf(out, "  Mechanisms load-bearing: %d/%d | Exact Replay: %.0f%%\n", sc.MechanismsLoadBearing, sc.Tasks, sc.ExactReplayPassRate)
			for _, t := range rep.Tasks {
				fmt.Fprintf(out, "  - %-18s [enabled=%-5v disabled=%-5v] branches=%d graveyard=%d replay=%v (%d steps)\n",
					t.ID, t.KernelVerified, t.AblationVerified, t.BranchesExplored, t.GraveyardEntries, t.ExactReplayVerified, t.ReplayStepsChecked)
			}
			if outMD != "" {
				fmt.Fprintf(out, "Wrote Markdown report: %s\n", outMD)
			}
			if outJSON != "" {
				fmt.Fprintf(out, "Wrote JSON report:     %s\n", outJSON)
			}
			if !rep.Scorecard.GatePassed {
				return errors.New("shadow gauntlet failed Suite B6 acceptance gate")
			}
			return nil
		},
	}
	runCmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory for shadow .soma store")
	runCmd.Flags().StringVar(&baselinePath, "baseline", "", "Optional JSON file of external telemetry to attach to the report (unverified, not scored)")
	runCmd.Flags().StringVar(&outMD, "out-md", "", "Optional output path for Markdown benchmark report")
	runCmd.Flags().StringVar(&outJSON, "out-json", "", "Optional output path for JSON benchmark report")

	var inJSON, repOutMD string
	reportCmd := &cobra.Command{
		Use:   "report",
		Short: "Render a Markdown Benchmark Report from a saved gauntlet JSON file",
		RunE: func(cmd *cobra.Command, _ []string) error {
			if strings.TrimSpace(inJSON) == "" {
				return errors.New("--json is required")
			}
			raw, err := os.ReadFile(inJSON)
			if err != nil {
				return err
			}
			var rep shadow.GauntletReport
			if err := json.Unmarshal(raw, &rep); err != nil {
				return err
			}
			if repOutMD != "" {
				if err := shadow.WriteReport(rep, repOutMD, ""); err != nil {
					return err
				}
				fmt.Fprintf(cmd.OutOrStdout(), "Rendered Markdown report -> %s\n", repOutMD)
				return nil
			}
			fmt.Fprint(cmd.OutOrStdout(), shadow.RenderMarkdown(rep))
			return nil
		},
	}
	reportCmd.Flags().StringVar(&inJSON, "json", "", "Saved GauntletReport JSON path")
	reportCmd.Flags().StringVar(&repOutMD, "out-md", "", "Optional output Markdown path (prints to stdout when omitted)")

	shCmd.AddCommand(runCmd, reportCmd)
	return shCmd
}

func newSearchCmd() *cobra.Command {
	var dir, goal, profileName string
	var useMock bool
	var maxBranches, maxTurns int

	cmd := &cobra.Command{
		Use:   "search",
		Short: "Execute bounded speculative branching search with Stall Breaker & Graveyard backtracking",
		RunE: func(cmd *cobra.Command, _ []string) error {
			if strings.TrimSpace(goal) == "" {
				return errors.New("--goal is required")
			}
			absDir, err := filepath.Abs(dir)
			if err != nil {
				return err
			}
			st, err := openStore(absDir)
			if err != nil {
				return err
			}
			defer func() { _ = st.Close() }()

			prof := selectProfile(profileName)
			prov, modelID, err := selectProvider(absDir, useMock)
			if err != nil {
				return err
			}
			accID, err := ensureModelAccount(cmd.Context(), st, modelID, !useMock)
			if err != nil {
				return err
			}

			sbx := sandbox.NewManager()
			vm := vmem.NewManager(st)
			tools := dag.NewSandboxedToolRunner(vm, sbx)
			exec := dag.NewExecutor(st, prov, tools, prof)
			exec.VM = vm
			configureEmbedderFromEnv(exec)
			exec.AccountIDs = []string{accID}
			exec.Verifier = oracle.NewVerifier(st, sbx)
			searcher := dag.NewBranchSearcher(exec)
			res, err := searcher.Search(cmd.Context(), dag.RunRequest{
				WorkspacePath: absDir,
				GoalSpec:      goal,
				Profile:       prof,
				AccountIDs:    []string{accID},
			}, dag.SearchConfig{
				MaxBranches:       maxBranches,
				MaxTurnsPerBranch: maxTurns,
				AnchorTurn:        1,
			})
			if err != nil {
				return err
			}

			out := cmd.OutOrStdout()
			fmt.Fprintf(out, "Branch Search Run=%s Completed=%v Winner=%s Graveyard=%d Turns=%d\n",
				res.RunID, res.Completed, res.WinningBranchID, res.GraveyardCount, res.TotalTurns)
			for _, att := range res.Attempts {
				fmt.Fprintf(out, "  - %-10s branch=%s status=%s turns=%d rollovers=%d passed=%v\n",
					att.Label, att.BranchID, att.Status, att.Turns, att.Rollovers, att.Passed)
			}
			if !res.Completed {
				return errors.New("branch search exhausted max-branches without passing verification")
			}
			return nil
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	cmd.Flags().StringVar(&goal, "goal", "", "Task goal specification")
	cmd.Flags().StringVar(&profileName, "profile", "worker", "Model profile (worker|frontier)")
	cmd.Flags().BoolVar(&useMock, "mock", false, "Use deterministic local simulation provider")
	cmd.Flags().IntVar(&maxBranches, "max-branches", 4, "Maximum branches to explore")
	cmd.Flags().IntVar(&maxTurns, "max-turns", 25, "Maximum turns per branch")
	return cmd
}

func newSwarmCmd() *cobra.Command {
	var dir, goal, profileName, modeStr string
	var subGoals []string
	var useMock bool
	var maxTurns int

	cmd := &cobra.Command{
		Use:   "swarm",
		Short: "Execute concurrent multi-agent cooperative or competitive swarm with Blackboard & 3-way worktree merge",
		RunE: func(cmd *cobra.Command, _ []string) error {
			if strings.TrimSpace(goal) == "" {
				return errors.New("--goal is required")
			}
			absDir, err := filepath.Abs(dir)
			if err != nil {
				return err
			}
			st, err := openStore(absDir)
			if err != nil {
				return err
			}
			defer func() { _ = st.Close() }()

			prof := selectProfile(profileName)
			prov, modelID, err := selectProvider(absDir, useMock)
			if err != nil {
				return err
			}
			accID, err := ensureModelAccount(cmd.Context(), st, modelID, !useMock)
			if err != nil {
				return err
			}
			// Allow concurrent worker leases on the active account for swarm parallelism.
			_ = st.UpsertAccount(cmd.Context(), store.Account{
				ID:            accID,
				Provider:      "swarm",
				ModelID:       modelID,
				BillingMode:   "subscription",
				MaxConcurrent: 8,
			})

			var tasks []dag.SwarmTask
			if len(subGoals) == 0 {
				tasks = []dag.SwarmTask{
					{Label: "worker-1", SubGoal: goal, MaxTurns: maxTurns},
					{Label: "worker-2", SubGoal: goal, MaxTurns: maxTurns},
				}
			} else {
				for i, raw := range subGoals {
					label := fmt.Sprintf("worker-%d", i+1)
					sg := raw
					if k, v, ok := strings.Cut(raw, ":"); ok && strings.TrimSpace(k) != "" && strings.TrimSpace(v) != "" {
						label = strings.TrimSpace(k)
						sg = strings.TrimSpace(v)
					}
					tasks = append(tasks, dag.SwarmTask{
						Label:    label,
						SubGoal:  sg,
						MaxTurns: maxTurns,
					})
				}
			}

			mode := dag.SwarmModeCooperative
			if strings.EqualFold(modeStr, "competitive") {
				mode = dag.SwarmModeCompetitive
			}

			sbx := sandbox.NewManager()
			vm := vmem.NewManager(st)
			tools := dag.NewSandboxedToolRunner(vm, sbx)
			exec := dag.NewExecutor(st, prov, tools, prof)
			exec.VM = vm
			configureEmbedderFromEnv(exec)
			exec.AccountIDs = []string{accID}
			exec.Verifier = oracle.NewVerifier(st, sbx)

			coord := dag.NewSwarmCoordinator(exec)
			res, runErr := coord.Run(cmd.Context(), dag.SwarmRequest{
				RunRequest: dag.RunRequest{
					WorkspacePath: absDir,
					GoalSpec:      goal,
					Profile:       prof,
					AccountIDs:    []string{accID},
				},
				Mode:             mode,
				Tasks:            tasks,
				DefaultMaxTurns:  maxTurns,
				CancelOnFirstWin: mode == dag.SwarmModeCompetitive,
			})

			out := cmd.OutOrStdout()
			fmt.Fprintf(out, "Swarm Run=%s Mode=%s Completed=%v Winner=%s Blackboard=%d Graveyard=%d Turns=%d\n",
				res.RunID, res.Mode, res.Completed, res.WinningBranchID, res.BlackboardNotices, res.GraveyardCount, res.TotalTurns)
			for _, w := range res.Workers {
				fmt.Fprintf(out, "  - %-14s branch=%s status=%s turns=%d passed=%v\n",
					w.Label, w.BranchID, w.Status, w.Turns, w.Passed)
			}
			if len(res.MergeReport.AddedFiles) > 0 || len(res.MergeReport.ModifiedFiles) > 0 || len(res.MergeReport.ThreeWayMerged) > 0 {
				fmt.Fprintf(out, "  Merged: added=%v modified=%v three_way=%v\n",
					res.MergeReport.AddedFiles, res.MergeReport.ModifiedFiles, res.MergeReport.ThreeWayMerged)
			}
			return runErr
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	cmd.Flags().StringVar(&goal, "goal", "", "Overall swarm goal specification")
	cmd.Flags().StringSliceVar(&subGoals, "subgoal", nil, "Worker sub-goal (format 'label:sub-goal text', repeatable)")
	cmd.Flags().StringVar(&modeStr, "mode", "cooperative", "Swarm mode (cooperative|competitive)")
	cmd.Flags().StringVar(&profileName, "profile", "worker", "Model profile (worker|frontier)")
	cmd.Flags().BoolVar(&useMock, "mock", false, "Use deterministic local simulation provider")
	cmd.Flags().IntVar(&maxTurns, "max-turns", 30, "Maximum turns per worker")
	return cmd
}

func newExportTrajectoriesCmd() *cobra.Command {
	var dir, runID, format, outPath string
	var verifiedOnly, requireContract bool

	cmd := &cobra.Command{
		Use:   "export-trajectories",
		Short: "Export oracle-verified SFT trajectories or contrastive DPO/GRPO preference pairs as JSONL",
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

			rep := replay.NewReplayer(st)
			opts := replay.ExportOptions{
				RunID:           runID,
				VerifiedOnly:    verifiedOnly,
				RequireContract: requireContract,
			}

			var raw []byte
			var count int
			switch strings.ToLower(strings.TrimSpace(format)) {
			case "dpo", "grpo", "preference":
				pairs, err := rep.ExportDPO(cmd.Context(), opts)
				if err != nil {
					return err
				}
				count = len(pairs)
				raw, err = replay.EncodeJSONL(pairs)
				if err != nil {
					return err
				}
			default:
				examples, err := rep.ExportSFT(cmd.Context(), opts)
				if err != nil {
					return err
				}
				count = len(examples)
				raw, err = replay.EncodeJSONL(examples)
				if err != nil {
					return err
				}
			}

			if strings.TrimSpace(outPath) != "" {
				if err := os.WriteFile(outPath, raw, 0o644); err != nil {
					return err
				}
				fmt.Fprintf(cmd.OutOrStdout(), "Exported %d %s trajectory record(s) -> %s\n", count, strings.ToUpper(format), outPath)
				return nil
			}
			_, _ = cmd.OutOrStdout().Write(raw)
			return nil
		},
	}
	cmd.Flags().StringVar(&dir, "dir", ".", "Workspace directory")
	cmd.Flags().StringVar(&runID, "run-id", "", "Optional specific run ID (exports all runs when empty)")
	cmd.Flags().StringVar(&format, "format", "sft", "Export format (sft|dpo)")
	cmd.Flags().StringVar(&outPath, "out", "", "Optional output .jsonl file path (prints to stdout when empty)")
	cmd.Flags().BoolVar(&verifiedOnly, "verified-only", true, "Only export completed branches passing required verification oracles")
	cmd.Flags().BoolVar(&requireContract, "require-contract", false, "Require at least one attached external verification contract")
	return cmd
}
