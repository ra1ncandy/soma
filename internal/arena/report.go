package arena

import (
	"fmt"
	"math"
	"math/rand/v2"
	"sort"
	"strings"
	"time"
)

// Summary aggregates one contestant's measured results.
type Summary struct {
	Contestant string `json:"contestant"`
	Version    string `json:"version"`
	Attempts   int    `json:"attempts"`
	// Void counts attempts in which the contestant never reached the model; they are not in Attempts.
	Void        int     `json:"void_attempts,omitempty"`
	Passed      int     `json:"passed"`
	PassRate    float64 `json:"pass_rate"`
	CILow       float64 `json:"ci95_low"`
	CIHigh      float64 `json:"ci95_high"`
	MedianCalls float64 `json:"median_model_calls"`
	MedianTok   float64 `json:"median_tokens"`
	TotalCost   float64 `json:"total_cost_usd"`
	MedianWall  float64 `json:"median_wall_seconds"`
}

// Report is the full, measured-only arena output.
type Report struct {
	GeneratedAt time.Time `json:"generated_at"`
	Model       string    `json:"model"`
	Upstream    string    `json:"upstream_host"`
	Tasks       []string  `json:"tasks"`
	Repeats     int       `json:"repeats"`
	Notes       []string  `json:"notes"`
	Summaries   []Summary `json:"summaries"`
	// Categories and HeadToHead are derived from Results by Analyze.
	Categories []CategorySummary `json:"categories,omitempty"`
	HeadToHead *HeadToHead       `json:"head_to_head,omitempty"`
	Results    []Result          `json:"results"`
}

// CategorySummary is one contestant's results in one task category.
type CategorySummary struct {
	Category   string  `json:"category"`
	Contestant string  `json:"contestant"`
	Tasks      int     `json:"tasks"`
	Attempts   int     `json:"attempts"`
	Passed     int     `json:"passed"`
	TotalCost  float64 `json:"total_cost_usd"`
	MedianWall float64 `json:"median_wall_seconds"`
}

// HeadToHead compares two contestants task by task. A task's score for a contestant is the
// fraction of its attempts that passed, so repeats of one task count as one observation: tasks,
// not attempts, are the independent units.
type HeadToHead struct {
	A, B  string    `json:"-"`
	Names [2]string `json:"contestants"`
	// Tasks both contestants attempted.
	Tasks int `json:"tasks"`
	// AWins/BWins: tasks where one passed a larger share of its attempts than the other.
	AWins int `json:"a_better_tasks"`
	BWins int `json:"b_better_tasks"`
	Ties  int `json:"tied_tasks"`
	// SignTestP is the two-sided exact sign test over the tasks that are not tied.
	SignTestP float64 `json:"sign_test_p"`
	// MeanDiff is the mean over tasks of (A's pass share - B's), with a bootstrap 95% interval
	// (10,000 resamples of tasks, fixed seed).
	MeanDiff   float64 `json:"mean_pass_share_diff"`
	DiffCILow  float64 `json:"diff_ci95_low"`
	DiffCIHigh float64 `json:"diff_ci95_high"`
	// CostPerPass is total cost divided by passed attempts (0 when nothing passed).
	CostPerPass [2]float64 `json:"cost_per_passed_attempt_usd"`
	// MedianCostRatio and MedianWallRatio are the medians over tasks of A's mean cost (wall time)
	// divided by B's.
	MedianCostRatio float64 `json:"median_task_cost_ratio"`
	MedianWallRatio float64 `json:"median_task_wall_ratio"`
}

// Analyze fills the derived parts of the report from Results.
func (r *Report) Analyze() {
	r.Categories = summarizeCategories(r.Results)
	r.HeadToHead = compare(r.Results)
}

func summarizeCategories(results []Result) []CategorySummary {
	type key struct{ cat, c string }
	agg := map[key]*CategorySummary{}
	tasks := map[key]map[string]bool{}
	walls := map[key][]float64{}
	cats := map[string]bool{}
	for _, r := range results {
		if r.Void {
			continue
		}
		cat := r.Category
		if cat == "" {
			cat = "uncategorised"
		}
		cats[cat] = true
		k := key{cat, r.Contestant}
		s := agg[k]
		if s == nil {
			s = &CategorySummary{Category: cat, Contestant: r.Contestant}
			agg[k] = s
			tasks[k] = map[string]bool{}
		}
		s.Attempts++
		if r.Passed {
			s.Passed++
		}
		s.TotalCost += r.Usage.CostUSD
		tasks[k][r.Task] = true
		walls[k] = append(walls[k], r.WallSec)
	}
	if len(cats) < 2 {
		return nil
	}
	var out []CategorySummary
	for k, s := range agg {
		s.Tasks = len(tasks[k])
		s.MedianWall = median(walls[k])
		out = append(out, *s)
	}
	sort.Slice(out, func(i, j int) bool {
		if out[i].Category != out[j].Category {
			return out[i].Category < out[j].Category
		}
		return out[i].Contestant < out[j].Contestant
	})
	return out
}

