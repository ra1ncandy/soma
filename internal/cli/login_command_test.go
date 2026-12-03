package cli

import (
	"bytes"
	"context"
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"sync/atomic"
	"testing"

	"github.com/ra1ncandy/soma/internal/webui"
)

const testKey = "sk-test-SECRET-1234567890"

// fakeProvider answers GET /models for the right key and counts completion calls.
func fakeProvider(t *testing.T, modelsStatus int, completions *int32) *httptest.Server {
	t.Helper()
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		switch {
		case r.Method == http.MethodGet && strings.HasSuffix(r.URL.Path, "/models"):
			if modelsStatus != 200 {
				w.WriteHeader(modelsStatus)
				_, _ = w.Write([]byte(`{"error":{"message":"nope"}}`))
				return
			}
			got := strings.TrimPrefix(r.Header.Get("Authorization"), "Bearer ")
			if got != testKey && r.Header.Get("x-api-key") != testKey {
				w.WriteHeader(401)
				_, _ = w.Write([]byte(`{"error":{"message":"invalid key ` + got + `"}}`))
				return
			}
			_, _ = w.Write([]byte(`{"data":[{"id":"zeta-1"},{"id":"alpha-1"}]}`))
		case r.Method == http.MethodPost && strings.HasSuffix(r.URL.Path, "/chat/completions"):
			atomic.AddInt32(completions, 1)
			w.WriteHeader(400)
			_, _ = w.Write([]byte(`{"error":{"message":"unknown model"}}`))
		default:
			w.WriteHeader(404)
		}
	}))
	t.Cleanup(srv.Close)
	return srv
}

func login(t *testing.T, in string, args ...string) (string, error) {
	t.Helper()
	cmd := NewRootCmd()
	var out bytes.Buffer
	cmd.SetOut(&out)
	cmd.SetErr(&out)
	cmd.SetIn(strings.NewReader(in))
	cmd.SetArgs(append([]string{"login"}, args...))
	err := cmd.Execute()
	return out.String(), err
}

func readHarness(t *testing.T, dir string) webui.HarnessConfig {
	t.Helper()
	raw, err := os.ReadFile(filepath.Join(dir, ".soma", "harness.json"))
	if err != nil {
		t.Fatal(err)
	}
	var cfg webui.HarnessConfig
	if err := json.Unmarshal(raw, &cfg); err != nil {
		t.Fatal(err)
	}
	return cfg
}

func TestLoginNonInteractiveEnvKeySavesAndResolves(t *testing.T) {
	var comp int32
	srv := fakeProvider(t, 200, &comp)
	dir := t.TempDir()
	t.Setenv("MY_LOGIN_KEY", testKey)
	out, err := login(t, "", "--dir", dir, "--provider", "custom", "--base-url", srv.URL+"/v1", "--model", "alpha-1", "--api-key-env", "MY_LOGIN_KEY")
	if err != nil {
		t.Fatalf("login: %v\n%s", err, out)
	}
	if strings.Contains(out, testKey) {
		t.Fatalf("key leaked in output: %s", out)
	}
	if comp != 0 {
		t.Fatal("a completion was sent although /models answered")
	}
	cfg := readHarness(t, dir)
	if cfg.DefaultAccountID != "custom" || cfg.AccountConfigs["custom"].APIKey != testKey ||
		cfg.AccountConfigs["custom"].APIBase != srv.URL+"/v1" || cfg.Provider.ModelID != "alpha-1" {
		t.Fatalf("unexpected harness: %+v", cfg)
	}
	info, _ := os.Stat(filepath.Join(dir, ".soma", "harness.json"))
	if info.Mode().Perm() != 0o600 {
		t.Fatalf("harness.json mode %v", info.Mode().Perm())
	}
	// `soma ask` resolution with no env vars.
	t.Setenv("SOMA_API_BASE", "")
	t.Setenv("SOMA_MODEL", "")
	prov, model, err := selectProvider(dir, false)
	if err != nil || prov == nil || model != "alpha-1" {
		t.Fatalf("selectProvider after login: prov=%v model=%q err=%v", prov, model, err)
	}
	// The dashboard's own loader sees the same account.
	if p, m, ok := webui.ResolveDefaultProviderFromHarness(context.Background(), nil, dir); !ok || p == nil || m != "alpha-1" {
		t.Fatalf("dashboard resolution: %v %q %v", p, m, ok)
	}
}

func TestLoginStdinKeyAndDefaultModelFromList(t *testing.T) {
	var comp int32
	srv := fakeProvider(t, 200, &comp)
	dir := t.TempDir()
	out, err := login(t, testKey+"\n", "--dir", dir, "--provider", "custom", "--base-url", srv.URL+"/v1", "--api-key-stdin")
	if err != nil {
		t.Fatalf("%v\n%s", err, out)
	}
	if got := readHarness(t, dir).Provider.ModelID; got != "alpha-1" { // sorted first model
		t.Fatalf("model %q", got)
	}
}

