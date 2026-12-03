package cli

import (
	"bytes"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"
)

func setBuild(t *testing.T, v, c, d string) {
	t.Helper()
	ov, oc, od := buildVersion, buildCommit, buildDate
	buildVersion, buildCommit, buildDate = v, c, d
	t.Cleanup(func() { buildVersion, buildCommit, buildDate = ov, oc, od })
}

func runVersion(t *testing.T, args ...string) (string, error) {
	t.Helper()
	cmd := NewRootCmd()
	var out bytes.Buffer
	cmd.SetOut(&out)
	cmd.SetErr(&out)
	cmd.SetArgs(append([]string{"version"}, args...))
	err := cmd.Execute()
	return out.String(), err
}

func TestVersionStampedByLdflags(t *testing.T) {
	setBuild(t, "v1.2.3", "0123456789abcdef0123", "2026-01-02T03:04:05Z")
	out, err := runVersion(t)
	if err != nil {
		t.Fatal(err)
	}
	if strings.Count(strings.TrimSpace(out), "\n") != 0 {
		t.Fatalf("expected one line, got %q", out)
	}
	for _, want := range []string{"soma v1.2.3", "commit 0123456789ab", "built 2026-01-02T03:04:05Z"} {
		if !strings.Contains(out, want) {
			t.Fatalf("%q missing %q", out, want)
		}
	}
}

func TestVersionFallsBackToDev(t *testing.T) {
	setBuild(t, "", "", "")
	if got := Info().Version; got == "" {
		t.Fatal("version must never be empty")
	}
}

func TestVersionJSON(t *testing.T) {
	setBuild(t, "v1.2.3", "abc", "2026-01-02T03:04:05Z")
	out, err := runVersion(t, "--json")
	if err != nil {
		t.Fatal(err)
	}
	var vi VersionInfo
	if err := json.Unmarshal([]byte(out), &vi); err != nil {
		t.Fatalf("bad json %q: %v", out, err)
	}
	if vi.Version != "v1.2.3" || vi.Commit != "abc" || vi.BuildDate != "2026-01-02T03:04:05Z" || vi.OS == "" || vi.GoVersion == "" {
		t.Fatalf("unexpected %+v", vi)
	}
}

func TestParseSemver(t *testing.T) {
	cases := map[string]bool{"v1.2.3": true, "1.2": true, "v0.1.0-3-gabc-dirty": true, "dev": false, "": false, "v1.x.3": false}
	for in, ok := range cases {
		if _, got := parseSemver(in); got != ok {
			t.Errorf("parseSemver(%q) ok=%v want %v", in, got, ok)
		}
	}
	a, _ := parseSemver("v0.10.0")
	b, _ := parseSemver("v0.9.9")
	if compareSemver(a, b) <= 0 {
		t.Fatal("0.10.0 must be newer than 0.9.9")
	}
}

func releaseServer(t *testing.T, tag string, status int, hits *int, ua *string) *httptest.Server {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		*hits++
		*ua = r.Header.Get("User-Agent")
		w.WriteHeader(status)
		_, _ = w.Write([]byte(`{"tag_name":"` + tag + `"}`))
	}))
	t.Cleanup(srv.Close)
	return srv
}

func TestVersionCheckUpdateAvailable(t *testing.T) {
	setBuild(t, "v0.1.0", "", "")
	hits, ua := 0, ""
	srv := releaseServer(t, "v0.2.0", 200, &hits, &ua)
	t.Setenv("SOMA_RELEASE_API_URL", srv.URL)
	out, err := runVersion(t, "--check")
	if err != nil {
		t.Fatal(err)
	}
	if hits != 1 || ua != "soma/v0.1.0" {
		t.Fatalf("hits=%d ua=%q", hits, ua)
	}
	if !strings.Contains(out, "Update available: v0.2.0") || !strings.Contains(out, "install.sh") {
		t.Fatalf("got %q", out)
	}
}

func TestVersionCheckUpToDateAndJSON(t *testing.T) {
	setBuild(t, "v0.2.0", "", "")
	hits, ua := 0, ""
	srv := releaseServer(t, "v0.2.0", 200, &hits, &ua)
	t.Setenv("SOMA_RELEASE_API_URL", srv.URL)
	out, err := runVersion(t, "--check")
	if err != nil || !strings.Contains(out, "up to date") {
		t.Fatalf("out=%q err=%v", out, err)
	}
	out, err = runVersion(t, "--check", "--json")
	if err != nil {
		t.Fatal(err)
	}
	var doc struct {
		Latest          string `json:"latest"`
		UpdateAvailable bool   `json:"update_available"`
	}
	if err := json.Unmarshal([]byte(out), &doc); err != nil || doc.Latest != "v0.2.0" || doc.UpdateAvailable {
		t.Fatalf("out=%q err=%v doc=%+v", out, err, doc)
	}
}

func TestVersionCheckDevBuildAndErrors(t *testing.T) {
	setBuild(t, "", "", "")
	hits, ua := 0, ""
	srv := releaseServer(t, "v0.2.0", 200, &hits, &ua)
	t.Setenv("SOMA_RELEASE_API_URL", srv.URL)
	if out, err := runVersion(t, "--check"); err != nil || !strings.Contains(out, "cannot be compared") {
		t.Fatalf("out=%q err=%v", out, err)
	}
	bad := releaseServer(t, "v0.2.0", 403, &hits, &ua)
	t.Setenv("SOMA_RELEASE_API_URL", bad.URL)
	if _, err := runVersion(t, "--check"); err == nil || !strings.Contains(err.Error(), "HTTP 403") {
		t.Fatalf("err=%v", err)
	}
}

func TestPlainVersionMakesNoNetworkCall(t *testing.T) {
	setBuild(t, "v0.1.0", "", "")
	hits, ua := 0, ""
	srv := releaseServer(t, "v9.9.9", 200, &hits, &ua)
	t.Setenv("SOMA_RELEASE_API_URL", srv.URL)
	if _, err := runVersion(t); err != nil {
		t.Fatal(err)
	}
	if hits != 0 {
		t.Fatalf("plain `soma version` made %d requests", hits)
	}
}