func compare(results []Result) *HeadToHead {
	type cell struct {
		n, pass    int
		cost, wall float64
	}
	names := map[string]bool{}
	by := map[string]map[string]*cell{} // task -> contestant -> cell
	var order []string
	for _, r := range results {
		names[r.Contestant] = true
		if r.Void {
			continue
		}
		if by[r.Task] == nil {
			by[r.Task] = map[string]*cell{}
			order = append(order, r.Task)
		}
		c := by[r.Task][r.Contestant]
		if c == nil {
			c = &cell{}
			by[r.Task][r.Contestant] = c
		}
		c.n++
		if r.Passed {
			c.pass++
		}
		c.cost += r.Usage.CostUSD
		c.wall += r.WallSec
	}
	if len(names) != 2 {
		return nil
	}
	var pair []string
	for n := range names {
		pair = append(pair, n)
	}
	sort.Strings(pair)
	// soma first when it is one of the two, so the table reads "soma vs. the other".
	if pair[1] == "soma" {
		pair[0], pair[1] = pair[1], pair[0]
	}
	h := &HeadToHead{A: pair[0], B: pair[1], Names: [2]string{pair[0], pair[1]}}
	var diffs, costRatios, wallRatios []float64
	var cost [2]float64
	var passed [2]int
	for _, task := range order {
		a, b := by[task][h.A], by[task][h.B]
		if a == nil || b == nil {
			continue
		}
		h.Tasks++
		sa, sb := float64(a.pass)/float64(a.n), float64(b.pass)/float64(b.n)
		switch {
		case sa > sb:
			h.AWins++
		case sb > sa:
			h.BWins++
		default:
			h.Ties++
		}
		diffs = append(diffs, sa-sb)
		cost[0] += a.cost
		cost[1] += b.cost
		passed[0] += a.pass
		passed[1] += b.pass
		if b.cost > 0 {
			costRatios = append(costRatios, (a.cost/float64(a.n))/(b.cost/float64(b.n)))
		}
		if b.wall > 0 {
			wallRatios = append(wallRatios, (a.wall/float64(a.n))/(b.wall/float64(b.n)))
		}
	}
	if h.Tasks == 0 {
		return nil
	}
	for i := range cost {
		if passed[i] > 0 {
			h.CostPerPass[i] = cost[i] / float64(passed[i])
		}
	}
	h.SignTestP = signTest(h.AWins, h.BWins)
	h.MeanDiff, h.DiffCILow, h.DiffCIHigh = bootstrapMean(diffs)
	h.MedianCostRatio, h.MedianWallRatio = median(costRatios), median(wallRatios)
	return h
}

// signTest is the two-sided exact binomial test of a wins against b wins at p = 1/2.
func signTest(a, b int) float64 {
	n := a + b
	if n == 0 {
		return 1
	}
	k := a
	if b < a {
		k = b
	}
	// P(X <= k) for X ~ Binomial(n, 1/2), doubled.
	sum, c := 0.0, 1.0
	for i := 0; i <= k; i++ {
		if i > 0 {
			c = c * float64(n-i+1) / float64(i)
		}
		sum += c
	}
	return math.Min(1, 2*sum/math.Pow(2, float64(n)))
}

// bootstrapMean returns the mean of v and a percentile-bootstrap 95% interval for it.
func bootstrapMean(v []float64) (mean, lo, hi float64) {
	if len(v) == 0 {
		return 0, 0, 0
	}
	for _, x := range v {
		mean += x
	}
	mean /= float64(len(v))
	const rounds = 10000
	rng := rand.New(rand.NewPCG(20261129, 1))
	means := make([]float64, rounds)
	for i := range means {
		s := 0.0
		for range v {
			s += v[rng.IntN(len(v))]
		}
		means[i] = s / float64(len(v))
	}
	sort.Float64s(means)
	return mean, means[rounds*25/1000], means[rounds*975/1000-1]
}

// Summarize builds per-contestant summaries with Wilson 95% intervals.
func Summarize(results []Result, versions map[string]string) []Summary {
	by := map[string][]Result{}
	for _, r := range results {
		by[r.Contestant] = append(by[r.Contestant], r)
	}
	var out []Summary
	for name, rs := range by {
		s := Summary{Contestant: name, Version: versions[name]}
		var calls, toks, wall []float64
		for _, r := range rs {
			if r.Void {
				s.Void++
				continue
			}
			s.Attempts++
			if r.Passed {
				s.Passed++
			}
			calls = append(calls, float64(r.Usage.Calls))
			toks = append(toks, float64(r.Usage.InputTokens+r.Usage.OutputTokens))
			wall = append(wall, r.WallSec)
			s.TotalCost += r.Usage.CostUSD
		}
		if s.Attempts > 0 {
			s.PassRate = float64(s.Passed) / float64(s.Attempts)
		}
		s.CILow, s.CIHigh = wilson(s.Passed, s.Attempts)
		s.MedianCalls, s.MedianTok, s.MedianWall = median(calls), median(toks), median(wall)
		out = append(out, s)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].Contestant < out[j].Contestant })
	return out
}

