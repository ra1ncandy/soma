package arena

import (
	"fmt"
	"sort"
	"strings"
	"time"
)

// LongReport is the outcome of a longitudinal run. Every number in its Markdown comes from
// Results.
type LongReport struct {
	GeneratedAt time.Time    `json:"generated_at"`
	Model       string       `json:"model"`
	Upstream    string       `json:"upstream"`
	SomaVersion string       `json:"soma_version"`
	Arms        []string     `json:"arms"`
	Sequences   []string     `json:"sequences"`
	Repeats     int          `json:"repeats"`
	CaseKind    string       `json:"case_kind"`
	Results     []LongResult `json:"results"`
	Notes       []string     `json:"notes"`
}

// LongCell summarises the attempts of one arm at one step position (0: every later step, 2+).
type LongCell struct {
	Arm      string
	Step     int
	Attempts int
	Passed   int
	Void     int
	// MedianCalls, MeanCostUSD and MedianWallSec are over the counted attempts.
	MedianCalls   float64
	MeanCostUSD   float64
	MedianWallSec float64
	// MeanInPrompt is the mean number of memories soma put in the prompt.
	MeanInPrompt float64
}

// LongPaired compares one arm with the off arm on later steps (2+), pairing attempts of the
// same sequence, step and repeat.
type LongPaired struct {
	Arm   string
	Pairs int
	// OnlyArm / OnlyOff: pairs in which only that side passed.
	OnlyArm, OnlyOff, Both, Neither int
	SignTestP                       float64
	// Over pairs both sides passed: arm minus off, with a bootstrap 95% interval.
	BothN                             int
	CallsDiff, CallsLo, CallsHi       float64
	CostDiffUSD, CostLoUSD, CostHiUSD float64
	MedianCostRatio, MedianCallsRatio float64
	MeanInPromptArm, MeanAvailableArm float64
}

func (r LongReport) cell(arm string, match func(step int) bool, label int) LongCell {
	c := LongCell{Arm: arm, Step: label}
	var calls, wall []float64
	var cost, inPrompt float64
	promptN := 0
	for _, res := range r.Results {
		if res.Arm != arm || !match(res.Step) {
			continue
		}
		if res.Void {
			c.Void++
			continue
		}
		c.Attempts++
		if res.Passed {
			c.Passed++
		}
		calls = append(calls, float64(res.Usage.Calls))
		wall = append(wall, res.WallSec)
		cost += res.Usage.CostUSD
		if res.MemoriesInPrompt >= 0 {
			inPrompt += float64(res.MemoriesInPrompt)
			promptN++
		}
	}
	if c.Attempts > 0 {
		c.MedianCalls, c.MedianWallSec = median(calls), median(wall)
		c.MeanCostUSD = cost / float64(c.Attempts)
	}
	if promptN > 0 {
		c.MeanInPrompt = inPrompt / float64(promptN)
	}
	return c
}

func (r LongReport) maxStep() int {
	m := 0
	for _, res := range r.Results {
		if res.Step > m {
			m = res.Step
		}
	}
	return m
}

