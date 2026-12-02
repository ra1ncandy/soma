package cli

import "testing"

func TestCompletionGuardEnabled(t *testing.T) {
	for setting, want := range map[string]bool{
		"": true, "1": true, "true": true, "on": true,
		"0": false, " 0 ": false, "false": false, "OFF": false, "no": false,
	} {
		if got := completionGuardEnabled(setting); got != want {
			t.Errorf("SOMA_COMPLETION_GUARD=%q: got %v, want %v", setting, got, want)
		}
	}
}
