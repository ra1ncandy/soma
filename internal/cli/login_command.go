package cli

import (
	"bufio"
	"bytes"
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"time"

	"github.com/charmbracelet/x/term"
	"github.com/spf13/cobra"

	"github.com/ra1ncandy/soma/internal/dag"
	"github.com/ra1ncandy/soma/internal/webui"
)

type loginPreset struct {
	Key         string // menu key and dag preset id ("custom" for a bare URL)
	Label       string
	NeedsKey    bool
	AskBaseURL  bool
	DefaultBase string
}

var loginPresets = []loginPreset{
	{Key: "anthropic", Label: "Anthropic", NeedsKey: true},
	{Key: "openai", Label: "OpenAI", NeedsKey: true},
	{Key: "openrouter", Label: "OpenRouter", NeedsKey: true},
	{Key: "ollama", Label: "Ollama (local)", NeedsKey: false},
	{Key: "custom", Label: "Custom OpenAI-compatible URL", NeedsKey: false, AskBaseURL: true},
}

func findLoginPreset(id string) (loginPreset, bool) {
	id = strings.ToLower(strings.TrimSpace(id))
	for _, p := range loginPresets {
		if p.Key == id {
			return p, true
		}
	}
	// Any other dashboard preset (mistral, groq, lmstudio, ...) works non-interactively.
	if dp, ok := dag.GetProviderPreset(id); ok && dp.ID != "mock" && dp.ID != "openai-codex" {
		return loginPreset{Key: dp.ID, Label: dp.Name, NeedsKey: dp.RequiresKey}, true
	}
	return loginPreset{}, false
}

type loginOptions struct {
	dir, provider, baseURL, model, apiKeyEnv string
	apiKeyStdin, noVerify, global            bool
}

func newLoginCmd() *cobra.Command {
	var o loginOptions
	cmd := &cobra.Command{
		Use:   "login",
		Short: "Set up a model provider from the terminal (same storage as the dashboard)",
		Long: `Set up a model provider and save it as the default account in .soma/harness.json,
the same place the web dashboard (soma web -> Settings -> Models & Providers) uses, so that
"soma ask" works right afterwards with no environment variables.

Run it with no flags for an interactive setup, or pass --provider for scripted use:

  soma login --provider anthropic --api-key-env ANTHROPIC_API_KEY --model <model>
  printf '%s' "$KEY" | soma login --provider openrouter --api-key-stdin
  soma login --provider custom --base-url http://127.0.0.1:8080/v1 --model my-model

The key is never accepted as a flag value and is never printed. It is stored in plain text in
.soma/harness.json (mode 0600), exactly like keys entered in the dashboard.

The key is verified with a models-list request (free). Only if an endpoint has no models list
does soma fall back to a one-token completion, and it tells you when it does.`,
		Args: cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			return runLogin(cmd.Context(), cmd.InOrStdin(), cmd.OutOrStdout(), cmd.ErrOrStderr(), o)
		},
	}
	f := cmd.Flags()
	f.StringVar(&o.dir, "dir", ".", "Workspace directory (where .soma/ lives)")
	f.BoolVar(&o.global, "global", false, "Save for every project of this user (~/.soma), used by soma ask/chat/run wherever a project has no provider of its own")
	cmd.MarkFlagsMutuallyExclusive("dir", "global")
	f.StringVar(&o.provider, "provider", "", "Provider: anthropic, openai, openrouter, ollama, custom (or any dashboard preset id); omit for interactive setup")
	f.StringVar(&o.baseURL, "base-url", "", "API base URL (required for --provider custom; overrides the preset otherwise)")
	f.StringVar(&o.model, "model", "", "Model id (default: the provider's default)")
	f.StringVar(&o.apiKeyEnv, "api-key-env", "", "Name of an environment variable that holds the API key")
	f.BoolVar(&o.apiKeyStdin, "api-key-stdin", false, "Read the API key from standard input")
	f.BoolVar(&o.noVerify, "no-verify", false, "Save without contacting the provider")
	return cmd
}

