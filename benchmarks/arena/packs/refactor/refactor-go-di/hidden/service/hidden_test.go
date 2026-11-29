package service_test

import (
	"errors"
	"fmt"
	"strings"
	"sync"
	"testing"
	"time"

	"notify/config"
	"notify/mailer"
	"notify/service"
	"notify/store"
)

type fakeClock struct {
	mu sync.Mutex
	t  time.Time
}

func (f *fakeClock) Now() time.Time {
	f.mu.Lock()
	defer f.mu.Unlock()
	return f.t
}

func (f *fakeClock) set(t time.Time) {
	f.mu.Lock()
	f.t = t
	f.mu.Unlock()
}

var t0 = time.Date(2024, 1, 2, 3, 4, 5, 0, time.UTC)

func build(t *testing.T, kv map[string]string, users ...store.User) (*service.Service, *mailer.Recorder, *fakeClock) {
	t.Helper()
	cfg, err := config.Load(kv)
	if err != nil {
		t.Fatal(err)
	}
	st := store.New()
	for _, u := range users {
		if err := st.AddUser(u); err != nil {
			t.Fatal(err)
		}
	}
	rec := &mailer.Recorder{}
	clk := &fakeClock{t: t0}
	svc, err := service.New(service.Deps{Clock: clk, Config: cfg, Store: st, Mailer: rec})
	if err != nil {
		t.Fatal(err)
	}
	return svc, rec, clk
}

func TestSlidingWindow(t *testing.T) {
	svc, rec, clk := build(t, map[string]string{"rate_limit": "2", "window": "1m"}, store.User{ID: "u", Email: "u@x"})
	try := func(off time.Duration) error {
		clk.set(t0.Add(off))
		return svc.Notify("u", "s", "b")
	}
	steps := []struct {
		off  time.Duration
		want bool
	}{
		{0, true}, {10 * time.Second, true}, {20 * time.Second, false}, {59 * time.Second, false},
		{59999 * time.Millisecond, false},
		{60 * time.Second, true},  // the event at +0 left the window exactly now
		{61 * time.Second, false}, // +10 and +60 are inside
		{69 * time.Second, false},
		{70 * time.Second, true}, // +10 has left; refused calls recorded nothing
	}
	for _, s := range steps {
		err := try(s.off)
		if s.want && err != nil {
			t.Fatalf("at %v: %v", s.off, err)
		}
		if !s.want && !errors.Is(err, service.ErrRateLimited) {
			t.Fatalf("at %v: want rate limited, got %v", s.off, err)
		}
	}
	if n := len(rec.Messages()); n != 4 {
		t.Fatalf("sent %d", n)
	}
	if s := svc.Stats(); s.Sent != 4 || s.Dropped != 5 {
		t.Fatalf("%+v", s)
	}
}

func TestMessageContents(t *testing.T) {
	svc, rec, clk := build(t, map[string]string{"from": "ops@corp.io"}, store.User{ID: "u", Email: "u@x"})
	clk.set(time.Date(2024, 5, 6, 7, 8, 9, 0, time.FixedZone("x", 2*3600)))
	if err := svc.Notify("u", "Subj", "Hello"); err != nil {
		t.Fatal(err)
	}
	m := rec.Messages()[0]
	want := mailer.Message{From: "ops@corp.io", To: "u@x", Subject: "Subj", Body: "Hello\n-- sent at 2024-05-06T05:08:09Z"}
	if m != want {
		t.Fatalf("%+v", m)
	}
}

func TestErrors(t *testing.T) {
	svc, rec, _ := build(t, nil, store.User{ID: "u", Email: "u@x"})
	err := svc.Notify("ghost", "s", "b")
	if !errors.Is(err, service.ErrNoUser) || !strings.Contains(err.Error(), "ghost") {
		t.Fatal(err)
	}
	if s := svc.Stats(); s.Dropped != 0 || s.Sent != 0 {
		t.Fatalf("%+v", s)
	}
	boom := errors.New("smtp down")
	rec.Fail = boom
	err = svc.Notify("u", "s", "b")
	if !errors.Is(err, boom) || !strings.HasPrefix(err.Error(), "send: ") {
		t.Fatal(err)
	}
	if s := svc.Stats(); s.Dropped != 0 || s.Sent != 0 {
		t.Fatalf("%+v", s)
	}
}

