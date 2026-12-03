package cli

import (
	"context"
	"fmt"
	"os"
	"path/filepath"
	"strings"

	"github.com/spf13/cobra"

	"github.com/ra1ncandy/soma/internal/dag"
	"github.com/ra1ncandy/soma/internal/desktop"
	"github.com/ra1ncandy/soma/internal/mcp"
	"github.com/ra1ncandy/soma/internal/sandbox"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/vmem"
	"github.com/ra1ncandy/soma/internal/workspace"
)

func attachSessionMCP(ctx context.Context, wsDir string, enableBrowser, enableDesktop bool, tools *dag.LocalToolRunner) (*mcp.Manager, error) {
	var endpoints []mcp.ServerEndpoint
	if configured, err := mcp.LoadServerEndpoints(wsDir); err == nil {
		for _, ep := range configured {
			if ep.IsEnabled() {
				endpoints = append(endpoints, ep)
			}
		}
	}
	if enableDesktop {
		dm := desktop.NewManager()
		st, running, err := dm.Status(ctx, wsDir)
		if err != nil {
			return nil, err
		}
		if !running {
			st, err = dm.Start(ctx, desktop.Config{WorkspaceDir: wsDir})
			if err != nil {
				return nil, fmt.Errorf("start isolated desktop: %w", err)
			}
			fmt.Printf("[desktop] started %s — watch live at %s\n", st.ContainerName, st.NoVNCURL())
		}
		endpoints = append(endpoints, dm.MCPEndpoints(st, enableBrowser)...)
	} else if enableBrowser {
		endpoints = append(endpoints, mcp.PlaywrightPreset("", true))
	}

	if len(endpoints) == 0 {
		return nil, nil
	}
	mgr := mcp.NewManager()
	if err := mgr.ConnectAll(ctx, endpoints); err != nil {
		_ = mgr.Close()
		return nil, err
	}
	cat := mcp.NewEpochCatalog()
	mgr.PopulateCatalog(cat)
	tools.MCPManager = mgr
	tools.MCPCatalog = cat
	return mgr, nil
}

// shouldApplyAsk decides whether `soma ask` applies the isolated branch workspace to the project.
// "on-stop" (default) applies whatever the agent produced whenever the run ends without a pending
// human decision — a budget-exhausted, stalled or failed run must not silently discard all of its
// work. Runs suspended for an approval or a crash reconciliation are never applied: an action is
// still waiting on the operator. "completed" applies only finished runs; "never" never applies.
func shouldApplyAsk(mode string, status dag.BranchStatus) bool {
	switch mode {
	case "never":
		return false
	case "completed":
		return status == dag.StatusCompleted
	default:
		return status != dag.StatusSuspendedApproval && status != dag.StatusSuspendedReconcile
	}
}

// completionGuardEnabled reads SOMA_COMPLETION_GUARD: on unless set to 0, false, off or no.
func completionGuardEnabled(setting string) bool {
	switch strings.ToLower(strings.TrimSpace(setting)) {
	case "0", "false", "off", "no":
		return false
	}
	return true
}