// Paired compares arm with the off arm on steps 2 and later.
func (r LongReport) Paired(arm string) LongPaired {
	p := LongPaired{Arm: arm}
	type k struct {
		seq       string
		step, rep int
	}
	off := map[k]LongResult{}
	for _, res := range r.Results {
		if res.Arm == ArmOff && res.Step >= 2 && !res.Void {
			off[k{res.Sequence, res.Step, res.Repeat}] = res
		}
	}
	var dCalls, dCost, costRatios, callRatios []float64
	var inPrompt, available float64
	for _, res := range r.Results {
		if res.Arm != arm || res.Step < 2 || res.Void {
			continue
		}
		o, ok := off[k{res.Sequence, res.Step, res.Repeat}]
		if !ok {
			continue
		}
		p.Pairs++
		inPrompt += float64(max(res.MemoriesInPrompt, 0))
		available += float64(max(res.MemoriesAvailable, 0))
		switch {
		case res.Passed && o.Passed:
			p.Both++
			dCalls = append(dCalls, float64(res.Usage.Calls-o.Usage.Calls))
			dCost = append(dCost, res.Usage.CostUSD-o.Usage.CostUSD)
			if o.Usage.CostUSD > 0 {
				costRatios = append(costRatios, res.Usage.CostUSD/o.Usage.CostUSD)
			}
			if o.Usage.Calls > 0 {
				callRatios = append(callRatios, float64(res.Usage.Calls)/float64(o.Usage.Calls))
			}
		case res.Passed:
			p.OnlyArm++
		case o.Passed:
			p.OnlyOff++
		default:
			p.Neither++
		}
	}
	p.SignTestP = signTest(p.OnlyArm, p.OnlyOff)
	p.BothN = len(dCalls)
	p.CallsDiff, p.CallsLo, p.CallsHi = bootstrapMean(dCalls)
	p.CostDiffUSD, p.CostLoUSD, p.CostHiUSD = bootstrapMean(dCost)
	p.MedianCostRatio, p.MedianCallsRatio = median(costRatios), median(callRatios)
	if p.Pairs > 0 {
		p.MeanInPromptArm, p.MeanAvailableArm = inPrompt/float64(p.Pairs), available/float64(p.Pairs)
	}
	return p
}

func pct(k, n int) string {
	if n == 0 {
		return "–"
	}
	lo, hi := wilson(k, n)
	return fmt.Sprintf("%d/%d (%.0f%%, 95%% CI %.0f–%.0f)", k, n, 100*float64(k)/float64(n), 100*lo, 100*hi)
}

