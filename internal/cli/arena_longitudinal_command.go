package cli

import (
	"encoding/json"
	"errors"
	"fmt"
	"net/url"
	"os"
	"path/filepath"
	"strings"
	"time"

	"github.com/spf13/cobra"

	"github.com/ra1ncandy/soma/internal/arena"
)

// newArenaLongitudinalCmd runs sequences of tasks in one repository with soma's store empty,
// kept, or holding the operator's notes from earlier steps (RFC-0003 §8, phase P3).
func newArenaLongitudinalCmd() *cobra.Command {
	var (
		root, sequenceIDs, armList, caseKind, baseURL, model, keyEnv, somaBin, outDir, serviceTier, memoryMax string
		repeats, wallMinutes                                                                                  int
		capUSD, priceIn, priceCached, priceOut, priceCacheWrite                                               float64
		keep, resume, preview                                                                                 bool
		somaEnv                                                                                               []string
	)
	cmd := &cobra.Command{
		Use:   "longitudinal",
		Short: "Measure whether soma does later tasks in a repository better for what it kept from earlier ones",
		Long: `Runs each sequence's steps in order, once per arm:

  off   an empty store before every step
  kept  the store soma itself left after the earlier steps of the sequence
  case  an empty store plus the operator's notes (case.md) from the earlier steps

Every step starts from the same fixed files in every arm, so the arms differ only in what
soma remembers. Only soma runs; no other harness is involved.

--preview makes no model call: it prints which earlier notes soma's relevance gate would put
in the prompt for each step. Run it first, so a run is not paid for with notes that never
reach a prompt.`,
		RunE: func(cmd *cobra.Command, _ []string) error {
			seqs, err := arena.LoadSequences(root)
			if err != nil {
				return err
			}
			if strings.TrimSpace(sequenceIDs) != "" {
				want := map[string]bool{}
				for _, id := range strings.Split(sequenceIDs, ",") {
					want[strings.TrimSpace(id)] = true
				}
				var kept []arena.Sequence
				for _, s := range seqs {
					if want[s.ID] {
						kept = append(kept, s)
						delete(want, s.ID)
					}
				}
				for id := range want {
					return fmt.Errorf("unknown sequence %q under %s", id, root)
				}
				seqs = kept
			}
			if caseKind != "fact" && caseKind != "rule" {
				return fmt.Errorf("--case-kind %q: want fact or rule", caseKind)
			}
			out := cmd.OutOrStdout()
			if preview {
				previews, err := arena.PreviewGate(cmd.Context(), seqs, caseKind)
				if err != nil {
					return err
				}
				selected, total := 0, 0
				for _, p := range previews {
					fmt.Fprintf(out, "%s step %d (%s)\n", p.Sequence, p.Step, p.Task)
					for _, n := range p.Notes {
						total++
						mark := "left out"
						if n.Selected {
							selected++
							mark = "in prompt"
						}
						fmt.Fprintf(out, "  note from step %d: %-9s (match %.2f)\n", n.FromStep, mark, n.Cosine)
					}
				}
				fmt.Fprintf(out, "\n%d of %d earlier notes would reach a prompt (stored as %s).\n", selected, total, caseKind)
				return nil
			}

			var arms []string
			for _, a := range strings.Split(armList, ",") {
				a = strings.TrimSpace(a)
				if !arena.ValidArm(a) {
					return fmt.Errorf("unknown arm %q (off, kept, case)", a)
				}
				arms = append(arms, a)
			}
			if baseURL == "" || model == "" {
				return errors.New("--base-url and --model are required")
			}
			if capUSD <= 0 {
				return errors.New("--spend-cap-usd is required and must be positive")
			}
			key := os.Getenv(keyEnv)
			if key == "" {
				return fmt.Errorf("set the API key in $%s (it is injected by the proxy; soma never sees it)", keyEnv)
			}
			for _, kv := range somaEnv {
				k, _, ok := strings.Cut(kv, "=")
				if u := strings.ToUpper(k); !ok || !strings.HasPrefix(u, "SOMA_") || strings.Contains(u, "KEY") {
					return fmt.Errorf("--soma-env %q: want SOMA_NAME=value, and never a credential", kv)
				}
			}
			if somaBin == "" {
				exe, err := os.Executable()
				if err != nil {
					return err
				}
				somaBin = exe
			}
			memoryNote := "soma's process tree was limited to " + memoryMax + " of memory (no swap)."
			if strings.TrimSpace(memoryMax) == "" || !arena.MemoryCapAvailable() {
				memoryMax, memoryNote = "", "No memory cap was applied."
			}
			proxy, err := arena.NewProxy(baseURL, key, arena.Price{Input: priceIn, Cached: priceCached, CacheWrite: priceCacheWrite, Output: priceOut}, capUSD)
			if err != nil {
				return err
			}
			defer func() { _ = proxy.Close() }()
			proxy.SetServiceTier(serviceTier)

			if err := os.MkdirAll(outDir, 0o755); err != nil {
				return err
			}
			journalPath := filepath.Join(outDir, "results.jsonl")
			var prior []arena.LongResult
			if resume {
				if raw, err := os.ReadFile(journalPath); err == nil {
					for _, line := range strings.Split(string(raw), "\n") {
						var res arena.LongResult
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

			soma := arena.SomaContestant{Bin: somaBin, Env: somaEnv}
			runner := &arena.LongitudinalRunner{
				Proxy:     proxy,
				Config:    arena.RunConfig{ProxyBaseURL: proxy.BaseURL(), Model: model, WallClock: time.Duration(wallMinutes) * time.Minute, MemoryMax: memoryMax, Anthropic: proxy.AnthropicUpstream()},
				Soma:      soma,
				Sequences: seqs,
				Arms:      arms,
				Repeats:   repeats,
				CaseKind:  caseKind,
				Done:      prior,
				KeepDir:   keepDir(keep, outDir),
				Log:       func(s string) { fmt.Fprintln(out, s) },
				OnResult: func(res arena.LongResult) {
					if line, err := json.Marshal(res); err == nil {
						_, _ = journal.Write(append(line, '\n'))
					}
				},
			}
			results, runErr := runner.Run(cmd.Context())

			host := ""
			if u, err := url.Parse(baseURL); err == nil {
				host = u.Host
			}
			ids := make([]string, len(seqs))
			for i, s := range seqs {
				ids[i] = fmt.Sprintf("%s (%d steps)", s.ID, len(s.Steps))
			}
			rep := arena.LongReport{
				GeneratedAt: time.Now(), Model: model, Upstream: host, SomaVersion: soma.Version(),
				Arms: arms, Sequences: ids, Repeats: repeats, CaseKind: caseKind, Results: results,
				Notes: []string{
					"soma reaches the model only through the arena proxy, which counts calls, tokens and cost and enforces each task's call budget and the run's spend cap.",
					"soma runs `soma ask` (OS-sandboxed shell without network, isolated workspace applied to the project on completion). Graders are held out and run after soma exits.",
					"`soma ask` does not offer the model a tool that writes memory, so in the `kept` arm the store holds soma's run history and whatever its own machinery saved, nothing the model chose to note.",
					"Case notes are short operator-written facts about the repository (each step's case.md), added with `soma memory add`. Stored as `fact` they pass through soma's relevance gate like any note from real use; `rule` puts them in every prompt. \"Memories in prompt\" is read from soma's own exposure record after each attempt.",
					"The sequences were written for this benchmark. They are small Python repositories, so the result says nothing yet about large projects or other languages.",
					memoryNote,
					fmt.Sprintf("Prices used for the spend cap (USD per 1M tokens): input %.4g, cached input %.4g, output %.4g.", priceIn, priceCached, priceOut),
				},
			}
			if len(somaEnv) > 0 {
				rep.Notes = append(rep.Notes, "soma settings for this run: "+strings.Join(somaEnv, ", ")+".")
			}
			if runErr != nil {
				rep.Notes = append(rep.Notes, "Run stopped early: "+runErr.Error())
			}
			raw, _ := json.MarshalIndent(rep, "", "  ")
			if err := os.WriteFile(filepath.Join(outDir, "longitudinal-report.json"), raw, 0o644); err != nil {
				return err
			}
			if err := os.WriteFile(filepath.Join(outDir, "longitudinal-report.md"), []byte(rep.Markdown()), 0o644); err != nil {
				return err
			}
			fmt.Fprintf(out, "\n%s\nReport: %s\n", rep.Markdown(), filepath.Join(outDir, "longitudinal-report.md"))
			return runErr
		},
	}
	f := cmd.Flags()
	f.StringVar(&root, "sequences-dir", "benchmarks/arena/packs-longitudinal", "Directory of sequences (see internal/arena/longitudinal.go for the layout)")
	f.StringVar(&sequenceIDs, "sequences", "", "Comma-separated sequence ids (default: all)")
	f.StringVar(&armList, "arms", "off,case", "Arms to run: off, kept, case")
	f.StringVar(&caseKind, "case-kind", "fact", "Store case notes as fact (matched to each goal by the relevance gate) or rule (always in the prompt)")
	f.BoolVar(&preview, "preview", false, "Make no model call: print which earlier notes the relevance gate would put in each step's prompt")
	f.StringVar(&baseURL, "base-url", "", "Upstream OpenAI-compatible base URL")
	f.StringVar(&model, "model", "", "Model id")
	f.StringVar(&keyEnv, "api-key-env", "SOMA_ARENA_API_KEY", "Environment variable holding the upstream API key")
	f.IntVar(&repeats, "repeats", 2, "Times each sequence is run per arm")
	f.IntVar(&wallMinutes, "wall-clock-minutes", 20, "Wall-clock limit per step")
	f.Float64Var(&capUSD, "spend-cap-usd", 0, "Hard spend cap for the whole run (required)")
	f.Float64Var(&priceIn, "price-in", 0, "USD per 1M uncached input tokens (for the spend cap)")
	f.Float64Var(&priceCached, "price-cached", 0, "USD per 1M cached input tokens")
	f.Float64Var(&priceCacheWrite, "price-cache-write", 0, "USD per 1M tokens written to the cache (default 1.25x --price-in)")
	f.Float64Var(&priceOut, "price-out", 0, "USD per 1M output tokens")
	f.StringVar(&serviceTier, "service-tier", "", "Add this service_tier to every model request (e.g. flex on Amazon Bedrock)")
	f.StringVar(&somaBin, "soma-bin", "", "soma binary (default: this binary)")
	f.StringArrayVar(&somaEnv, "soma-env", nil, "Extra SOMA_NAME=value setting for soma (repeatable)")
	f.StringVar(&memoryMax, "contestant-memory-max", "8G", "Memory cap for soma's process tree (systemd scope); empty disables it")
	f.BoolVar(&keep, "keep", false, "Keep every attempt's workspace, agent output and grader output under <out>/attempts")
	f.BoolVar(&resume, "resume", false, "Continue an interrupted run in --out")
	f.StringVar(&outDir, "out", "arena-longitudinal", "Output directory for longitudinal-report.{json,md}")
	return cmd
}
