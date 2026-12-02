package sandbox

import (
	"context"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"
)

func TestBwrapArgsBindTmpDirOnlyWhenAsked(t *testing.T) {
	if _, err := os.Stat("/usr"); err != nil {
		t.Skip("no /usr")
	}
	plain, err := BuildBwrapArgs(ExecSpec{WorkspaceDir: t.TempDir(), Command: "/bin/true"})
	if err != nil {
		t.Fatal(err)
	}
	if got := " " + strings.Join(plain, " ") + " "; !strings.Contains(got, " --tmpfs /tmp ") {
		t.Errorf("default spec must keep a private tmpfs /tmp: %s", got)
	}
	tmp := t.TempDir()
	bound, err := BuildBwrapArgs(ExecSpec{WorkspaceDir: t.TempDir(), Command: "/bin/true", TmpDir: tmp})
	if err != nil {
		t.Fatal(err)
	}
	got := " " + strings.Join(bound, " ") + " "
	if strings.Contains(got, " --tmpfs /tmp ") || !strings.Contains(got, " --bind "+tmp+" /tmp ") {
		t.Errorf("TmpDir must replace the tmpfs with a bind: %s", got)
	}
	for _, flag := range []string{"--unshare-net", "--cap-drop ALL", "--clearenv", "--ro-bind /usr /usr"} {
		if !strings.Contains(got, " "+flag+" ") {
			t.Errorf("bound-tmp args lost %q: %s", flag, got)
		}
	}
}

func TestBwrapTmpDirPersistsAcrossCommands(t *testing.T) {
	if _, err := exec.LookPath("bwrap"); err != nil {
		t.Skip("bwrap not installed on host")
	}
	ctx := context.Background()
	mgr := NewManagerForMode("bwrap")
	run := func(tmp, script string) ExecResult {
		t.Helper()
		res, err := mgr.Exec(ctx, ExecSpec{WorkspaceDir: t.TempDir(), TmpDir: tmp, Command: "/bin/sh", Args: []string{"-c", script}})
		if err != nil {
			t.Skipf("bwrap cannot run here: %v", err)
		}
		return res
	}
	tmpA, tmpB := t.TempDir(), t.TempDir()
	if res := run(tmpA, "mkdir /tmp/d && echo hi > /tmp/d/t.txt"); res.ExitCode != 0 {
		t.Skipf("bwrap cannot write /tmp here: %s", res.Combined)
	}
	if res := run(tmpA, "cat /tmp/d/t.txt"); strings.TrimSpace(string(res.Stdout)) != "hi" {
		t.Errorf("second command must see the first one's /tmp file, got %q", res.Combined)
	}
	if res := run(tmpB, "ls /tmp"); strings.TrimSpace(string(res.Stdout)) != "" {
		t.Errorf("a different tmp dir must not show that file, got %q", res.Combined)
	}
	if res := run("", "ls /tmp"); strings.TrimSpace(string(res.Stdout)) != "" {
		t.Errorf("no TmpDir keeps a fresh /tmp, got %q", res.Combined)
	}
	if _, err := os.Stat(filepath.Join(tmpA, "d", "t.txt")); err != nil {
		t.Errorf("the file must live in the host directory: %v", err)
	}
}

func TestInstalledPrograms(t *testing.T) {
	found, missing := InstalledPrograms([]string{"sh", "definitely-not-a-program-xyz"})
	if len(found) != 1 || found[0] != "sh" || len(missing) != 1 || missing[0] != "definitely-not-a-program-xyz" {
		t.Fatalf("found=%v missing=%v", found, missing)
	}
}

func TestRunnableInSandboxRejectsLinksOutOfView(t *testing.T) {
	if hostPath("/etc/alternatives/java", nil) != "" || hostPath("/home/x/bin/tool", nil) != "" {
		t.Error("paths the sandbox does not show must not map to a host file")
	}
	if hostPath("/usr/bin/sh", nil) != "/usr/bin/sh" {
		t.Error("/usr is shown at the same path")
	}
	mounts := []ToolMount{{Host: "/opt/real", Dest: "/opt/tools"}}
	if got := hostPath("/opt/tools/bin/x", mounts); got != "/opt/real/bin/x" {
		t.Errorf("mount destination must map back to the host path, got %q", got)
	}
}
