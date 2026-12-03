package cli

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"

	"github.com/spf13/cobra"

	"github.com/ra1ncandy/soma/internal/arena"
	"github.com/ra1ncandy/soma/internal/dag"
)

func newArenaCmd() *cobra.Command {
	root := &cobra.Command{Use: "arena", Short: "Measured head-to-head runs of soma against other agent harnesses"}
	var (
		taskIDs, tier, contestants, baseURL, model, keyEnv, somaBin, hermesBin, hermesHome, outDir string
		repeats, wallMinutes                                                                       int
		capUSD, priceIn, priceCached, priceOut, priceCacheWrite                                    float64
		keep                                                                                       bool
		somaEnv                                                                                    []string
		hermesEffort, serviceTier                                                                  string
		osworldDir                                                                                 string
		hermesUncontained                                                                          bool
		memoryMax                                                                                  string
		limit, perCategory, jobs                                                                   int
		packDirs                                                                                   []string
		categories                                                                                 string
		resume                                                                                     bool
	)
	run := &cobra.Command{
		Use:   "run",
		Short: "Run every contestant on the same tasks, same model and same budgets; write a measured report",
		RunE: func(cmd *cobra.Command, _ []string) error {
			if baseURL == "" || model == "" {
				return errors.New("--base-url and --model are required")
			}
			if capUSD <= 0 {
				return errors.New("--spend-cap-usd is required and must be positive")
			}
			key := os.Getenv(keyEnv)
			if key == "" {
				return fmt.Errorf("set the API key in $%s (it is injected by the proxy; contestants never see it)", keyEnv)
			}
			memoryNote := "Each contestant's process tree is limited to " + memoryMax + " of memory (no swap)."
			if strings.TrimSpace(memoryMax) == "" {
				memoryNote = "No memory cap was applied to contestants."
			} else if !arena.MemoryCapAvailable() {
				memoryMax = ""
				memoryNote = "No memory cap was applied to contestants: this machine has no systemd user session that accepts transient scopes."
				fmt.Fprintln(cmd.ErrOrStderr(), "warning: --contestant-memory-max cannot be enforced here (no usable systemd user session); contestants run without a memory cap")
			}
			tasks, err := selectArenaTasks(taskSelection{Tier: tier, IDs: taskIDs, OSWorldDir: osworldDir, Packs: packDirs,
				Categories: categories, PerCategory: perCategory, Limit: limit})
			if err != nil {
				return err
			}
			if jobs < 1 {
				jobs = 1
			}
			if somaBin == "" {
				exe, err := os.Executable()
				if err != nil {
					return err
				}
				somaBin = exe
			}
			var cs []arena.Contestant
			for _, name := range strings.Split(contestants, ",") {
				switch strings.TrimSpace(name) {
				case "soma":
					for _, kv := range somaEnv {
						k, _, ok := strings.Cut(kv, "=")
						if u := strings.ToUpper(k); !ok || !strings.HasPrefix(u, "SOMA_") || strings.Contains(u, "KEY") {
							return fmt.Errorf("--soma-env %q: want SOMA_NAME=value, and never a credential", kv)
						}
					}
					cs = append(cs, arena.SomaContestant{Bin: somaBin, Env: somaEnv})
				case "hermes":
					if hermesBin == "" {
						return errors.New("--hermes-bin is required for the hermes contestant")
					}
					cs = append(cs, arena.HermesContestant{Bin: hermesBin, BaseHome: hermesHome, ReasoningEffort: hermesEffort, Uncontained: hermesUncontained})
				default:
					return fmt.Errorf("unknown contestant %q (soma, hermes)", name)
				}
			}
			proxy, err := arena.NewProxy(baseURL, key, arena.Price{Input: priceIn, Cached: priceCached, CacheWrite: priceCacheWrite, Output: priceOut}, capUSD)
			if err != nil {
				return err
			}
			defer func() { _ = proxy.Close() }()
			proxy.SetServiceTier(serviceTier)
			out := cmd.OutOrStdout()
			// Every result is appended to results.jsonl as it is graded, so an interrupted run
			// loses nothing it paid for and --resume can pick it up.
			if err := os.MkdirAll(outDir, 0o755); err != nil {
				return err
			}
			journalPath := filepath.Join(outDir, "results.jsonl")
			var prior []arena.Result
			if resume {
				if raw, err := os.ReadFile(journalPath); err == nil {
					for _, line := range strings.Split(string(raw), "\n") {
						var res arena.Result
						if strings.TrimSpace(line) != "" && json.Unmarshal([]byte(line), &res) == nil && res.Task != "" {
							prior = append(prior, res)
						}
					}
				}
				fmt.Fprintf(out, "resuming: %d attempt(s) already recorded in %s\n", len(prior), journalPath)
			} else if _, err := os.Stat(journalPath); err == nil {
				return fmt.Errorf("%s already holds results; pass --resume to continue that run or choose another --out", journalPath)
			}
			for _, res := range prior {
				proxy.AddPriorSpend(res.Usage.CostUSD)
			}
			journal, err := os.OpenFile(journalPath, os.O_APPEND|os.O_CREATE|os.O_WRONLY, 0o644)
			if err != nil {
				return err
			}
			defer func() { _ = journal.Close() }()
			runner := &arena.Runner{
				Done: prior,
				OnResult: func(res arena.Result) {
					if line, err := json.Marshal(res); err == nil {
						_, _ = journal.Write(append(line, '\n'))
					}
				},
				Proxy:       proxy,
				Config:      arena.RunConfig{ProxyBaseURL: proxy.BaseURL(), Model: model, WallClock: time.Duration(wallMinutes) * time.Minute, MemoryMax: memoryMax, Anthropic: proxy.AnthropicUpstream()},
				Contestants: cs,
				Tasks:       tasks,
				Repeats:     repeats,
				Jobs:        jobs,
				Log:         func(s string) { fmt.Fprintln(out, s) },
				KeepDir:     keepDir(keep, outDir),
			}
			results, runErr := runner.Run(cmd.Context())
			versions := map[string]string{}
			for _, c := range cs {
				versions[c.Name()] = c.Version()
			}
			host := ""
			if u, err := url.Parse(baseURL); err == nil {
				host = u.Host
			}
			ids := make([]string, len(tasks))
			packTasks := 0
			for i, t := range tasks {
				ids[i] = t.ID
				if t.PackDir != "" {
					packTasks++
				}
			}
			rep := arena.Report{
				GeneratedAt: time.Now(), Model: model, Upstream: host, Tasks: ids, Repeats: repeats,
				Summaries: arena.Summarize(results, versions), Results: results,
				Notes: []string{
					"Both contestants reach the model only through the arena proxy, which counts calls, tokens and cost and enforces each task's call budget and the run's spend cap. Provider credentials are stripped from their environments.",
					"Both receive the same goal text; graders are held out and run after the contestant exits.",
					"soma runs `soma ask` (OS-sandboxed shell without network, isolated workspace applied to the project on completion). Hermes runs `hermes -z` one-shot with --yolo (its hardline blocklist still applies) on its default local terminal backend. " + hermesContainmentNote(hermesUncontained),
					"Hermes' turn limit (agent.max_turns) and soma's --max-turns are both set to the task's call budget.",
					"Each Hermes attempt gets a fresh HERMES_HOME (no memory or history from other attempts). Before the clock starts, Hermes answers one trivial prompt served locally by the proxy, so its first-run setup and gateway start-up are neither timed nor billed. soma has no such setup; its start-up is inside its timed run.",
					effortNote(hermesEffort, somaEnv, proxy.AnthropicUpstream()),
					memoryNote,
					fmt.Sprintf("Prices used for the spend cap (USD per 1M tokens): input %.4g, cached input %.4g, output %.4g.", priceIn, priceCached, priceOut),
				},
			}
			for _, t := range tasks {
				if t.Tier == "osworld" {
					rep.Notes = append(rep.Notes, "Tasks named osw-* are OSWorld tasks replicated on plain files: OSWorld's instruction (plus a note that there is no GUI and that the working directory is the home directory), its starting files and its own checker functions, but no desktop VM. Only tasks whose checker reads files are included, and only those where the checker rejects the starting files and was shown to be passable (OSWorld's gold file, the values a settings rule asks for, or a held-out reference solution). LibreOffice is not involved: its task domains are left out and nothing runs it. Tasks that need the network are left out. An attempt passes when the checker's score is at least 0.9 (most checkers answer 0 or 1; a few return a similarity); the raw score is in the per-attempt grader output. These scores are not comparable with the OSWorld leaderboard.")
					break
				}
			}
			rep.Analyze()
			voids, retried := map[string]int{}, map[string]int{}
			for _, res := range results {
				if res.Void {
					voids[res.Contestant]++
				} else if res.StartupRetries > 0 {
					retried[res.Contestant]++
				}
			}
			if len(voids)+len(retried) > 0 {
				var parts []string
				for _, c := range cs {
					if n, m := retried[c.Name()], voids[c.Name()]; n+m > 0 {
						parts = append(parts, fmt.Sprintf("%s: %d attempt(s) succeeded in starting on a retry, %d stayed void", c.Name(), n, m))
					}
				}
				rep.Notes = append(rep.Notes, "An attempt in which a contestant exited without making any model call (it failed to start: for example Hermes' per-attempt home could not fetch its dependencies) says nothing about the agent. For every contestant such an attempt is made again in a fresh workspace, up to three times with pauses; one that still never reaches the model is marked void and is not counted as a pass or a failure. "+strings.Join(parts, "; ")+".")
			}
			if packTasks > 0 {
				rep.Notes = append(rep.Notes, fmt.Sprintf("%d task(s) come from task packs: plain-file tasks whose grader was checked beforehand to reject the starting workspace and accept a held-out reference solution (`soma arena validate`). Tasks named ex-* are Exercism practice exercises (MIT licence): the exercise's instructions and stub, graded with the exercise's own test suite, which contestants are given a copy of; the grader restores the original tests before running them.", packTasks))
			}
			if jobs > 1 {
				rep.Notes = append(rep.Notes, fmt.Sprintf("Up to %d attempts ran at the same time, each metered at its own proxy address. Wall times therefore include contention for the machine and for the provider's rate limit; calls, tokens and cost are unaffected. Calls the provider answered with 429 or a 5xx status are not charged to the call budget.", jobs))
			}
			if runErr != nil {
				rep.Notes = append(rep.Notes, "Run stopped early: "+runErr.Error())
			}
			if err := os.MkdirAll(outDir, 0o755); err != nil {
				return err
			}
			raw, _ := json.MarshalIndent(rep, "", "  ")
			if err := os.WriteFile(filepath.Join(outDir, "arena-report.json"), raw, 0o644); err != nil {
				return err
			}
			if err := os.WriteFile(filepath.Join(outDir, "arena-report.md"), []byte(rep.Markdown()), 0o644); err != nil {
				return err
			}
			fmt.Fprintf(out, "\n%s\nReport: %s\n", rep.Markdown(), filepath.Join(outDir, "arena-report.md"))
			return runErr
		},
	}
	run.Flags().StringVar(&taskIDs, "tasks", "", "Comma-separated task ids (overrides --tier)")
	run.Flags().StringVar(&tier, "tier", "starter", "Task tier: starter, hard, all (starter+hard), osworld (OSWorld tasks replicated on plain files, no VM), pack (tasks from --packs) or full (all of them)")
	run.Flags().StringArrayVar(&packDirs, "packs", nil, "Task pack directory (repeatable); see internal/arena/packs.go for the layout")
	run.Flags().StringVar(&categories, "categories", "", "Keep only tasks in these comma-separated categories")
	run.Flags().IntVar(&perCategory, "per-category", 0, "Keep at most this many tasks per category, spread evenly (0 = all)")
	run.Flags().IntVar(&jobs, "jobs", 1, "Attempts to run at the same time")
	run.Flags().BoolVar(&resume, "resume", false, "Continue an interrupted run in --out: attempts recorded in its results.jsonl are kept, not made again")
	run.Flags().StringVar(&osworldDir, "osworld-dir", "", "Prepared OSWorld directory for --tier osworld (default ~/.local/share/soma-arena/osworld)")
	run.Flags().IntVar(&limit, "limit", 0, "Run at most this many tasks, spread evenly over the selected ones (0 = all)")
	run.Flags().BoolVar(&keep, "keep", false, "Keep every attempt's workspace, agent output and grader output under <out>/attempts")
	run.Flags().StringVar(&contestants, "contestants", "soma,hermes", "Contestants to run")
	run.Flags().StringVar(&baseURL, "base-url", "", "Upstream OpenAI-compatible base URL (e.g. https://openrouter.ai/api/v1)")
	run.Flags().StringVar(&model, "model", "", "Model id both contestants use")
	run.Flags().StringVar(&keyEnv, "api-key-env", "SOMA_ARENA_API_KEY", "Environment variable holding the upstream API key")
	run.Flags().IntVar(&repeats, "repeats", 1, "Attempts per task per contestant")
	run.Flags().IntVar(&wallMinutes, "wall-clock-minutes", 20, "Wall-clock limit per attempt")
	run.Flags().Float64Var(&capUSD, "spend-cap-usd", 0, "Hard spend cap for the whole run (required)")
	run.Flags().Float64Var(&priceIn, "price-in", 0, "USD per 1M uncached input tokens (for the spend cap)")
	run.Flags().Float64Var(&priceCached, "price-cached", 0, "USD per 1M cached input tokens")
	run.Flags().Float64Var(&priceCacheWrite, "price-cache-write", 0, "USD per 1M tokens written to the cache (default 1.25x --price-in)")
	run.Flags().Float64Var(&priceOut, "price-out", 0, "USD per 1M output tokens")
	run.Flags().StringVar(&serviceTier, "service-tier", "", "Add this service_tier to every model request of every contestant (e.g. flex on Amazon Bedrock); set the --price-* flags to that tier's prices")
	run.Flags().StringVar(&somaBin, "soma-bin", "", "soma binary (default: this binary)")
	run.Flags().StringArrayVar(&somaEnv, "soma-env", nil, "Extra SOMA_NAME=value setting for the soma contestant (repeatable), for comparing configurations")
	run.Flags().StringVar(&hermesBin, "hermes-bin", "", "Installed hermes launcher")
	run.Flags().StringVar(&memoryMax, "contestant-memory-max", "8G", "Memory cap for each contestant's process tree (systemd scope); empty disables it")
	run.Flags().BoolVar(&hermesUncontained, "hermes-uncontained", false, "Run Hermes directly on this machine instead of in a mount namespace that hides your home directory (it runs with --yolo: it can then write anywhere you can)")
	run.Flags().StringVar(&hermesEffort, "hermes-reasoning-effort", "", "Set Hermes' agent.reasoning_effort (default: leave Hermes' own default)")
	run.Flags().StringVar(&hermesHome, "hermes-home", "", "Installed HERMES_HOME (for --version)")
	run.Flags().StringVar(&outDir, "out", "arena-results", "Output directory for arena-report.{json,md}")
	root.AddCommand(run)

	var validatePacks []string
	var validateIDs string
	validate := &cobra.Command{
		Use:   "validate",
		Short: "Check task packs: each grader must reject the starting workspace and accept the reference solution",
		RunE: func(cmd *cobra.Command, _ []string) error {
			if len(validatePacks) == 0 {
				return errors.New("--packs is required")
			}
			tasks, err := selectArenaTasks(taskSelection{Tier: "pack", IDs: validateIDs, Packs: validatePacks})
			if err != nil {
				return err
			}
			out := cmd.OutOrStdout()
			results := make([]arena.Validation, len(tasks))
			sem := make(chan struct{}, 4)
			var wg sync.WaitGroup
			for i, t := range tasks {
				wg.Add(1)
				go func(i int, t arena.Task) {
					defer wg.Done()
					sem <- struct{}{}
					defer func() { <-sem }()
					results[i] = arena.ValidateTask(cmd.Context(), t)
				}(i, t)
			}
			wg.Wait()
			bad := 0
			for i, v := range results {
				if v.OK() {
					fmt.Fprintf(out, "ok    %-40s %s\n", v.Task, tasks[i].Category)
					continue
				}
				bad++
				fmt.Fprintf(out, "FAIL  %-40s %s\n      %s\n", v.Task, tasks[i].Category, v.Detail)
			}
			fmt.Fprintf(out, "\n%d task(s), %d valid, %d invalid\n", len(results), len(results)-bad, bad)
			if bad > 0 {
				return fmt.Errorf("%d invalid task(s)", bad)
			}
			return nil
		},
	}
	validate.Flags().StringArrayVar(&validatePacks, "packs", nil, "Task pack directory (repeatable)")
	validate.Flags().StringVar(&validateIDs, "tasks", "", "Comma-separated task ids (default: every task in the packs)")
	root.AddCommand(validate)
	root.AddCommand(newArenaLongitudinalCmd())

	var regradePacks []string
	var regradeOut, regradeOSWorld string
	regrade := &cobra.Command{
		Use:   "regrade",
		Short: "Run the graders again over a finished run's kept workspaces (--keep) and rewrite its report",
		RunE: func(cmd *cobra.Command, _ []string) error {
			path := filepath.Join(regradeOut, "arena-report.json")
			raw, err := os.ReadFile(path)
			if err != nil {
				return err
			}
			var rep arena.Report
			if err := json.Unmarshal(raw, &rep); err != nil {
				return fmt.Errorf("%s: %w", path, err)
			}
			tasks, err := selectArenaTasks(taskSelection{IDs: strings.Join(rep.Tasks, ","), OSWorldDir: regradeOSWorld, Packs: regradePacks})
			if err != nil {
				return err
			}
			changed, err := rep.Regrade(cmd.Context(), tasks, filepath.Join(regradeOut, "attempts"))
			if err != nil {
				return err
			}
			out := cmd.OutOrStdout()
			for _, c := range changed {
				fmt.Fprintln(out, c)
			}
			fmt.Fprintf(out, "%d attempt(s) re-graded, %d verdict(s) changed\n", len(rep.Results), len(changed))
			if len(changed) == 0 {
				return nil
			}
			// The first report is kept beside the corrected one.
			if _, err := os.Stat(filepath.Join(regradeOut, "arena-report.before-regrade.json")); errors.Is(err, os.ErrNotExist) {
				if err := os.WriteFile(filepath.Join(regradeOut, "arena-report.before-regrade.json"), raw, 0o644); err != nil {
					return err
				}
			}
			rep.Notes = append(rep.Notes, fmt.Sprintf("Re-graded on %s from the kept workspaces with corrected graders; no attempt was run again. Verdicts that changed: %s. The report as first written is in arena-report.before-regrade.json.",
				time.Now().UTC().Format("2006-01-02"), strings.Join(changed, "; ")))
			fresh, _ := json.MarshalIndent(rep, "", "  ")
			if err := os.WriteFile(path, fresh, 0o644); err != nil {
				return err
			}
			return os.WriteFile(filepath.Join(regradeOut, "arena-report.md"), []byte(rep.Markdown()), 0o644)
		},
	}
	regrade.Flags().StringVar(&regradeOut, "out", "", "Output directory of the run to re-grade")
	regrade.Flags().StringArrayVar(&regradePacks, "packs", nil, "Task pack directory (repeatable)")
	regrade.Flags().StringVar(&regradeOSWorld, "osworld-dir", "", "Prepared OSWorld directory (default ~/.local/share/soma-arena/osworld)")
	_ = regrade.MarkFlagRequired("out")
	root.AddCommand(regrade)
	return root
}

