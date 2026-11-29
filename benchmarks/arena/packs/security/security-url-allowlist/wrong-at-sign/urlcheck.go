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

func hostChars(h string) bool {
	if h == "" || h[0] == '.' || h[len(h)-1] == '.' || strings.Contains(h, "..") {
		return false
	}
	for i := 0; i < len(h); i++ {
		c := h[i]
		switch {
		case c >= 'a' && c <= 'z', c >= '0' && c <= '9', c == '-', c == '.':
		default:
			return false
		}
	}
	return true
}

// Check returns nil when raw may be fetched.
func (p Policy) Check(raw string) error {
	for i := 0; i < len(raw); i++ {
		if c := raw[i]; c <= 0x20 || c == 0x7f || c == '\\' || c == '@' {
			return ErrBlocked
		}
	}
	u, err := url.Parse(raw)
	if err != nil {
		return ErrBlocked
	}
	if s := strings.ToLower(u.Scheme); s != "http" && s != "https" {
		return ErrBlocked
	}
	if !strings.HasPrefix(raw[len(u.Scheme)+1:], "//") || u.Opaque != "" {
		return ErrBlocked
	}
	if u.User != nil {
		return ErrBlocked
	}
	if port := u.Port(); port != "" && port != "80" && port != "443" {
		return ErrBlocked
	}
	host := strings.ToLower(u.Hostname())
	if !hostChars(host) {
		return ErrBlocked
	}
	for _, h := range p.Hosts {
		h = strings.ToLower(h)
		if strings.HasPrefix(h, "*.") {
			suffix := h[1:]
			if len(host) > len(suffix) && strings.HasSuffix(host, suffix) {
				return nil
			}
		} else if host == h {
			return nil
		}
	}
	return ErrBlocked
}

const maxRedirects = 5

// Follow models fetching start: redirects maps a URL to the Location header its
// response carries. It returns the URL that finally answers.
func (p Policy) Follow(start string, redirects map[string]string) (string, error) {
	cur := start
	for followed := 0; ; followed++ {
		if err := p.Check(cur); err != nil {
			return "", err
		}
		loc, ok := redirects[cur]
		if !ok {
			return cur, nil
		}
		if followed >= maxRedirects {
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
