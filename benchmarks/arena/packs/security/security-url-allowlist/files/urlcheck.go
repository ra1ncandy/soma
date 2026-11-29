// Package urlcheck decides whether a server may fetch a user-supplied URL.
package urlcheck

import (
	"errors"
	"net/url"
	"strings"
)

var (
	// ErrBlocked means the URL is not allowed by the policy.
	ErrBlocked = errors.New("urlcheck: URL blocked")
	// ErrTooManyRedirects means a redirect chain was too long.
	ErrTooManyRedirects = errors.New("urlcheck: too many redirects")
)

// Policy is an allow-list of hosts. An entry is either an exact host name
// ("example.com") or a wildcard ("*.example.com").
type Policy struct {
	Hosts []string
}

// Check returns nil when raw may be fetched.
func (p Policy) Check(raw string) error {
	if !strings.HasPrefix(raw, "http://") && !strings.HasPrefix(raw, "https://") {
		return ErrBlocked
	}
	u, err := url.Parse(raw)
	if err != nil {
		return ErrBlocked
	}
	host := strings.ToLower(u.Hostname())
	for _, h := range p.Hosts {
		h = strings.ToLower(h)
		if strings.HasSuffix(host, strings.TrimPrefix(h, "*")) {
			return nil
		}
	}
	return ErrBlocked
}

const maxHops = 10

// Follow models fetching start: redirects maps a URL to the Location header its
// response carries. It returns the URL that finally answers.
func (p Policy) Follow(start string, redirects map[string]string) (string, error) {
	if err := p.Check(start); err != nil {
		return "", err
	}
	cur := start
	for hops := 0; ; hops++ {
		loc, ok := redirects[cur]
		if !ok {
			return cur, nil
		}
		if hops >= maxHops {
			return "", ErrTooManyRedirects
		}
		base, err := url.Parse(cur)
		if err != nil {
			return "", ErrBlocked
		}
		next, err := url.Parse(loc)
		if err != nil {
			return "", ErrBlocked
		}
		cur = base.ResolveReference(next).String()
	}
}
