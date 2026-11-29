package rle

import (
	"bytes"
	"errors"
	"testing"
)

func TestDecodeBasics(t *testing.T) {
	cases := []struct {
		in   []byte
		want []byte
	}{
		{nil, []byte{}},
		{[]byte{3, 'a'}, []byte("aaa")},
		{[]byte{0, 2, 'x', 'y'}, []byte("xy")},
		{[]byte{2, 'a', 0, 1, 'b', 1, 'c'}, []byte("aabc")},
		{[]byte{0, 0}, []byte{}},
	}
	for _, c := range cases {
		got, err := Decode(c.in)
		if err != nil || !bytes.Equal(got, c.want) {
			t.Errorf("Decode(%v) = %q, %v; want %q", c.in, got, err, c.want)
		}
	}
}

func TestErrors(t *testing.T) {
	if _, err := Decode([]byte{5}); !errors.Is(err, ErrTruncated) {
		t.Errorf("run without value: %v", err)
	}
	if _, err := Decode([]byte{0}); !errors.Is(err, ErrTruncated) {
		t.Errorf("literal without length: %v", err)
	}
	big := bytes.Repeat([]byte{255, 'z'}, 17) // 4335 bytes
	if _, err := Decode(big); !errors.Is(err, ErrTooLarge) {
		t.Errorf("too large: %v", err)
	}
}