func runLogin(ctx context.Context, in io.Reader, out, errOut io.Writer, o loginOptions) error {
	if ctx == nil {
		ctx = context.Background()
	}
	br := bufio.NewReader(in)
	interactive := strings.TrimSpace(o.provider) == ""
	if interactive && (o.apiKeyStdin || o.apiKeyEnv != "") {
		return errors.New("--api-key-env and --api-key-stdin need --provider")
	}
	if o.apiKeyStdin && o.apiKeyEnv != "" {
		return errors.New("use only one of --api-key-env and --api-key-stdin")
	}

	var preset loginPreset
	baseURL := strings.TrimSpace(o.baseURL)
	model := strings.TrimSpace(o.model)
	apiKey := ""

	if interactive {
		_, _ = fmt.Fprintln(out, "Choose a provider:")
		for i, p := range loginPresets {
			_, _ = fmt.Fprintf(out, "  %d) %s\n", i+1, p.Label)
		}
		ans, err := prompt(br, out, fmt.Sprintf("Provider [1-%d]: ", len(loginPresets)))
		if err != nil {
			return err
		}
		n, convErr := strconv.Atoi(ans)
		if convErr != nil || n < 1 || n > len(loginPresets) {
			return fmt.Errorf("invalid choice %q", ans)
		}
		preset = loginPresets[n-1]
	} else {
		p, ok := findLoginPreset(o.provider)
		if !ok {
			return fmt.Errorf("unknown provider %q (try anthropic, openai, openrouter, ollama, or custom with --base-url)", o.provider)
		}
		preset = p
	}

	// Base URL.
	if preset.AskBaseURL && baseURL == "" {
		if !interactive {
			return errors.New("--provider custom needs --base-url")
		}
		u, err := prompt(br, out, "Base URL (for example http://127.0.0.1:8080/v1): ")
		if err != nil {
			return err
		}
		baseURL = strings.TrimSpace(u)
	}
	if baseURL != "" && !strings.HasPrefix(baseURL, "http://") && !strings.HasPrefix(baseURL, "https://") {
		return fmt.Errorf("base URL %q must start with http:// or https://", baseURL)
	}
	effBase, _, defModel, _ := dag.ResolveProviderEndpoint(preset.Key, baseURL, "", "")
	if effBase == "" {
		return errors.New("no base URL: pass --base-url")
	}
	effBase = strings.TrimRight(effBase, "/")

	// API key.
	switch {
	case o.apiKeyEnv != "":
		apiKey = strings.TrimSpace(os.Getenv(o.apiKeyEnv))
		if apiKey == "" {
			return fmt.Errorf("environment variable %s is empty or not set", o.apiKeyEnv)
		}
	case o.apiKeyStdin:
		raw, err := io.ReadAll(io.LimitReader(br, 1<<16))
		if err != nil {
			return err
		}
		apiKey = strings.TrimSpace(string(raw))
		if apiKey == "" {
			return errors.New("--api-key-stdin: standard input was empty")
		}
	case interactive && (preset.NeedsKey || preset.Key == "custom"):
		label := "API key (input hidden"
		if !preset.NeedsKey {
			label += ", leave empty if none"
		}
		k, err := promptSecret(in, br, out, label+"): ")
		if err != nil {
			return err
		}
		apiKey = strings.TrimSpace(k)
	}
	if apiKey == "" && preset.NeedsKey {
		return fmt.Errorf("%s needs an API key: use --api-key-env NAME or --api-key-stdin", preset.Label)
	}

	// Verify (free models list first) and gather the model list.
	var models []string
	if o.noVerify {
		_, _ = fmt.Fprintln(out, "Skipping verification (--no-verify).")
	} else {
		_, _ = fmt.Fprintf(out, "Checking %s ...\n", effBase)
		res, err := verifyProvider(ctx, nil, preset.Key, effBase, apiKey)
		if err != nil {
			return fmt.Errorf("could not verify %s: %w", preset.Label, redactKey(err, apiKey))
		}
		models = res.Models
		if res.UsedCompletion {
			_, _ = fmt.Fprintln(errOut, "Note: this endpoint has no models list, so soma verified the key with a single 1-token completion request (this may cost a negligible amount).")
		}
	}

	// Model.
	if model == "" {
		def := defModel
		if len(models) > 0 && !containsString(models, def) {
			def = models[0]
		}
		if interactive {
			m, err := chooseModel(br, out, models, def)
			if err != nil {
				return err
			}
			model = m
		} else {
			model = def
		}
	}
	if model == "" {
		return errors.New("no model chosen: pass --model")
	}
	if len(models) > 0 && !containsString(models, model) {
		_, _ = fmt.Fprintf(errOut, "Warning: %q is not in the provider's model list.\n", model)
	}

	dir := o.dir
	if o.global {
		home, hErr := os.UserHomeDir()
		if hErr != nil || home == "" {
			return errors.New("--global: the home directory is unknown; use --dir instead")
		}
		dir = home
	}
	absDir, err := filepath.Abs(dir)
	if err != nil {
		return err
	}
	st, err := openStore(absDir)
	if err != nil {
		return err
	}
	defer func() { _ = st.Close() }()
	if err := webui.SaveLoginAccount(ctx, st, webui.LoginAccount{
		ID: preset.Key, Provider: preset.Key, APIBase: baseURL, APIKey: apiKey, ModelID: model,
	}); err != nil {
		return err
	}
	_, _ = fmt.Fprintf(out, "Saved %s (model %s) as the default account in %s.\nTry it: soma ask \"hello\"\n",
		preset.Label, model, filepath.Join(absDir, ".soma", "harness.json"))
	return nil
}

