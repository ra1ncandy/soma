package service

import (
	"errors"
	"strings"
	"testing"
	"time"

	"notify/config"
	"notify/mailer"
	"notify/store"
)

type fakeClock struct{ t time.Time }

func (f *fakeClock) Now() time.Time { return f.t }

func setup(t *testing.T) (*Service, *mailer.Recorder, *fakeClock) {
	t.Helper()
	cfg, err := config.Load(map[string]string{"rate_limit": "2", "window": "1m"})
	if err != nil {
		t.Fatal(err)
	}
	rec := &mailer.Recorder{}
	clk := &fakeClock{time.Date(2024, 1, 2, 3, 4, 5, 0, time.UTC)}
	st := store.New()
	st.AddUser(store.User{ID: "u1", Email: "a@x.org", Digest: true})
	svc, err := New(Deps{Clock: clk, Config: cfg, Store: st, Mailer: rec})
	if err != nil {
		t.Fatal(err)
	}
	return svc, rec, clk
}

func TestNotifyAndLimit(t *testing.T) {
	svc, rec, clk := setup(t)
	for i := 0; i < 2; i++ {
		if err := svc.Notify("u1", "hi", "body"); err != nil {
			t.Fatal(err)
		}
	}
	if err := svc.Notify("u1", "hi", "body"); !errors.Is(err, ErrRateLimited) {
		t.Fatal(err)
	}
	clk.t = clk.t.Add(61 * time.Second)
	if err := svc.Notify("u1", "hi", "body"); err != nil {
		t.Fatal(err)
	}
	msgs := rec.Messages()
	if len(msgs) != 3 || !strings.HasSuffix(msgs[0].Body, "\n-- sent at 2024-01-02T03:04:05Z") {
		t.Fatalf("%+v", msgs)
	}
	if s := svc.Stats(); s.Sent != 3 || s.Dropped != 1 {
		t.Fatal(s)
	}
	if err := svc.Notify("nobody", "s", "b"); !errors.Is(err, ErrNoUser) {
		t.Fatal(err)
	}
}