// taskSelection is what the task-choosing flags of `arena run` add up to.
type taskSelection struct {
	Tier, IDs, OSWorldDir string
	Packs                 []string
	Categories            string
	PerCategory, Limit    int
}

// selectArenaTasks resolves --tier / --tasks (and --limit) to a task list. Tasks whose id starts
// with "osw-" and the osworld tier come from the prepared OSWorld directory.
//
// Pack tasks come from the --packs directories. --categories and --per-category then narrow the
// list before --limit does.
func selectArenaTasks(sel taskSelection) ([]arena.Task, error) {
	tier, taskIDs, osworldDir, limit := sel.Tier, sel.IDs, sel.OSWorldDir, sel.Limit
	var packs []arena.Task
	for _, dir := range sel.Packs {
		ts, err := arena.LoadPacks(dir)
		if err != nil {
			return nil, err
		}
		packs = append(packs, ts...)
	}
	var osworld []arena.Task
	loadOSWorld := func() error {
		if osworld != nil {
			return nil
		}
		dir := osworldDir
		if dir == "" {
			home, err := os.UserHomeDir()
			if err != nil {
				return err
			}
			dir = filepath.Join(home, ".local", "share", "soma-arena", "osworld")
		}
		var err error
		osworld, err = arena.OSWorldTasks(dir)
		return err
	}
	var tasks []arena.Task
	switch {
	case taskIDs != "":
		for _, id := range strings.Split(taskIDs, ",") {
			id = strings.TrimSpace(id)
			if t, ok := arena.TaskByID(id); ok {
				tasks = append(tasks, t)
				continue
			}
			found := false
			for _, t := range packs {
				if t.ID == id {
					tasks, found = append(tasks, t), true
				}
			}
			if !found && strings.HasPrefix(id, "osw-") {
				if err := loadOSWorld(); err != nil {
					return nil, err
				}
				for _, t := range osworld {
					if t.ID == id {
						tasks, found = append(tasks, t), true
					}
				}
			}
			if !found {
				return nil, fmt.Errorf("unknown task %q", id)
			}
		}
	case tier == "osworld":
		if err := loadOSWorld(); err != nil {
			return nil, err
		}
		tasks = osworld
	case tier == "pack":
		tasks = packs
	case tier == "full":
		if err := loadOSWorld(); err != nil {
			return nil, err
		}
		tasks = append(append(arena.TasksForTier("all"), osworld...), packs...)
	default:
		tasks = arena.TasksForTier(tier)
	}
	if sel.Categories != "" {
		want := map[string]bool{}
		for _, c := range strings.Split(sel.Categories, ",") {
			want[strings.TrimSpace(c)] = true
		}
		kept := tasks[:0:0]
		for _, t := range tasks {
			if want[t.Category] {
				kept = append(kept, t)
			}
		}
		tasks = kept
	}
	if n := sel.PerCategory; n > 0 {
		// Evenly spaced within each category, keeping the list's order.
		byCat := map[string][]int{}
		for i, t := range tasks {
			byCat[t.Category] = append(byCat[t.Category], i)
		}
		keep := map[int]bool{}
		for _, idx := range byCat {
			if len(idx) <= n {
				for _, i := range idx {
					keep[i] = true
				}
				continue
			}
			for k := 0; k < n; k++ {
				keep[idx[k*len(idx)/n]] = true
			}
		}
		kept := tasks[:0:0]
		for i, t := range tasks {
			if keep[i] {
				kept = append(kept, t)
			}
		}
		tasks = kept
	}
	if len(tasks) == 0 {
		return nil, fmt.Errorf("no tasks selected (tier %q: starter, hard, all, osworld, pack, full; pack and full need --packs)", tier)
	}
	if limit > 0 && limit < len(tasks) {
		// Evenly spaced, so a limited run still covers every part of the list.
		picked := make([]arena.Task, 0, limit)
		for i := 0; i < limit; i++ {
			picked = append(picked, tasks[i*len(tasks)/limit])
		}
		tasks = picked
	}
	return tasks, nil
}

