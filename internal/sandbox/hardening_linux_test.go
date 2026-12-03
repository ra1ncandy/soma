//go:build linux

package sandbox

import (
	"context"
	"errors"
	"strings"
	"testing"
)

func TestBwrapArgsCarryIsolationFlags(t *testing.T) {
	args, err := BuildBwrapArgs(ExecSpec{WorkspaceDir: t.TempDir(), Command: "/bin/true"})
	if err != nil {
		t.Fatalf("BuildBwrapArgs: %v", err)
	}
	joined := " " + strings.Join(args, " ") + " "
	for _, flag := range []string{
		"--unshare-net", "--unshare-pid", "--unshare-ipc", "--unshare-uts",
		"--new-session", "--cap-drop ALL", "--die-with-parent", "--clearenv",
	} {
		if !strings.Contains(joined, " "+flag+" ") {
			t.Errorf("bwrap args missing %q: %s", flag, joined)
		}
	}

	withNet, err := BuildBwrapArgs(ExecSpec{WorkspaceDir: t.TempDir(), Command: "/bin/true", AllowNetwork: true})
	if err != nil {
		t.Fatalf("BuildBwrapArgs: %v", err)
	}
	if strings.Contains(strings.Join(withNet, " "), "--unshare-net") {
		t.Error("AllowNetwork=true must not unshare the network namespace")
	}
}

func TestManagerCommandFailsClosed(t *testing.T) {
	// With no usable backend a command is refused, never run on the host.
	mgr := &Manager{FailIfUnavailable: true, Backends: []Backend{unavailableBackend{}}}
	if _, _, err := mgr.Command(context.Background(), ExecSpec{WorkspaceDir: t.TempDir(), Command: "/bin/true"}); !errors.Is(err, ErrSandboxUnavailable) {
		t.Fatalf("want ErrSandboxUnavailable, got %v", err)
	}
}

// unavailableBackend is a backend whose isolation cannot be used on this host.
type unavailableBackend struct{}

func (unavailableBackend) Name() string                   { return "unavailable" }
func (unavailableBackend) Available() bool                { return false }
func (unavailableBackend) SupportsNetworkIsolation() bool { return false }
func (unavailableBackend) Exec(context.Context, ExecSpec) (ExecResult, error) {
	return ExecResult{}, ErrSandboxUnavailable
}

func TestBwrapArgsIncludeToolMountsReadOnly(t *testing.T) {
	ws := t.TempDir()
	tools := t.TempDir()
	args, err := BuildBwrapArgs(ExecSpec{WorkspaceDir: ws, Command: "true", ToolMounts: []ToolMount{{Host: tools, Dest: "/opt/tools"}}})
	if err != nil {
		t.Fatal(err)
	}
	joined := strings.Join(args, " ")
	if !strings.Contains(joined, "--ro-bind "+tools+" /opt/tools") {
		t.Fatalf("tool mount missing or not read-only: %s", joined)
	}
	if strings.Contains(joined, "--bind "+tools) {
		t.Fatalf("tool mount must never be writable: %s", joined)
	}
	if !strings.Contains(joined, "--ro-bind-try /etc/fonts /etc/fonts") {
		t.Fatalf("font configuration missing: %s", joined)
	}
	// The host's account list is never exposed: /etc/passwd comes from soma's own file.
	if strings.Contains(joined, "--ro-bind /etc/passwd") || strings.Contains(joined, "--ro-bind-try /etc/passwd") {
		t.Fatalf("host passwd must not be bound: %s", joined)
	}
}
