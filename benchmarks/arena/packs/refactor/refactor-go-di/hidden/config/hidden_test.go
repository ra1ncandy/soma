package config_test

import (
	"errors"
	"fmt"
	"sync"
	"testing"
	"time"

	"notify/clock"
	"notify/config"
	"notify/limiter"
	"notify/mailer"
	"notify/metrics"
	"notify/store"
)

type fakeClock struct{ t time.Time }

func (f *fakeClock) Now() time.Time { return f.t }

func TestClock(t *testing.T) {
	var c clock.Clock = clock.System{}
	if d := time.Since(c.Now()); d < -time.Second || d > time.Second {
		t.Fatal(d)
	}
}

func TestConfig(t *testing.T) {
	d := config.Defaults()
	if d.RateLimit != 3 || d.Window != time.Minute || d.From != "noreply@example.com" || d.DigestMax != 5 {
		t.Fatalf("%+v", d)
	}
	c, err := config.Load(map[string]string{"rate_limit": "7", "window": "30s", "from": "a@b", "digest_max": "9", "zzz": "1"})
	if err != nil || c != (config.Config{RateLimit: 7, Window: 30 * time.Second, From: "a@b", DigestMax: 9}) {
		t.Fatalf("%+v %v", c, err)
	}
	other, _ := config.Load(nil)
	if other != d {
		t.Fatalf("a previous Load leaked: %+v", other)
	}
	for k, v := range map[string]string{"rate_limit": "x", "window": "-1s", "digest_max": "0", "window2": ""} {
		_, err := config.Load(map[string]string{k: v})
		if k == "window2" {
			if err != nil {
				t.Fatal(err)
			}
			continue
		}
		if err == nil || err.Error() != fmt.Sprintf("config: bad %s %q", k, v) {
			t.Fatalf("%s: %v", k, err)
		}
	}
	if c, err := config.Load(map[string]string{"rate_limit": "0"}); err == nil || c != (config.Config{}) {
		t.Fatal(c, err)
	}
}

func TestLimiter(t *testing.T) {
	clk := &fakeClock{t: time.Unix(1000, 0)}
	l := limiter.New(clk, 2, 10*time.Second)
	l2 := limiter.New(clk, 1, 10*time.Second)
	if !l.Allow("a") || !l.Allow("a") || l.Allow("a") {
		t.Fatal("limit 2")
	}
	if !l.Allow("b") {
		t.Fatal("keys are independent")
	}
	if !l2.Allow("a") {
		t.Fatal("limiters are independent")
	}
	clk.t = clk.t.Add(10 * time.Second)
	if !l.Allow("a") {
		t.Fatal("window passed")
	}
}

func TestStore(t *testing.T) {
	a, b := store.New(), store.New()
	if err := a.AddUser(store.User{ID: "2", Email: "2@x"}); err != nil {
		t.Fatal(err)
	}
	a.AddUser(store.User{ID: "1", Email: "1@x"})
	if err := a.AddUser(store.User{ID: "1"}); !errors.Is(err, store.ErrExists) {
		t.Fatal(err)
	}
	if _, ok := b.GetUser("1"); ok {
		t.Fatal("stores share state")
	}
	if u, ok := a.GetUser("2"); !ok || u.Email != "2@x" {
		t.Fatal(u, ok)
	}
	all := a.AllUsers()
	if len(all) != 2 || all[0].ID != "1" || all[1].ID != "2" || len(b.AllUsers()) != 0 {
		t.Fatalf("%+v", all)
	}
}

func TestMetrics(t *testing.T) {
	a, b := metrics.New(), metrics.New()
	var wg sync.WaitGroup
	for i := 0; i < 50; i++ {
		wg.Add(1)
		go func() { defer wg.Done(); a.IncSent(); a.IncDropped(); a.IncDropped() }()
	}
	wg.Wait()
	if s := a.Snapshot(); s != (metrics.Snapshot{Sent: 50, Dropped: 100}) {
		t.Fatalf("%+v", s)
	}
	if s := b.Snapshot(); s != (metrics.Snapshot{}) {
		t.Fatalf("%+v", s)
	}
}

func TestRecorder(t *testing.T) {
	r := &mailer.Recorder{}
	var s mailer.Sender = r
	s.Send(mailer.Message{To: "x"})
	if m := r.Messages(); len(m) != 1 || m[0].To != "x" {
		t.Fatal(m)
	}
	r.Messages()[0].To = "mutated"
	if r.Messages()[0].To != "x" {
		t.Fatal("Messages must return a copy")
	}
}