func newAskCmd() *cobra.Command {
	var applyMode string
	var wsDir, profileName, guiModel string
	var useMock, enableBrowser, enableDesktop bool
	var maxTurns int

	cmd := &cobra.Command{
		Use:   "ask <prompt>",
		Short: "Zero-ceremony one-shot task execution with auto-init and optional --browser / --desktop",
		Args:  cobra.MinimumNArgs(1),
		RunE: func(cmd *cobra.Command, args []string) error {
			goal := strings.Join(args, " ")
			absWS, err := filepath.Abs(wsDir)
			if err != nil {
				return err
			}
			st, err := store.Open(filepath.Join(absWS, ".soma"))
			if err != nil {
				return err
			}
			defer func() { _ = st.Close() }()

			prov, modelID, err := selectProvider(absWS, useMock)
			if err != nil {
				return err
			}
			accID, err := ensureModelAccount(cmd.Context(), st, modelID, !useMock)
			if err != nil {
				return err
			}
			tools := dag.NewSandboxedToolRunner(vmem.NewManager(st), sandbox.NewManager())
			// Ends the run's background jobs and removes its private /tmp when the command returns.
			defer func() { _ = tools.Close() }()
			mcpMgr, err := attachSessionMCP(cmd.Context(), absWS, enableBrowser, enableDesktop, tools)
			if err != nil {
				return err
			}
			if mcpMgr != nil {
				defer func() { _ = mcpMgr.Close() }()
			}

			execDag := dag.NewExecutor(st, prov, tools, selectProfile(profileName))
			execDag.AccountIDs = []string{accID}
			// SOMA_EMBED_URL / SOMA_EMBED_MODEL: semantic memory retrieval instead of the built-in one.
			configureEmbedderFromEnv(execDag)
			// A one-shot work order has nobody to answer a status report: a reply that leaves work
			// open is sent back once instead of ending the run. SOMA_COMPLETION_GUARD=0 turns it off.
			execDag.CompletionGuard = completionGuardEnabled(os.Getenv("SOMA_COMPLETION_GUARD"))
			// Offer the tools a one-shot run can use: every definition is paid for on every call.
			execDag.ToolSet = dag.WorkOrderTools(dag.WorkOrderOptions{
				Browser: enableBrowser,
				Desktop: enableDesktop,
				MCP:     mcpMgr != nil,
				Skills:  dag.HasSkills(absWS, st.SomaDir()),
			})
			if gm := resolveGUIModel(guiModel); gm != "" {
				execDag.GUIConfig = &dag.GUISubagentConfig{Provider: prov, ModelID: gm, MCPManager: mcpMgr}
			}

			_, brID, err := execDag.StartRun(cmd.Context(), dag.RunRequest{
				Title:         "ask",
				WorkspacePath: absWS,
				GoalSpec:      goal,
				AccountIDs:    []string{accID},
			})
			if err != nil {
				return err
			}
			res, runErr := execDag.ExecuteBranch(cmd.Context(), brID, maxTurns)
			status := dag.StatusFailed
			if res != nil {
				status = res.Status
			}
			if shouldApplyAsk(applyMode, status) {
				if br, bErr := st.GetBranch(context.WithoutCancel(cmd.Context()), brID); bErr == nil && br.WorkspaceDir != "" && br.WorkspaceDir != absWS {
					rep, applyErr := execDag.Workspace.ApplyBranchWorkspace(context.WithoutCancel(cmd.Context()), absWS, br.WorkspaceDir)
					switch {
					case applyErr != nil:
						fmt.Fprintf(os.Stderr, "warning: changes were NOT applied to %s: %v\n  branch workspace kept at %s\n", absWS, applyErr, br.WorkspaceDir)
					case status != dag.StatusCompleted && len(rep.AddedFiles)+len(rep.ModifiedFiles)+len(rep.DeletedFiles) > 0:
						fmt.Fprintf(os.Stderr, "note: the run stopped with status %s; its partial changes were applied to %s (rewind with: soma rewind <step_id>)\n", status, absWS)
					}
					if applyErr == nil {
						_ = workspace.RecordApplied(context.WithoutCancel(cmd.Context()), st, br, store.OutcomeSourceAuto, string(status), rep)
					}
				}
			} else if res != nil && status != dag.StatusCompleted {
				fmt.Fprintf(os.Stderr, "note: the run stopped with status %s; changes were left in the branch workspace (soma web → Review Diff, or rerun with --apply on-stop)\n", status)
			}
			if runErr != nil {
				return runErr
			}
			if res.FinalSummary != "" {
				fmt.Println(res.FinalSummary)
			} else {
				fmt.Printf("status=%s turns=%d\n", res.Status, res.TurnsExecuted)
			}
			// On stderr: stdout is the answer and may be piped.
			if line := attestationLine(context.WithoutCancel(cmd.Context()), st, brID, res); line != "" {
				fmt.Fprintln(os.Stderr, "note: "+line)
			}
			return nil
		},
	}
	cmd.Flags().StringVar(&wsDir, "dir", ".", "Workspace directory (auto-initializes .soma/)")
	cmd.Flags().StringVar(&profileName, "profile", "worker", "Model profile (worker | frontier | research)")
	cmd.Flags().StringVar(&guiModel, "gui-model", "", "Optional fast vision model for browser_task / desktop_task subagent (or SOMA_GUI_MODEL)")
	cmd.Flags().BoolVar(&useMock, "mock", false, "Use offline MockProvider")
	cmd.Flags().BoolVar(&enableBrowser, "browser", false, "Attach @playwright/mcp browser automation")
	cmd.Flags().BoolVar(&enableDesktop, "desktop", false, "Attach isolated Docker desktop (Xvfb + XFCE + noVNC + AT-SPI2)")
	cmd.Flags().IntVar(&maxTurns, "max-turns", 40, "Maximum turns")
	cmd.Flags().StringVar(&applyMode, "apply", "on-stop", "Apply the branch workspace to the project: on-stop (whenever the run ends without a pending approval), completed, never")
	return cmd
}

