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
func Decode(in []byte) (res []byte, err error) {
	defer func() {
		if r := recover(); r != nil {
			res, err = nil, ErrTruncated
		}
	}()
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
			if len(out)+n > MaxOutput {
				return nil, ErrTooLarge
			}
			for k := 0; k < n; k++ {
				out = append(out, in[i+k])
			}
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
		start := len(out)
		out = out[:start+c]
		for j := start; j < start+c; j++ {
			out[j] = v
		}
	}
	return out, nil
}
