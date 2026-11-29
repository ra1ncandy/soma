package source

import (
	"context"
	"errors"
	"io"
	"testing"
	"time"
)

func TestLinesAndChan(t *testing.T) {
	ctx := context.Background()
	l := NewLines([]string{"a", "b"})
	r, _ := l.Next(ctx)
	if r.ID != 1 || r.Raw != "a" {
		t.Fatal(r)
	}
	l.Next(ctx)
	if _, err := l.Next(ctx); err != io.EOF {
		t.Fatal(err)
	}
	c := make(chan string, 2)
	c <- "x"
	close(c)
	s := NewChan(c)
	if r, _ := s.Next(ctx); r.Raw != "x" {
		t.Fatal(r)
	}
	if _, err := s.Next(ctx); err != io.EOF {
		t.Fatal(err)
	}
}

func TestChanNextStopsOnCancel(t *testing.T) {
	ctx, cancel := context.WithTimeout(context.Background(), 20*time.Millisecond)
	defer cancel()
	_, err := NewChan(make(chan string)).Next(ctx)
	if !errors.Is(err, context.DeadlineExceeded) {
		t.Fatal(err)
	}
}
