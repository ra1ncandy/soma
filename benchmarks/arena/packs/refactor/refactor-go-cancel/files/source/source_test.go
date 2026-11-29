package source

import (
	"io"
	"testing"
)

func TestLinesAndChan(t *testing.T) {
	l := NewLines([]string{"a", "b"})
	r, _ := l.Next()
	if r.ID != 1 || r.Raw != "a" {
		t.Fatal(r)
	}
	l.Next()
	if _, err := l.Next(); err != io.EOF {
		t.Fatal(err)
	}
	c := make(chan string, 2)
	c <- "x"
	close(c)
	s := NewChan(c)
	if r, _ := s.Next(); r.Raw != "x" {
		t.Fatal(r)
	}
	if _, err := s.Next(); err != io.EOF {
		t.Fatal(err)
	}
}
