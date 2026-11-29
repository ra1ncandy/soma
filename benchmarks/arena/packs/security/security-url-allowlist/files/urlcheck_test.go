package urlcheck

import (
	"errors"
	"testing"
)

var policy = Policy{Hosts: []string{"example.com", "*.example.com"}}

func TestCheckBasics(t *testing.T) {
	if err := policy.Check("https://example.com/a"); err != nil {
		t.Fatal(err)
	}
	if err := policy.Check("https://api.example.com/a"); err != nil {
		t.Fatal(err)
	}
	if err := policy.Check("https://evil.org/"); !errors.Is(err, ErrBlocked) {
		t.Fatalf("want blocked, got %v", err)
	}
	if err := policy.Check("ftp://example.com/"); !errors.Is(err, ErrBlocked) {
		t.Fatalf("want blocked, got %v", err)
	}
}

func TestFollow(t *testing.T) {
	got, err := policy.Follow("https://example.com/a", map[string]string{"https://example.com/a": "/b"})
	if err != nil || got != "https://example.com/b" {
		t.Fatalf("got %q, %v", got, err)
	}
}
