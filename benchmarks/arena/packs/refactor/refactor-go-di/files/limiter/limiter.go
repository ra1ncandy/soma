// Package limiter implements a sliding-window rate limit per key.
package limiter

import (
	"sync"
	"time"

	"notify/clock"
	"notify/config"
)

var (
	mu     sync.Mutex
	events = map[string][]time.Time{}
)

// Allow reports whether key may act now. An event counts against the key for config Window after
// it happened; the key is allowed while fewer than config RateLimit events are still inside the
// window. An allowed call records the event; a refused call records nothing.
func Allow(key string) bool {
	cfg := config.Get()
	now := clock.Now()
	mu.Lock()
	defer mu.Unlock()
	cutoff := now.Add(-cfg.Window)
	kept := events[key][:0]
	for _, t := range events[key] {
		if t.After(cutoff) {
			kept = append(kept, t)
		}
	}
	if len(kept) >= cfg.RateLimit {
		events[key] = kept
		return false
	}
	events[key] = append(kept, now)
	return true
}

// Reset forgets all events (tests).
func Reset() {
	mu.Lock()
	defer mu.Unlock()
	events = map[string][]time.Time{}
}
