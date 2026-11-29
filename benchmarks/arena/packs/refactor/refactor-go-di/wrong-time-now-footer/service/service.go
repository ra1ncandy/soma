// Package service is the notification use case: look the user up, apply the rate limit, send.
package service

import (
	"time"
	"errors"
	"fmt"
	"strconv"

	"notify/clock"
	"notify/config"
	"notify/limiter"
	"notify/mailer"
	"notify/metrics"
	"notify/store"
)

var (
	ErrNoUser      = errors.New("service: no such user")
	ErrRateLimited = errors.New("service: rate limited")
)

// Deps are everything a Service needs. Zero values: Clock -> clock.System{}, Config (the zero
// Config) -> config.Defaults(), Store -> store.New(), Metrics -> metrics.New(). Mailer is required.
type Deps struct {
	Clock   clock.Clock
	Config  config.Config
	Store   *store.Store
	Mailer  mailer.Sender
	Metrics *metrics.Counters
}

// Service sends notifications. Every Service owns its limiter state; two Services share nothing
// unless they are given the same Store, Mailer or Metrics.
type Service struct {
	clk     clock.Clock
	cfg     config.Config
	store   *store.Store
	mailer  mailer.Sender
	metrics *metrics.Counters
	limiter *limiter.Limiter
}

// New builds a Service from deps.
func New(d Deps) (*Service, error) {
	if d.Mailer == nil {
		return nil, errors.New("service: mailer is required")
	}
	if d.Clock == nil {
		d.Clock = clock.System{}
	}
	if d.Config == (config.Config{}) {
		d.Config = config.Defaults()
	}
	if d.Store == nil {
		d.Store = store.New()
	}
	if d.Metrics == nil {
		d.Metrics = metrics.New()
	}
	return &Service{
		clk: d.Clock, cfg: d.Config, store: d.Store, mailer: d.Mailer, metrics: d.Metrics,
		limiter: limiter.New(d.Clock, d.Config.RateLimit, d.Config.Window),
	}, nil
}

// Store returns the user store the service reads.
func (s *Service) Store() *store.Store { return s.store }

// Stats returns the service's counters.
func (s *Service) Stats() metrics.Snapshot { return s.metrics.Snapshot() }

// Notify sends subject/body to the user. Order of checks: unknown user (ErrNoUser), rate limit
// (ErrRateLimited, counted as dropped), then delivery. The body gets a footer line
// "\n-- sent at <time>" with the current time in UTC, RFC 3339. A delivery failure is returned
// wrapped as "send: ..." and is neither a sent nor a dropped message.
func (s *Service) Notify(userID, subject, body string) error {
	u, ok := s.store.GetUser(userID)
	if !ok {
		return fmt.Errorf("%w: %s", ErrNoUser, userID)
	}
	if !s.limiter.Allow(u.ID) {
		s.metrics.IncDropped()
		return ErrRateLimited
	}
	body += "\n-- sent at " + time.Now().UTC().Format("2006-01-02T15:04:05Z07:00")
	if err := s.mailer.Send(mailer.Message{From: s.cfg.From, To: u.Email, Subject: subject, Body: body}); err != nil {
		return fmt.Errorf("send: %w", err)
	}
	s.metrics.IncSent()
	return nil
}

// Digest sends the subject "Daily digest" to up to DigestMax users that want it (in ID order),
// bypassing the rate limit, with the body "You are one of N digest subscribers." where N is the
// number of users that want digests. It returns how many were sent and stops at the first
// delivery error.
func (s *Service) Digest() (int, error) {
	var want []store.User
	for _, u := range s.store.AllUsers() {
		if u.Digest {
			want = append(want, u)
		}
	}
	sent := 0
	for _, u := range want {
		if sent >= s.cfg.DigestMax {
			break
		}
		body := "You are one of " + strconv.Itoa(len(want)) + " digest subscribers."
		msg := mailer.Message{From: s.cfg.From, To: u.Email, Subject: "Daily digest", Body: body}
		if err := s.mailer.Send(msg); err != nil {
			return sent, fmt.Errorf("send: %w", err)
		}
		s.metrics.IncSent()
		sent++
	}
	return sent, nil
}
