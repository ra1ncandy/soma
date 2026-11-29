// Package rle decodes the run/literal stream format described in SPEC.md.
package rle

import "errors"

// MaxOutput is the largest decoded output Decode accepts.
const MaxOutput = 4096

var (
	ErrTruncated = errors.New("rle: truncated stream")
	ErrTooLarge  = errors.New("rle: decoded output too large")
)

// Decode decodes in.
func Decode(in []byte) ([]byte, error) {
	out := make([]byte, 0, 1024) // most payloads are small
	i := 0
	for i < len(in) {
		c := int(in[i])
		i++
		if c == 0 {
			if i >= len(in) {
				return nil, ErrTruncated
			}
			n := int(in[i])
			i++
			if i+n > len(in) {
				return nil, ErrTruncated
			}
			if len(out)+n > MaxOutput {
				return nil, ErrTooLarge
			}
			out = append(out, in[i:i+n]...)
			i += n
			continue
		}
		if i >= len(in) {
			return nil, ErrTruncated
		}
		v := in[i]
		i++
		if len(out)+c > MaxOutput {
			return nil, ErrTooLarge
		}
		for j := 0; j < c; j++ {
			out = append(out, v)
		}
	}
	return out, nil
}