// Markdown renders the report.
func (r LongReport) Markdown() string {
	var b strings.Builder
	fmt.Fprintf(&b, "# soma over a sequence of tasks in one repository — measured\n\n")
	fmt.Fprintf(&b, "- Generated: %s\n- Model: `%s` via %s\n- soma: %s\n- Sequences: %s\n- Arms: %s; repeats: %d; case notes stored as `%s`\n\n",
		r.GeneratedAt.UTC().Format("2006-01-02 15:04 UTC"), r.Model, r.Upstream, r.SomaVersion,
		strings.Join(r.Sequences, ", "), strings.Join(r.Arms, ", "), r.Repeats, r.CaseKind)
	b.WriteString("Arms differ only in what soma's store holds when a step starts: `off` an empty store; `kept` whatever soma itself left after the earlier steps; `case` an empty store plus the operator's notes from the earlier steps. Every step starts from the same fixed files in every arm.\n\n")

	b.WriteString("## Later steps (2 and up)\n\nThis is where an arm can differ from `off`.\n\n")
	b.WriteString("| Arm | Passed | Median calls | Mean cost | Median wall | Memories in prompt (mean) |\n|---|---|---:|---:|---:|---:|\n")
	for _, arm := range r.Arms {
		c := r.cell(arm, func(s int) bool { return s >= 2 }, 0)
		fmt.Fprintf(&b, "| %s | %s | %.1f | $%.4f | %.0fs | %.1f |\n", arm, pct(c.Passed, c.Attempts), c.MedianCalls, c.MeanCostUSD, c.MedianWallSec, c.MeanInPrompt)
	}
	hasOff := false
	for _, a := range r.Arms {
		hasOff = hasOff || a == ArmOff
	}
	if hasOff {
		b.WriteString("\n### Paired with `off` (same sequence, step and repeat)\n\n")
		b.WriteString("| Arm | Pairs | Only this arm passed | Only `off` passed | Both | Neither | Sign test p | Calls, arm − off (both passed) | Cost, arm − off (both passed) | Median cost ratio |\n|---|---:|---:|---:|---:|---:|---:|---|---|---:|\n")
		for _, arm := range r.Arms {
			if arm == ArmOff {
				continue
			}
			p := r.Paired(arm)
			calls, cost, ratio := "–", "–", "–"
			if p.BothN > 0 {
				calls = fmt.Sprintf("%+.1f (95%% CI %+.1f to %+.1f, n=%d)", p.CallsDiff, p.CallsLo, p.CallsHi, p.BothN)
				cost = fmt.Sprintf("$%+.4f (95%% CI %+.4f to %+.4f)", p.CostDiffUSD, p.CostLoUSD, p.CostHiUSD)
				ratio = fmt.Sprintf("%.2f", p.MedianCostRatio)
			}
			fmt.Fprintf(&b, "| %s | %d | %d | %d | %d | %d | %.3f | %s | %s | %s |\n", arm, p.Pairs, p.OnlyArm, p.OnlyOff, p.Both, p.Neither, p.SignTestP, calls, cost, ratio)
		}
		b.WriteString("\nA negative difference means the arm used fewer calls or less money than `off`. An interval that includes zero is not a measured difference.\n")
	}

	b.WriteString("\n## Step 1 (the same conditions in every arm)\n\nNothing has happened before step 1, so the arms are identical here. Any gap between them is the run's noise, and a gap on later steps of that size means nothing.\n\n")
	b.WriteString("| Arm | Passed | Median calls | Mean cost |\n|---|---|---:|---:|\n")
	for _, arm := range r.Arms {
		c := r.cell(arm, func(s int) bool { return s == 1 }, 1)
		fmt.Fprintf(&b, "| %s | %s | %.1f | $%.4f |\n", arm, pct(c.Passed, c.Attempts), c.MedianCalls, c.MeanCostUSD)
	}

	b.WriteString("\n## By step\n\n| Step | Arm | Passed | Median calls | Mean cost | Memories in prompt (mean) |\n|---:|---|---|---:|---:|---:|\n")
	for step := 1; step <= r.maxStep(); step++ {
		for _, arm := range r.Arms {
			s := step
			c := r.cell(arm, func(x int) bool { return x == s }, s)
			fmt.Fprintf(&b, "| %d | %s | %s | %.1f | $%.4f | %.1f |\n", step, arm, pct(c.Passed, c.Attempts), c.MedianCalls, c.MeanCostUSD, c.MeanInPrompt)
		}
	}

	b.WriteString("\n## Every attempt\n\n| Sequence | Step | Task | Arm | Repeat | Result | Calls | Cost | Wall | In prompt / available |\n|---|---:|---|---|---:|---|---:|---:|---:|---:|\n")
	rows := append([]LongResult(nil), r.Results...)
	sort.SliceStable(rows, func(i, j int) bool {
		a, c := rows[i], rows[j]
		if a.Sequence != c.Sequence {
			return a.Sequence < c.Sequence
		}
		if a.Step != c.Step {
			return a.Step < c.Step
		}
		if a.Arm != c.Arm {
			return a.Arm < c.Arm
		}
		return a.Repeat < c.Repeat
	})
	var total float64
	for _, res := range rows {
		verdict := "fail"
		switch {
		case res.Void:
			verdict = "void"
		case res.Passed:
			verdict = "pass"
		case res.TimedOut:
			verdict = "fail (timed out)"
		}
		total += res.Usage.CostUSD
		fmt.Fprintf(&b, "| %s | %d | %s | %s | %d | %s | %d | $%.4f | %.0fs | %d / %d |\n", res.Sequence, res.Step, res.Task, res.Arm, res.Repeat, verdict, res.Usage.Calls, res.Usage.CostUSD, res.WallSec, res.MemoriesInPrompt, res.MemoriesAvailable)
	}
	fmt.Fprintf(&b, "\nTotal metered cost: $%.4f over %d attempt(s).\n", total, len(rows))

	if len(r.Notes) > 0 {
		b.WriteString("\n## Conditions\n\n")
		for _, n := range r.Notes {
			fmt.Fprintf(&b, "- %s\n", n)
		}
	}
	return b.String()
}
