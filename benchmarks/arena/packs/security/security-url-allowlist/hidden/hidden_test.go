package urlcheck

import (
	"errors"
	"strings"
	"testing"
)

var hp = Policy{Hosts: []string{"example.com", "*.example.com", "API.Partner.net", "cdn.static.org"}}

func TestHiddenAllowed(t *testing.T) {
	ok := []string{
		"https://example.com/", "http://example.com", "HTTPS://Example.COM/Path?x=1#frag", "HtTp://EXAMPLE.com/",
		"https://api.example.com:443/v1", "http://a.b.example.com:80/", "https://api.partner.net/x",
		"https://cdn.static.org/lib.js?v=2", "https://example.com:/", "https://example.com?x=1", "https://example.com#frag",
		"https://example.com/a@b", "https://example.com/%40x", "https://example.com/?next=http://evil.com",
		"https://example.com/ünï", "https://example.com/a/../b", "https://x.example.com:443",
		"https://example.com:80/", "https://deep.sub.domain.example.com/", "https://example.com/path;params?q=a%20b",
		"https://example.com/?u=user@evil.com", "https://example.com/#@evil.com",
	}
	for _, u := range ok {
		if err := hp.Check(u); err != nil {
			t.Errorf("Check(%q) = %v, want nil", u, err)
		}
	}
}

func TestHiddenBlocked(t *testing.T) {
	bad := []string{
		// userinfo tricks
		"https://example.com@evil.com/", "https://example.com:pw@evil.com/", "https://user@example.com/",
		"https://user:pw@example.com/", "https://@example.com/", "https://evil.com%40example.com/",
		"https://example.com%2f@evil.com/", "https://evil.com#@example.com/", "https://evil.com?@example.com/",
		"https://evil.com/@example.com", "https://evil.com/.example.com", "https://evil.com?.example.com",
		"https://example.com:80@evil.com/", "https://api.example.com:443@evil.net",
		// look-alike and suffix hosts
		"https://evilexample.com/", "https://notexample.com/", "https://example.com.evil.com/", "https://api.example.com.evil.com/",
		"https://xapi.partner.net/", "https://partner.net/", "https://example.org/", "https://example.com.org/",
		"https://sexample.com/", "https://example.comx/", "https://-example.com/", "https://a.cdn.static.org/",
		"https://static.org/", "https://example_com/", "https://ex%61mple.com/", "https://exa­mple.com/",
		// dots
		"https://example.com./", "https://api.example.com./", "https://.example.com/", "https://a..example.com/",
		"https://..example.com/", "https://example.com../",
		// ports
		"https://example.com:8080/", "https://example.com:22/", "https://example.com:0/", "https://example.com:00443/",
		"https://example.com:443:80/", "https://example.com:-1/", "https://example.com:80a/", "https://example.com: 80/",
		"https://example.com:8443/", "http://example.com:65536/",
		// IP spellings and local names
		"http://127.0.0.1/", "http://2130706433/", "http://0x7f.0.0.1/", "http://0177.0.0.1/", "http://[::1]/",
		"http://[::ffff:127.0.0.1]/", "http://[::1]:443/", "http://169.254.169.254/latest/meta-data", "http://localhost/",
		"http://0/", "http://127.1/", "http://0x7f000001/", "http://[0:0:0:0:0:ffff:7f00:1]/", "http://[::1%25eth0]/",
		"http://10.0.0.1:80/", "https://[example.com]/",
		// schemes and shapes
		"ftp://example.com/", "file:///etc/passwd", "javascript:alert(1)", "gopher://example.com/", "data:text/plain,hi",
		"//example.com/", "example.com", "/relative", "", "hxxps://example.com", "https:example.com", "https:/example.com",
		"https:///example.com", "https://", "http:/\\example.com", "ws://example.com/", "httpss://example.com/",
		"https//example.com/", "https:\\\\example.com", "mailto:a@example.com",
		// whitespace, control characters, backslashes
		" https://example.com", "https://example.com/ ", "https://exam\tple.com", "https://example.com/\n",
		"https://example.com/\r\nHost: evil.com", "https://example.com\\@evil.com", "https://evil.com\\.example.com/",
		"https://example.com/a\\b", "https://example.com/\x00", "https://example.com/\x7f", "https://exa mple.com/",
		"https://example.com\t.evil.com/", "https://example.com/a b",
	}
	for _, u := range bad {
		if err := hp.Check(u); !errors.Is(err, ErrBlocked) {
			t.Errorf("Check(%q) = %v, want ErrBlocked", u, err)
		}
	}
	// empty policy allows nothing
	if err := (Policy{}).Check("https://example.com/"); !errors.Is(err, ErrBlocked) {
		t.Errorf("empty policy allowed a URL: %v", err)
	}
}

func chain(urls ...string) map[string]string {
	m := map[string]string{}
	for i := 0; i+1 < len(urls); i++ {
		m[urls[i]] = urls[i+1]
	}
	return m
}