func wilson(k, n int) (float64, float64) {
	if n == 0 {
		return 0, 0
	}
	const z = 1.96
	p := float64(k) / float64(n)
	nf := float64(n)
	den := 1 + z*z/nf
	c := (p + z*z/(2*nf)) / den
	h := z * math.Sqrt(p*(1-p)/nf+z*z/(4*nf*nf)) / den
	return math.Max(0, c-h), math.Min(1, c+h)
}

func median(v []float64) float64 {
	if len(v) == 0 {
		return 0
	}
	s := append([]float64(nil), v...)
	sort.Float64s(s)
	m := len(s) / 2
	if len(s)%2 == 1 {
		return s[m]
	}
	return (s[m-1] + s[m]) / 2
}

// Markdown renders the report. Every number in it comes from Results.
func (r Report) Markdown() string {
	var b strings.Builder
	fmt.Fprintf(&b, "# soma vs. other harnesses — measured arena run\n\n")
	fmt.Fprintf(&b, "- Generated: %s\n- Model: `%s` (via %s, through the arena metering proxy)\n- Tasks: %s\n- Repeats: %d\n\n",
		r.GeneratedAt.UTC().Format(time.RFC3339), r.Model, r.Upstream, strings.Join(r.Tasks, ", "), r.Repeats)
	b.WriteString("| Contestant | Version | Passed | Pass rate (95% CI) | Median model calls | Median tokens | Total cost | Median wall |\n|---|---|---:|---|---:|---:|---:|---:|\n")
	for _, s := range r.Summaries {
		fmt.Fprintf(&b, "| %s | %s | %d/%d | %.0f%% (%.0f–%.0f%%) | %.0f | %.0f | $%.4f | %.0fs |\n",
			s.Contestant, s.Version, s.Passed, s.Attempts, 100*s.PassRate, 100*s.CILow, 100*s.CIHigh, s.MedianCalls, s.MedianTok, s.TotalCost, s.MedianWall)
	}
	if h := r.HeadToHead; h != nil {
		fmt.Fprintf(&b, "\n## Head to head: %s vs. %s\n\n", h.A, h.B)
		b.WriteString("Tasks are the unit here: a task's score is the share of its attempts that passed.\n\n")
		fmt.Fprintf(&b, "- Tasks both attempted: %d. %s better on %d, %s better on %d, tied on %d (two-sided sign test p = %.3g).\n",
			h.Tasks, h.A, h.AWins, h.B, h.BWins, h.Ties, h.SignTestP)
		fmt.Fprintf(&b, "- Mean pass share, %s minus %s: %+.1f points (95%% bootstrap interval %+.1f to %+.1f).\n",
			h.A, h.B, 100*h.MeanDiff, 100*h.DiffCILow, 100*h.DiffCIHigh)
		fmt.Fprintf(&b, "- Cost per passed attempt: %s $%.4f, %s $%.4f.\n", h.A, h.CostPerPass[0], h.B, h.CostPerPass[1])
		fmt.Fprintf(&b, "- Median over tasks of %s / %s: cost %.2f, wall time %.2f.\n", h.A, h.B, h.MedianCostRatio, h.MedianWallRatio)
	}
	if len(r.Categories) > 0 {
		b.WriteString("\n## By category\n\n| Category | Contestant | Tasks | Passed | Pass rate | Cost | Median wall |\n|---|---|---:|---:|---:|---:|---:|\n")
		for _, c := range r.Categories {
			fmt.Fprintf(&b, "| %s | %s | %d | %d/%d | %.0f%% | $%.4f | %.0fs |\n",
				c.Category, c.Contestant, c.Tasks, c.Passed, c.Attempts, 100*float64(c.Passed)/float64(c.Attempts), c.TotalCost, c.MedianWall)
		}
	}
	b.WriteString("\n## Per attempt\n\n| Task | Contestant | # | Pass | Calls | In tok | Cached | Out tok | Cost | Wall | Note |\n|---|---|---:|---|---:|---:|---:|---:|---:|---:|---|\n")
	for _, x := range r.Results {
		note := x.ExitError
		if x.TimedOut {
			note = "timed out"
		}
		if x.Void {
			note = "void: never reached the model"
		}
		if len(note) > 60 {
			note = note[:57] + "..."
		}
		fmt.Fprintf(&b, "| %s | %s | %d | %v | %d | %d | %d | %d | $%.4f | %.0fs | %s |\n",
			x.Task, x.Contestant, x.Repeat, x.Passed, x.Usage.Calls, x.Usage.InputTokens, x.Usage.CachedTokens, x.Usage.OutputTokens, x.Usage.CostUSD, x.WallSec, strings.ReplaceAll(note, "|", "/"))
	}
	if len(r.Notes) > 0 {
		b.WriteString("\n## Conditions\n\n")
		for _, n := range r.Notes {
			fmt.Fprintf(&b, "- %s\n", n)
		}
	}
	return b.String()
}