func newChatCmd() *cobra.Command {
	var wsDir, profileName, guiModel, resumeID string
	var useMock, enableBrowser, enableDesktop, continueLast bool
	var maxTurns int

	cmd := &cobra.Command{
		Use:   "chat",
		Short: "Interactive REPL for everyday tasks with auto-init, memory, and optional --browser / --desktop",
		RunE: func(cmd *cobra.Command, _ []string) error {
			absWS, err := filepath.Abs(wsDir)
			if err != nil {
				return err
			}
			st, err := store.Open(filepath.Join(absWS, ".soma"))
			if err != nil {
				return err
			}
			defer func() { _ = st.Close() }()

			prov, modelID, err := selectProvider(absWS, useMock)
			if err != nil {
				return err
			}
			accID, err := ensureModelAccount(cmd.Context(), st, modelID, !useMock)
			if err != nil {
				return err
			}
			tools := dag.NewSandboxedToolRunner(vmem.NewManager(st), sandbox.NewManager())
			mcpMgr, err := attachSessionMCP(cmd.Context(), absWS, enableBrowser, enableDesktop, tools)
			if err != nil {
				return err
			}
			if mcpMgr != nil {
				defer func() { _ = mcpMgr.Close() }()
			}

			execDag := dag.NewExecutor(st, prov, tools, selectProfile(profileName))
			execDag.AccountIDs = []string{accID}
			// SOMA_EMBED_URL / SOMA_EMBED_MODEL: semantic memory retrieval instead of the built-in one.
			configureEmbedderFromEnv(execDag)
			if gm := resolveGUIModel(guiModel); gm != "" {
				execDag.GUIConfig = &dag.GUISubagentConfig{Provider: prov, ModelID: gm, MCPManager: mcpMgr}
			}

			out := cmd.OutOrStdout()
			streamed := false
			// Stream model text as it arrives (any streaming provider).
			execDag.OnDelta = func(_, text string) { streamed = true; fmt.Fprint(out, text) }
			fmt.Fprintf(out, "soma chat (model=%s workspace=%s browser=%v desktop=%v) — /help for commands\n", modelID, absWS, enableBrowser, enableDesktop)
			sess := &chatSession{st: st, ex: execDag, ws: absWS, accID: accID, modelID: modelID, maxTurns: maxTurns, out: out, streamed: &streamed}
			if err := sess.resumeAtStart(cmd.Context(), resumeID, continueLast); err != nil {
				return err
			}
			err = sess.loop(cmd.Context(), cmd.InOrStdin())
			if sess.branchID != "" {
				fmt.Fprintf(out, "\nContinue this conversation later with: soma chat --resume %s\n", sess.branchID)
			}
			return err
		},
	}
	cmd.Flags().StringVar(&wsDir, "dir", ".", "Workspace directory (auto-initializes .soma/)")
	cmd.Flags().StringVar(&profileName, "profile", "worker", "Model profile (worker | frontier | research)")
	cmd.Flags().StringVar(&guiModel, "gui-model", "", "Optional fast vision model for GUI subagent (or SOMA_GUI_MODEL)")
	cmd.Flags().BoolVar(&useMock, "mock", false, "Use offline MockProvider")
	cmd.Flags().BoolVar(&enableBrowser, "browser", false, "Attach @playwright/mcp browser automation")
	cmd.Flags().BoolVar(&enableDesktop, "desktop", false, "Attach isolated Docker desktop")
	cmd.Flags().IntVar(&maxTurns, "max-turns", 60, "Maximum turns per message")
	cmd.Flags().BoolVarP(&continueLast, "continue", "c", false, "Continue the most recent conversation in this workspace")
	cmd.Flags().StringVar(&resumeID, "resume", "", "Continue the conversation with this branch id (see /sessions)")
	cmd.MarkFlagsMutuallyExclusive("continue", "resume")
	return cmd
}

func resolveGUIModel(flagVal string) string {
	if s := strings.TrimSpace(flagVal); s != "" {
		return s
	}
	return strings.TrimSpace(os.Getenv("SOMA_GUI_MODEL"))
}
