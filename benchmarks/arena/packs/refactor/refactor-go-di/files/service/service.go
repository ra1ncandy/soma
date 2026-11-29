// Package service is the notification use case: look the user up, apply the rate limit, send.
package service

import (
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

// Notify sends subject/body to the user. Order of checks: unknown user (ErrNoUser), rate limit
// (ErrRateLimited, counted as dropped), then delivery. The body gets a footer line
// "\n-- sent at <time>" with the current time in UTC, RFC 3339. A delivery failure is returned
// wrapped as "send: ..." and is neither a sent nor a dropped message.
func Notify(userID, subject, body string) error {
	u, ok := store.GetUser(userID)
	if !ok {
		return fmt.Errorf("%w: %s", ErrNoUser, userID)
	}
	if !limiter.Allow(u.ID) {
		metrics.IncDropped()
		return ErrRateLimited
	}
	body += "\n-- sent at " + clock.Now().UTC().Format("2006-01-02T15:04:05Z07:00")
	if err := mailer.Send(u.Email, subject, body); err != nil {
		return fmt.Errorf("send: %w", err)
	}
	metrics.IncSent()
	return nil
}

// Digest sends the subject "Daily digest" to up to config DigestMax users that want it (in ID
// order), bypassing the rate limit, with the body "You are one of N digest subscribers." where N
// is the number of users that want digests. It returns how many were sent and stops at the first
// delivery error.
func Digest() (int, error) {
	var want []store.User
	for _, u := range store.AllUsers() {
		if u.Digest {
			want = append(want, u)
		}
	}
	max := config.Get().DigestMax
	sent := 0
	for _, u := range want {
		if sent >= max {
			break
		}
		body := "You are one of " + strconv.Itoa(len(want)) + " digest subscribers."
		if err := mailer.Send(u.Email, "Daily digest", body); err != nil {
			return sent, fmt.Errorf("send: %w", err)
		}
		metrics.IncSent()
		sent++
	}
	return sent, nil
}
