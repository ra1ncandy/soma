package source_test

import (
	"context"
	"errors"
	"io"
	"testing"
	"time"

	"etl/source"
)

func TestLines(t *testing.T) {
	ctx, cancel := context.WithCancel(context.Background())
	l := source.NewLines([]string{"a", "b"})
	r, err := l.Next(ctx)
	if err != nil || r.ID != 1 || r.Raw != "a" {
		t.Fatal(r, err)
	}
	cancel()
	if _, err := l.Next(ctx); !errors.Is(err, context.Canceled) {
		t.Fatal(err)
	}
	r, err = l.Next(context.Background())
	if err != nil || r.ID != 2 || r.Raw != "b" {
		t.Fatalf("a cancelled Next must not consume a record: %v %v", r, err)
	}
	if _, err := l.Next(context.Background()); err != io.EOF {
		t.Fatal(err)
	}
}

func TestChan(t *testing.T) {
	c := make(chan string, 3)
	c <- "x"
	s := source.NewChan(c)
	r, err := s.Next(context.Background())
	if err != nil || r.ID != 1 || r.Raw != "x" {
		t.Fatal(r, err)
	}
	ctx, cancel := context.WithTimeout(context.Background(), 30*time.Millisecond)
	defer cancel()
	start := time.Now()
	if _, err := s.Next(ctx); !errors.Is(err, context.DeadlineExceeded) || time.Since(start) > 2*time.Second {
		t.Fatal(err)
	}
	c <- "y"
	close(c)
	if r, err := s.Next(context.Background()); err != nil || r.ID != 2 || r.Raw != "y" {
		t.Fatal(r, err)
	}
	if _, err := s.Next(context.Background()); err != io.EOF {
		t.Fatal(err)
	}
}