func hermesContainmentNote(uncontained bool) string {
	if uncontained {
		return "Hermes ran directly on the host, with the operator's files and network."
	}
	return "Hermes ran in a mount namespace: it sees the host's programs read-only and has network access, but the operator's home directory is hidden and it can write only to the task workspace, its own state directory and a private /tmp."
}

// effortNote states the reasoning effort each contestant really ran with: soma's default or its
// --soma-env override, what that becomes on the Anthropic API (which has no level below "low"),
// and Hermes' setting.
func effortNote(hermesEffort string, somaEnv []string, anthropic bool) string {
	soma, overridden := dag.DefaultReasoningEffort, false
	for _, kv := range somaEnv {
		if k, v, ok := strings.Cut(kv, "="); ok && strings.EqualFold(strings.TrimSpace(k), "SOMA_REASONING_EFFORT") && strings.TrimSpace(v) != "" {
			soma, overridden = strings.ToLower(strings.TrimSpace(v)), true
		}
	}
	somaPart := "soma: its default, " + soma
	if overridden {
		somaPart = "soma: " + soma + " (set with --soma-env)"
	}
	if anthropic {
		switch level := dag.AnthropicEffortLevel(soma); {
		case level == "":
			somaPart += ", which sends no effort setting, leaving the model's own default"
		case level != soma:
			somaPart += ", sent to the Anthropic API as " + level + " (its lowest level)"
		}
	}
	hermesPart := "Hermes: its built-in default"
	if e := strings.TrimSpace(hermesEffort); e != "" {
		hermesPart = "Hermes: " + e + " (set with --hermes-reasoning-effort)"
	}
	return "Reasoning effort: " + somaPart + "; " + hermesPart + "."
}

func keepDir(keep bool, outDir string) string {
	if !keep {
		return ""
	}
	return filepath.Join(outDir, "attempts")
}