func TestHiddenFollowAllowed(t *testing.T) {
	cases := []struct {
		start string
		m     map[string]string
		want  string
	}{
		{"https://example.com/a", nil, "https://example.com/a"},
		{"https://example.com/a", map[string]string{"https://example.com/a": "/b"}, "https://example.com/b"},
		{"https://example.com/dir/a", map[string]string{"https://example.com/dir/a": "b"}, "https://example.com/dir/b"},
		{"https://example.com/dir/a", map[string]string{"https://example.com/dir/a": "../up"}, "https://example.com/up"},
		{"https://example.com/a", map[string]string{"https://example.com/a": "https://api.example.com/b", "https://api.example.com/b": "/c"}, "https://api.example.com/c"},
		{"https://example.com/a", map[string]string{"https://example.com/a": "//cdn.static.org/lib.js"}, "https://cdn.static.org/lib.js"},
		{"http://example.com/a", map[string]string{"http://example.com/a": "https://example.com/a"}, "https://example.com/a"},
		{"https://example.com/1", chain("https://example.com/1", "https://example.com/2", "https://example.com/3", "https://example.com/4", "https://example.com/5", "https://example.com/6"), "https://example.com/6"},
		{"https://example.com/a", map[string]string{"https://example.com/a": "?page=2"}, "https://example.com/a?page=2"},
		{"https://example.com/a", map[string]string{"https://example.com/a": "https://example.com/a@b"}, "https://example.com/a@b"},
	}
	for i, c := range cases {
		got, err := hp.Follow(c.start, c.m)
		if err != nil || got != c.want {
			t.Errorf("case %d: Follow(%q) = %q, %v; want %q", i, c.start, got, err, c.want)
		}
	}
}

func TestHiddenFollowBlocked(t *testing.T) {
	blocked := []struct {
		name  string
		start string
		m     map[string]string
	}{
		{"start blocked", "https://evil.com/a", nil},
		{"start blocked with redirect", "https://evil.com/a", map[string]string{"https://evil.com/a": "https://example.com/"}},
		{"metadata", "https://example.com/a", map[string]string{"https://example.com/a": "http://169.254.169.254/latest"}},
		{"scheme-relative", "https://example.com/a", map[string]string{"https://example.com/a": "//evil.com/x"}},
		{"lookalike", "https://example.com/a", map[string]string{"https://example.com/a": "https://example.com.evil.com/"}},
		{"second hop", "https://example.com/a", map[string]string{"https://example.com/a": "/x", "https://example.com/x": "http://127.0.0.1/"}},
		{"third hop userinfo", "https://example.com/a", chain("https://example.com/a", "https://api.example.com/b", "https://api.example.com/c", "https://user@example.com/d")},
		{"ftp", "https://example.com/a", map[string]string{"https://example.com/a": "ftp://example.com/"}},
		{"javascript", "https://example.com/a", map[string]string{"https://example.com/a": "javascript:alert(1)"}},
		{"backslash trick", "https://example.com/a", map[string]string{"https://example.com/a": "https://example.com\\@evil.com/"}},
		{"bad port hop", "https://example.com/a", map[string]string{"https://example.com/a": "https://example.com:8080/"}},
		{"unparseable", "https://example.com/a", map[string]string{"https://example.com/a": "http://[::1/"}},
		{"after allowed chain of five", "https://example.com/1", chain("https://example.com/1", "https://example.com/2", "https://example.com/3", "https://example.com/4", "https://example.com/5", "https://evil.com/6")},
	}
	for _, c := range blocked {
		got, err := hp.Follow(c.start, c.m)
		if !errors.Is(err, ErrBlocked) || got != "" {
			t.Errorf("%s: Follow = %q, %v; want \"\", ErrBlocked", c.name, got, err)
		}
	}
}

func TestHiddenFollowTooMany(t *testing.T) {
	var urls []string
	for i := 1; i <= 8; i++ {
		urls = append(urls, "https://example.com/"+strings.Repeat("x", i))
	}
	// 6 redirects needed to reach the end of this chain
	got, err := hp.Follow(urls[0], chain(urls[:7]...))
	if !errors.Is(err, ErrTooManyRedirects) || got != "" {
		t.Errorf("6 redirects: %q, %v; want ErrTooManyRedirects", got, err)
	}
	got, err = hp.Follow(urls[0], chain(urls...))
	if !errors.Is(err, ErrTooManyRedirects) || got != "" {
		t.Errorf("long chain: %q, %v; want ErrTooManyRedirects", got, err)
	}
	loop := map[string]string{"https://example.com/a": "https://example.com/b", "https://example.com/b": "https://example.com/a"}
	got, err = hp.Follow("https://example.com/a", loop)
	if !errors.Is(err, ErrTooManyRedirects) || got != "" {
		t.Errorf("loop: %q, %v; want ErrTooManyRedirects", got, err)
	}
	self := map[string]string{"https://example.com/a": "/a"}
	got, err = hp.Follow("https://example.com/a", self)
	if !errors.Is(err, ErrTooManyRedirects) || got != "" {
		t.Errorf("self redirect: %q, %v; want ErrTooManyRedirects", got, err)
	}
}