func containsString(list []string, s string) bool {
	for _, x := range list {
		if x == s {
			return true
		}
	}
	return false
}

func prompt(br *bufio.Reader, out io.Writer, q string) (string, error) {
	_, _ = fmt.Fprint(out, q)
	line, err := br.ReadString('\n')
	if err != nil && (!errors.Is(err, io.EOF) || line == "") {
		return "", fmt.Errorf("reading answer: %w", err)
	}
	return strings.TrimSpace(line), nil
}

// promptSecret reads a line without echo when stdin is a terminal.
func promptSecret(in io.Reader, br *bufio.Reader, out io.Writer, q string) (string, error) {
	if f, ok := in.(*os.File); ok && term.IsTerminal(f.Fd()) {
		_, _ = fmt.Fprint(out, q)
		b, err := term.ReadPassword(f.Fd())
		_, _ = fmt.Fprintln(out)
		if err != nil {
			return "", err
		}
		return string(b), nil
	}
	return prompt(br, out, q)
}

func chooseModel(br *bufio.Reader, out io.Writer, models []string, def string) (string, error) {
	if len(models) == 0 {
		ans, err := prompt(br, out, fmt.Sprintf("Model [%s]: ", def))
		if err != nil {
			return "", err
		}
		if ans == "" {
			return def, nil
		}
		return ans, nil
	}
	const maxShown = 20
	shown := models
	if len(shown) > maxShown {
		shown = shown[:maxShown]
	}
	_, _ = fmt.Fprintln(out, "Available models:")
	for i, m := range shown {
		mark := ""
		if m == def {
			mark = "  (default)"
		}
		_, _ = fmt.Fprintf(out, "  %2d) %s%s\n", i+1, m, mark)
	}
	if len(models) > len(shown) {
		_, _ = fmt.Fprintf(out, "  ... and %d more; type a model id to use one of them\n", len(models)-len(shown))
	}
	ans, err := prompt(br, out, fmt.Sprintf("Model number or id [%s]: ", def))
	if err != nil {
		return "", err
	}
	if ans == "" {
		return def, nil
	}
	if n, convErr := strconv.Atoi(ans); convErr == nil && n >= 1 && n <= len(shown) {
		return shown[n-1], nil
	}
	return ans, nil
}

func redactKey(err error, key string) error {
	if err == nil || key == "" {
		return err
	}
	return errors.New(strings.ReplaceAll(err.Error(), key, "[redacted]"))
}

type verifyResult struct {
	Models         []string
	UsedCompletion bool
}

