package service

import (
	"errors"
	"strings"
	"testing"
	"time"

	"notify/clock"
	"notify/config"
	"notify/limiter"
	"notify/mailer"
	"notify/metrics"
	"notify/store"
)

func setup(t *testing.T) (*mailer.Recorder, *time.Time) {
	t.Helper()
	store.Reset()
	limiter.Reset()
	metrics.Reset()
	if err := config.Load(map[string]string{"rate_limit": "2", "window": "1m"}); err != nil {
		t.Fatal(err)
	}
	rec := &mailer.Recorder{}
	mailer.Default = rec
	now := time.Date(2024, 1, 2, 3, 4, 5, 0, time.UTC)
	clock.Now = func() time.Time { return now }
	t.Cleanup(func() { clock.Now = time.Now; mailer.Default = &mailer.Recorder{} })
	store.AddUser(store.User{ID: "u1", Email: "a@x.org", Digest: true})
	return rec, &now
}

func TestNotifyAndLimit(t *testing.T) {
	rec, now := setup(t)
	for i := 0; i < 2; i++ {
		if err := Notify("u1", "hi", "body"); err != nil {
			t.Fatal(err)
		}
	}
	if err := Notify("u1", "hi", "body"); !errors.Is(err, ErrRateLimited) {
		t.Fatal(err)
	}
	*now = now.Add(61 * time.Second)
	if err := Notify("u1", "hi", "body"); err != nil {
		t.Fatal(err)
	}
	msgs := rec.Messages()
	if len(msgs) != 3 || !strings.HasSuffix(msgs[0].Body, "\n-- sent at 2024-01-02T03:04:05Z") {
		t.Fatalf("%+v", msgs)
	}
	if s := metrics.Get(); s.Sent != 3 || s.Dropped != 1 {
		t.Fatal(s)
	}
	if err := Notify("nobody", "s", "b"); !errors.Is(err, ErrNoUser) {
		t.Fatal(err)
	}
}
