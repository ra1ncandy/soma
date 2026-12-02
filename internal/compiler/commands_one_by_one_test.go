package compiler

import (
	"strings"
	"testing"
)

func TestCommandsOneByOneNotice(t *testing.T) {
	for streak, want := range map[int]bool{0: false, 3: false, 4: true, 5: false, 7: false, 8: true} {
		tail := LiveTailState{CommandOnlyStreak: streak}
		got := strings.Contains(tail.Notices(), "ONE COMMAND PER TURN")
		if got != want {
			t.Errorf("streak %d: notice shown = %v, want %v", streak, got, want)
		}
	}
	// The repeating-checks notice says the same thing more precisely: only one of the two is sent.
	both := LiveTailState{CommandOnlyStreak: 4, PassingCheckStreak: ChecksRepeatingAfter}.Notices()
	if !strings.Contains(both, "CHECKS REPEATING") || strings.Contains(both, "ONE COMMAND PER TURN") {
		t.Errorf("want only the repeating-checks notice, got %q", both)
	}
}