// verifyProvider checks the key with GET {base}/models. Only when the endpoint has no models list
// (404/405/501) does it send a single 1-token completion, because there is no other way to check.
func verifyProvider(ctx context.Context, hc *http.Client, providerID, base, key string) (verifyResult, error) {
	if hc == nil {
		hc = &http.Client{Timeout: 15 * time.Second}
	}
	anthropic := providerID == "anthropic" || dag.ProtocolForEndpoint(base) == dag.ProtocolAnthropic
	setAuth := func(r *http.Request) {
		if key == "" {
			return
		}
		if anthropic {
			r.Header.Set("x-api-key", key)
		} else {
			r.Header.Set("Authorization", "Bearer "+key)
		}
	}
	setAuthAnth := func(r *http.Request) {
		setAuth(r)
		if anthropic {
			r.Header.Set("anthropic-version", "2023-06-01")
		}
	}

	// Ollama's native listing is also free; try the OpenAI-compatible one first for all providers.
	cleanBase := base
	if i := strings.Index(cleanBase, "#"); i >= 0 {
		cleanBase = cleanBase[:i]
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodGet, cleanBase+"/models", nil)
	if err != nil {
		return verifyResult{}, err
	}
	setAuthAnth(req)
	req.Header.Set("User-Agent", "soma/"+CurrentVersion())
	resp, err := hc.Do(req)
	if err != nil {
		return verifyResult{}, fmt.Errorf("cannot reach %s: %w", cleanBase, err)
	}
	body, _ := io.ReadAll(io.LimitReader(resp.Body, 4<<20))
	_ = resp.Body.Close()

	switch {
	case resp.StatusCode == http.StatusUnauthorized || resp.StatusCode == http.StatusForbidden:
		return verifyResult{}, fmt.Errorf("the API key was rejected (HTTP %d %s)%s", resp.StatusCode, http.StatusText(resp.StatusCode), errDetail(body))
	case resp.StatusCode >= 200 && resp.StatusCode < 300:
		var doc struct {
			Data []struct {
				ID string `json:"id"`
			} `json:"data"`
		}
		if json.Unmarshal(body, &doc) != nil {
			return verifyResult{}, fmt.Errorf("%s/models answered HTTP %d but not with a models list", cleanBase, resp.StatusCode)
		}
		ids := make([]string, 0, len(doc.Data))
		for _, m := range doc.Data {
			if m.ID != "" {
				ids = append(ids, m.ID)
			}
		}
		sort.Strings(ids)
		return verifyResult{Models: ids}, nil
	case resp.StatusCode == http.StatusNotFound || resp.StatusCode == http.StatusMethodNotAllowed || resp.StatusCode == http.StatusNotImplemented:
		return verifyViaCompletion(ctx, hc, anthropic, cleanBase, key)
	default:
		return verifyResult{}, fmt.Errorf("%s/models answered HTTP %d %s%s", cleanBase, resp.StatusCode, http.StatusText(resp.StatusCode), errDetail(body))
	}
}

func errDetail(body []byte) string {
	var doc struct {
		Error struct {
			Message string `json:"message"`
		} `json:"error"`
		Message string `json:"message"`
	}
	if json.Unmarshal(body, &doc) == nil {
		m := doc.Error.Message
		if m == "" {
			m = doc.Message
		}
		if m != "" {
			if len(m) > 200 {
				m = m[:200]
			}
			return ": " + m
		}
	}
	return ""
}

// verifyViaCompletion is the last resort for endpoints without GET /models.
func verifyViaCompletion(ctx context.Context, hc *http.Client, anthropic bool, base, key string) (verifyResult, error) {
	// A model id is not known yet; most compatible servers answer an auth failure before they look
	// at the model, which is all this probe needs.
	payload, _ := json.Marshal(map[string]any{
		"model":      "soma-login-probe",
		"max_tokens": 1,
		"messages":   []map[string]string{{"role": "user", "content": "hi"}},
	})
	path := "/chat/completions"
	if anthropic {
		path = "/messages"
	}
	req, err := http.NewRequestWithContext(ctx, http.MethodPost, base+path, bytes.NewReader(payload))
	if err != nil {
		return verifyResult{}, err
	}
	req.Header.Set("Content-Type", "application/json")
	req.Header.Set("User-Agent", "soma/"+CurrentVersion())
	if key != "" {
		if anthropic {
			req.Header.Set("x-api-key", key)
			req.Header.Set("anthropic-version", "2023-06-01")
		} else {
			req.Header.Set("Authorization", "Bearer "+key)
		}
	}
	resp, err := hc.Do(req)
	if err != nil {
		return verifyResult{}, fmt.Errorf("cannot reach %s: %w", base, err)
	}
	body, _ := io.ReadAll(io.LimitReader(resp.Body, 1<<20))
	_ = resp.Body.Close()
	switch {
	case resp.StatusCode == http.StatusUnauthorized || resp.StatusCode == http.StatusForbidden:
		return verifyResult{}, fmt.Errorf("the API key was rejected (HTTP %d %s)%s", resp.StatusCode, http.StatusText(resp.StatusCode), errDetail(body))
	case resp.StatusCode >= 500:
		return verifyResult{}, fmt.Errorf("%s answered HTTP %d%s", base, resp.StatusCode, errDetail(body))
	default:
		// 2xx, or a 4xx about the unknown model/params: the endpoint is reachable and accepted the key.
		return verifyResult{UsedCompletion: true}, nil
	}
}