func TestLoginRejectedKeyNamesErrorAndSavesNothing(t *testing.T) {
	var comp int32
	srv := fakeProvider(t, 200, &comp)
	dir := t.TempDir()
	t.Setenv("BAD_KEY", "sk-wrong-key-999")
	out, err := login(t, "", "--dir", dir, "--provider", "custom", "--base-url", srv.URL+"/v1", "--api-key-env", "BAD_KEY")
	if err == nil || !strings.Contains(err.Error(), "API key was rejected (HTTP 401") {
		t.Fatalf("err=%v out=%s", err, out)
	}
	if strings.Contains(err.Error(), "sk-wrong-key-999") || strings.Contains(out, "sk-wrong-key-999") {
		t.Fatalf("key leaked: %v %s", err, out)
	}
	if _, statErr := os.Stat(filepath.Join(dir, ".soma", "harness.json")); statErr == nil {
		t.Fatal("harness.json written despite rejected key")
	}
}

func TestLoginNoModelsEndpointFallsBackToOneTokenCompletionAndSaysSo(t *testing.T) {
	var comp int32
	srv := fakeProvider(t, 404, &comp)
	dir := t.TempDir()
	out, err := login(t, "", "--dir", dir, "--provider", "custom", "--base-url", srv.URL+"/v1", "--model", "m1")
	if err != nil {
		t.Fatalf("%v\n%s", err, out)
	}
	if comp != 1 || !strings.Contains(out, "1-token completion") {
		t.Fatalf("completions=%d out=%s", comp, out)
	}
}

func TestLoginInteractiveHiddenKeyAndModelPick(t *testing.T) {
	var comp int32
	srv := fakeProvider(t, 200, &comp)
	dir := t.TempDir()
	// 5 = custom; base URL; key; model number 2 (zeta-1 after sort: alpha-1, zeta-1).
	in := "5\n" + srv.URL + "/v1\n" + testKey + "\n2\n"
	out, err := login(t, in, "--dir", dir)
	if err != nil {
		t.Fatalf("%v\n%s", err, out)
	}
	if strings.Contains(out, testKey) {
		t.Fatalf("key echoed: %s", out)
	}
	if got := readHarness(t, dir).Provider.ModelID; got != "zeta-1" {
		t.Fatalf("model %q", got)
	}
}

func TestLoginValidation(t *testing.T) {
	dir := t.TempDir()
	cases := [][]string{
		{"--provider", "nosuch"},
		{"--provider", "custom"},                                  // needs --base-url
		{"--provider", "anthropic"},                               // needs a key
		{"--provider", "anthropic", "--api-key-env", "UNSET_ENV"}, // env empty
		{"--api-key-stdin"},                                       // needs --provider
	}
	for _, c := range cases {
		if _, err := login(t, "", append([]string{"--dir", dir}, c...)...); err == nil {
			t.Errorf("expected error for %v", c)
		}
	}
	// There is no --api-key flag: the key can never be a flag value.
	if _, err := login(t, "", "--dir", dir, "--provider", "anthropic", "--api-key", "x"); err == nil {
		t.Error("--api-key must not exist")
	}
}

func TestNoProviderErrorMentionsLogin(t *testing.T) {
	t.Setenv("SOMA_API_BASE", "")
	t.Setenv("SOMA_MODEL", "")
	t.Setenv("HOME", t.TempDir())
	_, _, err := selectProvider(t.TempDir(), false)
	if err == nil || !strings.HasPrefix(err.Error(), "no provider configured: run `soma login`") {
		t.Fatalf("err=%v", err)
	}
}

// `soma login --global` saves under the user's home, and a project with no provider of its own
// then resolves that account; a project's own login still wins.
func TestLoginGlobalIsUsedByProjectsWithoutAProvider(t *testing.T) {
	var comp int32
	srv := fakeProvider(t, 200, &comp)
	home := t.TempDir()
	t.Setenv("HOME", home)
	t.Setenv("SOMA_API_BASE", "")
	t.Setenv("SOMA_MODEL", "")
	t.Setenv("MY_LOGIN_KEY", testKey)

	project := t.TempDir()
	if _, _, err := selectProvider(project, false); err == nil || !strings.Contains(err.Error(), "soma login") {
		t.Fatalf("with nothing configured the error must point at soma login, got %v", err)
	}
	out, err := login(t, "", "--global", "--provider", "custom", "--base-url", srv.URL+"/v1", "--model", "alpha-1", "--api-key-env", "MY_LOGIN_KEY")
	if err != nil {
		t.Fatalf("login --global: %v\n%s", err, out)
	}
	if cfg := readHarness(t, home); cfg.DefaultAccountID != "custom" {
		t.Fatalf("the global login was not saved under the home directory: %+v", cfg)
	}
	if _, err := os.Stat(filepath.Join(project, ".soma", "harness.json")); err == nil {
		t.Fatal("a global login must not write into the project")
	}
	prov, model, err := selectProvider(project, false)
	if err != nil || prov == nil || model != "alpha-1" {
		t.Fatalf("a project without a provider must use the global login: model=%q err=%v", model, err)
	}

	if out, err := login(t, "", "--dir", project, "--provider", "custom", "--base-url", srv.URL+"/v1", "--model", "zeta-1", "--api-key-env", "MY_LOGIN_KEY"); err != nil {
		t.Fatalf("project login: %v\n%s", err, out)
	}
	if _, model, err := selectProvider(project, false); err != nil || model != "zeta-1" {
		t.Fatalf("the project's own login must win: model=%q err=%v", model, err)
	}
	if _, err := login(t, "", "--global", "--dir", project, "--provider", "custom", "--no-verify"); err == nil {
		t.Fatal("--global with --dir must be refused")
	}
}
