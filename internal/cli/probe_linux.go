//go:build linux

package cli

import (
	"fmt"
	"os/exec"
)

// probeSandboxEnvironment reports whether shell tools can run: on Linux that needs bubblewrap,
// the only enforcement backend. Without it they are refused.
func probeSandboxEnvironment() (status string, ready bool) {
	if path, err := exec.LookPath("bwrap"); err == nil {
		return fmt.Sprintf("bwrap (%s)", path), true
	}
	return "bwrap not found: shell tools are refused until bubblewrap is installed", false
}
