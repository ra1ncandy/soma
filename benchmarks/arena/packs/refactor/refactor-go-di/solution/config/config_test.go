package config

import (
	"testing"
	"time"
)

func TestLoad(t *testing.T) {
	c, err := Load(map[string]string{"rate_limit": "7", "window": "30s", "from": "a@b.c", "extra": "x"})
	if err != nil {
		t.Fatal(err)
	}
	if c.RateLimit != 7 || c.Window != 30*time.Second || c.From != "a@b.c" || c.DigestMax != 5 {
		t.Fatalf("%+v", c)
	}
	if _, err := Load(map[string]string{"rate_limit": "0"}); err == nil || err.Error() != `config: bad rate_limit "0"` {
		t.Fatal(err)
	}
}