func TestNewDefaultsAndValidation(t *testing.T) {
	if _, err := service.New(service.Deps{}); err == nil || err.Error() != "service: mailer is required" {
		t.Fatal(err)
	}
	rec := &mailer.Recorder{}
	svc, err := service.New(service.Deps{Mailer: rec})
	if err != nil {
		t.Fatal(err)
	}
	if svc.Store() == nil {
		t.Fatal("no default store")
	}
	svc.Store().AddUser(store.User{ID: "u", Email: "u@x"})
	for i := 0; i < 3; i++ {
		if err := svc.Notify("u", "s", "b"); err != nil {
			t.Fatalf("default limit is 3: %v", err)
		}
	}
	if err := svc.Notify("u", "s", "b"); !errors.Is(err, service.ErrRateLimited) {
		t.Fatal(err)
	}
	m := rec.Messages()[0]
	if m.From != "noreply@example.com" || !strings.Contains(m.Body, "\n-- sent at 20") {
		t.Fatalf("%+v", m)
	}
	if s := svc.Stats(); s.Sent != 3 || s.Dropped != 1 {
		t.Fatalf("%+v", s)
	}
}

func TestInstancesShareNothing(t *testing.T) {
	cfg, _ := config.Load(map[string]string{"rate_limit": "1"})
	clk := &fakeClock{t: t0}
	rec := &mailer.Recorder{}
	mk := func() *service.Service {
		st := store.New()
		st.AddUser(store.User{ID: "u", Email: "u@x"})
		s, err := service.New(service.Deps{Clock: clk, Config: cfg, Store: st, Mailer: rec})
		if err != nil {
			t.Fatal(err)
		}
		return s
	}
	a, b := mk(), mk()
	if err := a.Notify("u", "s", "b"); err != nil {
		t.Fatal(err)
	}
	if err := b.Notify("u", "s", "b"); err != nil {
		t.Fatalf("second service must have its own limiter: %v", err)
	}
	if err := a.Notify("u", "s", "b"); !errors.Is(err, service.ErrRateLimited) {
		t.Fatal(err)
	}
	if sa, sb := a.Stats(), b.Stats(); sa.Sent != 1 || sa.Dropped != 1 || sb.Sent != 1 || sb.Dropped != 0 {
		t.Fatalf("%+v %+v", sa, sb)
	}
	if a.Store() == b.Store() {
		t.Fatal("stores shared")
	}
	if len(rec.Messages()) != 2 {
		t.Fatal("the shared recorder should have both messages")
	}
}

func TestDigest(t *testing.T) {
	users := []store.User{
		{ID: "d", Email: "d@x", Digest: true}, {ID: "a", Email: "a@x", Digest: true},
		{ID: "n", Email: "n@x"}, {ID: "c", Email: "c@x", Digest: true}, {ID: "b", Email: "b@x", Digest: true},
	}
	svc, rec, _ := build(t, map[string]string{"digest_max": "3", "rate_limit": "1", "from": "f@x"}, users...)
	n, err := svc.Digest()
	if err != nil || n != 3 {
		t.Fatalf("%d %v", n, err)
	}
	var to []string
	for _, m := range rec.Messages() {
		to = append(to, m.To)
		if m.Subject != "Daily digest" || m.Body != "You are one of 4 digest subscribers." || m.From != "f@x" {
			t.Fatalf("%+v", m)
		}
	}
	if fmt.Sprint(to) != "[a@x b@x c@x]" {
		t.Fatal(to)
	}
	if n, _ := svc.Digest(); n != 3 {
		t.Fatalf("digest must bypass the rate limit, sent %d", n)
	}
	if s := svc.Stats(); s.Sent != 6 || s.Dropped != 0 {
		t.Fatalf("%+v", s)
	}
	rec.Fail = errors.New("down")
	n, err = svc.Digest()
	if n != 0 || err == nil || !strings.HasPrefix(err.Error(), "send: ") {
		t.Fatalf("%d %v", n, err)
	}
}

func TestConcurrentUse(t *testing.T) {
	svc, rec, _ := build(t, map[string]string{"rate_limit": "10"}, store.User{ID: "u", Email: "u@x"})
	var wg sync.WaitGroup
	for i := 0; i < 40; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			svc.Notify("u", "s", "b")
		}()
	}
	wg.Wait()
	if n := len(rec.Messages()); n != 10 {
		t.Fatalf("sent %d, want exactly the limit", n)
	}
	if s := svc.Stats(); s.Sent != 10 || s.Dropped != 30 {
		t.Fatalf("%+v", s)
	}
}
