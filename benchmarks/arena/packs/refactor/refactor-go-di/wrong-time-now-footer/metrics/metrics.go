// Package metrics counts what the service did.
package metrics

import "sync/atomic"

// Snapshot is a point-in-time copy of the counters.
type Snapshot struct{ Sent, Dropped int64 }

// Counters holds the live counters; safe for concurrent use.
type Counters struct {
	sent    atomic.Int64
	dropped atomic.Int64
}

// New returns zeroed counters.
func New() *Counters { return &Counters{} }

func (c *Counters) IncSent()    { c.sent.Add(1) }
func (c *Counters) IncDropped() { c.dropped.Add(1) }

// Snapshot returns the current counter values.
func (c *Counters) Snapshot() Snapshot {
	return Snapshot{Sent: c.sent.Load(), Dropped: c.dropped.Load()}
}
