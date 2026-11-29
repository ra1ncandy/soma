package rle

import (
	"bytes"
	"errors"
	"fmt"
	"math/rand"
	"testing"
)

func refDecode(in []byte) ([]byte, error) {
	out := []byte{}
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
			if len(out)+n > 4096 {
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
		if len(out)+c > 4096 {
			return nil, ErrTooLarge
		}
		for j := 0; j < c; j++ {
			out = append(out, v)
		}
	}
	return out, nil
}

func safeDecode(in []byte) (out []byte, err error, panicked interface{}) {
	defer func() { panicked = recover() }()
	out, err = Decode(in)
	return
}

func check(t *testing.T, name string, in []byte) {
	t.Helper()
	// Fresh copy with capacity == length, so no stale bytes can be read past the end.
	cp := append(make([]byte, 0, len(in)), in...)
	got, err, p := safeDecode(cp)
	if p != nil {
		t.Fatalf("%s: Decode panicked: %v (input %d bytes)", name, p, len(in))
	}
	want, werr := refDecode(in)
	if (err == nil) != (werr == nil) || (werr != nil && !errors.Is(err, werr)) {
		t.Fatalf("%s: error = %v, want %v (input %d bytes)", name, err, werr, len(in))
	}
	if werr != nil {
		if got != nil {
			t.Fatalf("%s: non-nil output on error", name)
		}
		return
	}
	if !bytes.Equal(got, want) {
		t.Fatalf("%s: output differs (got %d bytes, want %d)", name, len(got), len(want))
	}
}

func runsTo(total int, v byte) []byte {
	var s []byte
	for total > 0 {
		c := total
		if c > 255 {
			c = 255
		}
		s = append(s, byte(c), v)
		total -= c
	}
	return s
}

func lit(b []byte) []byte { return append([]byte{0, byte(len(b))}, b...) }

func TestBoundaries(t *testing.T) {
	for _, total := range []int{1, 255, 256, 1023, 1024, 1025, 1026, 1279, 2047, 2048, 2049, 4000, 4095, 4096, 4097, 4351, 5000, 10000} {
		check(t, fmt.Sprintf("runs%d", total), runsTo(total, 7))
		check(t, fmt.Sprintf("lit+runs%d", total), append(lit([]byte("hello")), runsTo(total, 9)...))
		check(t, fmt.Sprintf("runs+lit%d", total), append(runsTo(total, 3), lit(bytes.Repeat([]byte{1}, 255))...))
	}
	for _, total := range []int{255, 256, 1024, 2000, 4096, 4097} {
		var s []byte
		left := total
		for left > 0 {
			k := left
			if k > 255 {
				k = 255
			}
			s = append(s, lit(bytes.Repeat([]byte{byte(left)}, k))...)
			left -= k
		}
		check(t, fmt.Sprintf("literals%d", total), s)
	}
	max := runsTo(4096, 5)
	got, err := Decode(max)
	if err != nil || len(got) != 4096 {
		t.Fatalf("exactly 4096 bytes must decode: len=%d err=%v", len(got), err)
	}
	if _, err := Decode(append(max, 1, 5)); !errors.Is(err, ErrTooLarge) {
		t.Fatalf("4097 bytes must be ErrTooLarge, got %v", err)
	}
}

func TestTruncations(t *testing.T) {
	for _, pre := range []int{0, 10, 1000, 1024, 1500, 3900, 4090, 4096} {
		base := runsTo(pre, 2)
		for _, tail := range [][]byte{
			{4}, {0}, {0, 5}, {0, 5, 1, 2}, {0, 255}, {0, 255, 1, 2, 3}, {0, 200, 9}, {0, 20, 1, 2, 3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 13, 14, 15, 16, 17, 18, 19},
			append(lit([]byte("ok")), 0, 100, 1),
		} {
			s := append(append([]byte{}, base...), tail...)
			check(t, fmt.Sprintf("trunc pre=%d tail=%v", pre, tail), s)
		}
	}
}

func TestRandomStreams(t *testing.T) {
	r := rand.New(rand.NewSource(20240611))
	for iter := 0; iter < 30000; iter++ {
		var s []byte
		switch r.Intn(5) {
		case 0: // garbage
			s = make([]byte, r.Intn(40))
			r.Read(s)
		case 1: // well-formed small
			for k := r.Intn(8); k >= 0; k-- {
				if r.Intn(2) == 0 {
					s = append(s, byte(1+r.Intn(255)), byte(r.Intn(256)))
				} else {
					b := make([]byte, r.Intn(30))
					r.Read(b)
					s = append(s, lit(b)...)
				}
			}
		case 2: // big, around the interesting sizes
			targets := []int{1000, 1023, 1024, 1025, 1100, 2048, 2049, 4000, 4095, 4096, 4097, 4200}
			s = runsTo(targets[r.Intn(len(targets))]+r.Intn(3)-1, byte(r.Intn(256)))
			if r.Intn(2) == 0 {
				b := make([]byte, r.Intn(256))
				r.Read(b)
				s = append(lit(b), s...)
			}
		case 3: // mixed big, possibly cut short
			for k := 1 + r.Intn(30); k > 0; k-- {
				if r.Intn(3) == 0 {
					b := make([]byte, r.Intn(256))
					r.Read(b)
					s = append(s, lit(b)...)
				} else {
					s = append(s, byte(1+r.Intn(255)), byte(r.Intn(256)))
				}
			}
			if r.Intn(2) == 0 && len(s) > 0 {
				s = s[:r.Intn(len(s))]
			}
		case 4: // literal with a short payload after a big prefix
			s = runsTo(r.Intn(4200), 1)
			n := r.Intn(256)
			s = append(s, 0, byte(n))
			p := make([]byte, r.Intn(n+1))
			s = append(s, p...)
		}
		check(t, fmt.Sprintf("random#%d", iter), s)
	}
}
