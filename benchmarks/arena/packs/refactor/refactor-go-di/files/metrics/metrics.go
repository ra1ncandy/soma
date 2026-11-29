// Package metrics counts what the service did.
package metrics

import "sync/atomic"

var (
	sent    atomic.Int64
	dropped atomic.Int64
)

// Snapshot is a point-in-time copy of the counters.
type Snapshot struct{ Sent, Dropped int64 }

func IncSent()    { sent.Add(1) }
func IncDropped() { dropped.Add(1) }

// Get returns the current counter values.
func Get() Snapshot { return Snapshot{Sent: sent.Load(), Dropped: dropped.Load()} }

// Reset zeroes the counters (tests).
func Reset() {
	sent.Store(0)
	dropped.Store(0)
}
