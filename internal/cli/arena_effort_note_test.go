package cli

import (
	"strings"
	"testing"
)

// The report must say what each contestant was really asked to do: soma's default has no
// equivalent on the Anthropic API, and a --soma-env override replaces the default.
func TestArenaEffortNote(t *testing.T) {
	for _, c := range []struct {
		name      string
		hermes    string
		somaEnv   []string
		anthropic bool
		want      []string
		notWant   []string
	}{
		{"defaults, OpenAI-compatible", "", nil, false,
			[]string{"soma: its default, minimal;", "Hermes: its built-in default."}, []string{"Anthropic"}},
		{"defaults, Anthropic", "", nil, true,
			[]string{"soma: its default, minimal, sent to the Anthropic API as low", "Hermes: its built-in default."}, nil},
		{"matched settings", "medium", []string{"SOMA_THINKING_REPLAY=0", "SOMA_REASONING_EFFORT=Medium"}, true,
			[]string{"soma: medium (set with --soma-env);", "Hermes: medium (set with --hermes-reasoning-effort)."}, []string{"its default", "sent to the Anthropic API"}},
		{"provider default", "", []string{"SOMA_REASONING_EFFORT=provider"}, true,
			[]string{"soma: provider (set with --soma-env), which sends no effort setting"}, nil},
	} {
		got := effortNote(c.hermes, c.somaEnv, c.anthropic)
		for _, w := range c.want {
			if !strings.Contains(got, w) {
				t.Errorf("%s: note %q lacks %q", c.name, got, w)
			}
		}
		for _, w := range c.notWant {
			if strings.Contains(got, w) {
				t.Errorf("%s: note %q must not say %q", c.name, got, w)
			}
		}
	}
}
