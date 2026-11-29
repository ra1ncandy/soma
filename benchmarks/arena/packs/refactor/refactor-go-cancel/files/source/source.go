// Package source produces records.
package source

import "etl/record"

// Source hands out records one at a time. Next returns io.EOF when there are no more.
type Source interface {
	Next() (record.Record, error)
}
