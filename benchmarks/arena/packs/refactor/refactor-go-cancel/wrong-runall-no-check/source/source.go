// Package source produces records.
package source

import (
	"context"

	"etl/record"
)

// Source hands out records one at a time. Next returns io.EOF when there are no more, and
// ctx.Err() if the context is done before a record is available.
type Source interface {
	Next(ctx context.Context) (record.Record, error)
}
