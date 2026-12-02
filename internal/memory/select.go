package memory

import (
	"context"
	"os"
	"strconv"
	"strings"

	"github.com/ra1ncandy/soma/internal/store"
)

// Selection for an epoch's frozen prompt (RFC-0003 §4.5).
//
// Before this, every active memory in scope went into every prompt until there were more than
// the Layer 1 cap, whatever the task was about. Studies of coding agents with memory find that
// unrelated history makes runs worse, so facts are now admitted only when they are about the goal.
//
// Rules and preferences are standing instructions ("never push to main"): they are not about any
// one goal, so they are always included, as before. Facts are gated.

const (
	// DefaultMaxFacts caps the gated facts in one prompt.
	DefaultMaxFacts = 8
	// DefaultSimHashMinCosine is the fact threshold for the built-in lexical embedder. In a
	// probe of 40 goal/memory pairs, facts about the goal scored 0.32–0.44 and unrelated ones at
	// most 0.19, with one borderline pair at 0.29. It is not calibrated for any other embedder.
	DefaultSimHashMinCosine = 0.25

	kindFact         = "fact"
	kindNegativePath = "negative_path"
	simHashPrefix    = "soma-simhash"
)

// SelectPolicy bounds what Select returns. The zero value means the defaults.
type SelectPolicy struct {
	// MaxTotal caps all selected memories. <= 0 means no cap.
	MaxTotal int
	// MaxFacts caps gated facts. 0 means DefaultMaxFacts; negative means no separate cap.
	MaxFacts int
	// MinFactCosine is the least goal similarity a fact needs. 0 means the embedder's
	// calibrated default (none for an external embedder: facts are then ranked and capped but
	// not thresholded). Negative disables the threshold.
	MinFactCosine float64
	// Off restores the old behaviour: no gate, ranking only above MaxTotal.
	Off bool
}

// PolicyFromEnv applies operator overrides: SOMA_MEMORY_GATE=off, SOMA_MEMORY_MIN_COSINE and
// SOMA_MEMORY_MAX_FACTS.
func PolicyFromEnv(p SelectPolicy) SelectPolicy {
	if strings.EqualFold(strings.TrimSpace(os.Getenv("SOMA_MEMORY_GATE")), "off") {
		p.Off = true
	}
	if v, err := strconv.ParseFloat(strings.TrimSpace(os.Getenv("SOMA_MEMORY_MIN_COSINE")), 64); err == nil {
		if v <= 0 {
			v = -1
		}
		p.MinFactCosine = v
	}
	if v, err := strconv.Atoi(strings.TrimSpace(os.Getenv("SOMA_MEMORY_MAX_FACTS"))); err == nil {
		if v <= 0 {
			v = -1
		}
		p.MaxFacts = v
	}
	return p
}

// Selected is one memory chosen for a prompt, with the scores it was chosen on. Cosine and BM25
// are zero when the memory was included without being scored against the goal.
type Selected struct {
	Node   store.MemoryNode
	Cosine float64
	BM25   float64
}

// Select returns the memories that belong in a prompt for goal, in the store's stable order so
// the same memories and goal always produce the same prompt bytes. Graveyard entries
// (negative_path) are not memories in this sense and are never returned.
func (s *Service) Select(ctx context.Context, scopes []string, goal string, p SelectPolicy) ([]Selected, error) {
	nodes, err := s.store.ListActiveMemoryByScopes(ctx, scopes, nil)
	if err != nil {
		return nil, err
	}
	var all []store.MemoryNode
	for _, n := range nodes {
		if n.Kind != kindNegativePath {
			all = append(all, n)
		}
	}
	if len(all) == 0 {
		return nil, nil
	}
	goal = strings.TrimSpace(goal)

	// Without a goal there is nothing to be relevant to.
	if p.Off || goal == "" {
		return s.selectUngated(ctx, scopes, all, goal, p.MaxTotal)
	}

	var directives, facts []store.MemoryNode
	for _, n := range all {
		if n.Kind == kindFact {
			facts = append(facts, n)
		} else {
			directives = append(directives, n)
		}
	}

	keep := make(map[string]Selected, len(all))
	if p.MaxTotal > 0 && len(directives) > p.MaxTotal {
		ranked, err := s.rank(ctx, directives, goal)
		if err != nil {
			return nil, err
		}
		for _, r := range ranked {
			if len(keep) == p.MaxTotal {
				break
			}
			keep[r.Node.ID] = r
		}
	} else {
		for _, n := range directives {
			keep[n.ID] = Selected{Node: n}
		}
	}

	room := -1
	if p.MaxTotal > 0 {
		room = p.MaxTotal - len(keep)
	}
	maxFacts := p.MaxFacts
	if maxFacts == 0 {
		maxFacts = DefaultMaxFacts
	}
	if maxFacts > 0 && (room < 0 || maxFacts < room) {
		room = maxFacts
	}
	if len(facts) > 0 && room != 0 {
		ranked, err := s.rank(ctx, facts, goal)
		if err != nil {
			return nil, err
		}
		minCos := s.minFactCosine(p)
		taken := 0
		for _, r := range ranked {
			if room > 0 && taken == room {
				break
			}
			if minCos > 0 && r.Cosine < minCos {
				continue
			}
			keep[r.Node.ID] = r
			taken++
		}
	}

	out := make([]Selected, 0, len(keep))
	for _, n := range all {
		if sel, ok := keep[n.ID]; ok {
			out = append(out, sel)
		}
	}
	return out, nil
}

// selectUngated is the behaviour before the gate: everything, or the top MaxTotal by rank when
// there is a goal to rank against.
func (s *Service) selectUngated(ctx context.Context, scopes []string, all []store.MemoryNode, goal string, maxTotal int) ([]Selected, error) {
	if maxTotal > 0 && len(all) > maxTotal && goal != "" {
		hits, err := s.Search(ctx, scopes, []string{"rule", kindFact, "preference"}, goal, maxTotal)
		if err == nil && len(hits) > 0 {
			out := make([]Selected, 0, len(hits))
			for _, h := range hits {
				out = append(out, Selected{Node: h.Node, Cosine: h.CosineScore, BM25: h.BM25Score})
			}
			return out, nil
		}
	}
	out := make([]Selected, 0, len(all))
	for _, n := range all {
		out = append(out, Selected{Node: n})
	}
	return out, nil
}

// rank orders nodes by relevance to goal. Nodes with no lexical or vector match are absent.
func (s *Service) rank(ctx context.Context, nodes []store.MemoryNode, goal string) ([]Selected, error) {
	hits, err := s.searchNodes(ctx, nodes, goal, len(nodes))
	if err != nil {
		return nil, err
	}
	out := make([]Selected, 0, len(hits))
	for _, h := range hits {
		out = append(out, Selected{Node: h.Node, Cosine: h.CosineScore, BM25: h.BM25Score})
	}
	return out, nil
}

func (s *Service) minFactCosine(p SelectPolicy) float64 {
	switch {
	case p.MinFactCosine < 0:
		return 0
	case p.MinFactCosine > 0:
		return p.MinFactCosine
	case s.embedder != nil && strings.HasPrefix(s.embedder.ModelID(), simHashPrefix):
		return DefaultSimHashMinCosine
	default:
		return 0
	}
}
