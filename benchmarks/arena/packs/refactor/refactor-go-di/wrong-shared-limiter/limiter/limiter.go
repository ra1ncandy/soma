// Package limiter implements a sliding-window rate limit per key.
package limiter

import (
	"sync"
	"time"

	"notify/clock"
)

// Limiter allows at most limit events per key inside any window.
var shared = map[string][]time.Time{}

type Limiter struct {
	clk    clock.Clock
	limit  int
	window time.Duration
	mu     sync.Mutex
	events map[string][]time.Time
}

// New returns a Limiter reading time from clk.
func New(clk clock.Clock, limit int, window time.Duration) *Limiter {
	return &Limiter{clk: clk, limit: limit, window: window, events: shared}
}

// Allow reports whether key may act now. An event counts against the key for the window after it
// happened; the key is allowed while fewer than limit events are still inside the window. An
// allowed call records the event; a refused call records nothing.
func (l *Limiter) Allow(key string) bool {
	now := l.clk.Now()
	l.mu.Lock()
	defer l.mu.Unlock()
	cutoff := now.Add(-l.window)
	kept := l.events[key][:0]
	for _, t := range l.events[key] {
		if t.After(cutoff) {
			kept = append(kept, t)
		}
	}
	if len(kept) >= l.limit {
		l.events[key] = kept
		return false
	}
	l.events[key] = append(kept, now)
	return true
}
