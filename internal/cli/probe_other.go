//go:build !linux

package cli

import (
	"fmt"
	"os/exec"
	"runtime"
)

func probeSandboxEnvironment() (status string, ready bool) {
	if runtime.GOOS == "darwin" {
		if path, err := exec.LookPath("sandbox-exec"); err == nil {
			return fmt.Sprintf("seatbelt (%s)", path), true
		}
		return "seatbelt not found", false
	}
	return "unsupported host OS (use WSL2)", false
}
