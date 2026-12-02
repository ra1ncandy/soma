package dag

import (
	"context"
	"encoding/json"
	"os"
	"os/exec"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/sandbox"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/vmem"
)

func mustJSON(v any) string {
	b, err := json.Marshal(v)
	if err != nil {
		panic(err)
	}
	return string(b)
}

func TestExecuteCodeCallsToolsFromTheSandbox(t *testing.T) {
	mgr := sandbox.NewManager()
	if _, _, err := mgr.Command(context.Background(), sandbox.ExecSpec{WorkspaceDir: t.TempDir(), Command: "/bin/true"}); err != nil {
		t.Skipf("no usable OS sandbox: %v", err)
	}
	if _, err := exec.LookPath("python3"); err != nil {
		t.Skip("python3 not installed")
	}
	ctx := context.Background()
	ws := t.TempDir()
	if err := os.WriteFile(filepath.Join(ws, "data.txt"), []byte("alpha\nbeta\ngamma\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
	if err != nil {
		t.Fatal(err)
	}
	defer func() { _ = st.Close() }()
	r := NewSandboxedToolRunner(vmem.NewManager(st), mgr)
	code := `import soma_tools as t
lines = t.read_file(path="data.txt")
n = sum(1 for l in lines.splitlines() if "a" in l)
t.write_file(path="count.txt", content=str(n))
print("matches", n)
try:
    t.call("mcp_call", server="x", tool="y")
except RuntimeError as e:
    print("blocked:", e)
`
	out, err := r.Execute(ctx, ToolCall{RunID: "run_code", BranchID: "b", Name: "execute_code", ArgsJSON: mustJSON(map[string]any{"code": code}), WorkspaceDir: ws})
	if err != nil {
		t.Fatalf("execute_code: %v", err)
	}
	text := string(out.Content)
	if !strings.Contains(text, "exit_code=0") || !strings.Contains(text, "tool_calls=2") {
		t.Fatalf("unexpected result:\n%s", text)
	}
	if !strings.Contains(text, "matches 3") {
		t.Fatalf("script output missing:\n%s", text)
	}
	if !strings.Contains(text, "blocked: mcp_call is not callable") {
		t.Fatalf("external tool was not refused:\n%s", text)
	}
	if b, _ := os.ReadFile(filepath.Join(ws, "count.txt")); string(b) != "3" {
		t.Fatalf("write through RPC failed: %q", b)
	}
}

// runSnippet runs a snippet through the real bootstrap and helper module with python3 directly,
// without the sandbox or an RPC server; snippets here must not make tool calls.
func runSnippet(t *testing.T, code string) (stdout, stderr string, exit int) {
	t.Helper()
	if _, err := exec.LookPath("python3"); err != nil {
		t.Skip("python3 not installed")
	}
	dir := t.TempDir()
	if err := os.WriteFile(filepath.Join(dir, "main.py"), []byte(code), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "soma_tools.py"), []byte(pythonHelperModule()), 0o644); err != nil {
		t.Fatal(err)
	}
	cmd := exec.Command("python3", "-c", pythonBootstrap)
	cmd.Env = append(os.Environ(), "SOMA_RPC_SOCKET="+filepath.Join(dir, "rpc.sock"))
	var so, se strings.Builder
	cmd.Stdout, cmd.Stderr = &so, &se
	err := cmd.Run()
	if ee, ok := err.(*exec.ExitError); ok {
		exit = ee.ExitCode()
	} else if err != nil {
		t.Fatal(err)
	}
	return so.String(), se.String(), exit
}

func TestExecuteCodeHelperAcceptsSomaToolNames(t *testing.T) {
	out, errOut, exit := runSnippet(t, `import soma_tools as t
print(t.fs_read is t.read_file, t.fs_write is t.write_file, t.fs_patch is t.patch_file,
      t.fs_grep is t.grep, t.fs_list is t.list_files, t.page_grep is not None)
`)
	if exit != 0 || strings.TrimSpace(out) != "True True True True True True" {
		t.Fatalf("exit=%d stdout=%q stderr=%q", exit, out, errOut)
	}
}

func TestExecuteCodeHelperUnknownNameListsValidOnes(t *testing.T) {
	out, _, exit := runSnippet(t, `import soma_tools as t
try:
    t.delete_everything()
except AttributeError as e:
    print(e)
`)
	if exit != 0 {
		t.Fatalf("exit=%d", exit)
	}
	for _, want := range []string{"delete_everything", "read_file", "fs_read", "web_search"} {
		if !strings.Contains(out, want) {
			t.Fatalf("message lacks %q: %s", want, out)
		}
	}
}

func TestExecuteCodeErrorShowsFailingSnippetLine(t *testing.T) {
	out, errOut, exit := runSnippet(t, `import soma_tools as t
print("before")
def f(x):
    return x["missing"]
f({})
`)
	if exit != 1 || strings.TrimSpace(out) != "before" {
		t.Fatalf("exit=%d stdout=%q", exit, out)
	}
	if !strings.Contains(errOut, `line 4: return x["missing"]`) || !strings.Contains(errOut, "KeyError: 'missing'") {
		t.Fatalf("stderr lacks the failing line or exception:\n%s", errOut)
	}
	for _, bad := range []string{"Traceback", "soma_tools.py", "<string>", "exec("} {
		if strings.Contains(errOut, bad) {
			t.Fatalf("stderr leaks wrapper frames (%q):\n%s", bad, errOut)
		}
	}
}

func TestExecuteCodeSyntaxErrorAndSysExit(t *testing.T) {
	_, errOut, exit := runSnippet(t, "x = 1\nif x ==\n")
	if exit != 1 || !strings.Contains(errOut, "line 2") || !strings.Contains(errOut, "SyntaxError") {
		t.Fatalf("exit=%d stderr=%s", exit, errOut)
	}
	_, errOut, exit = runSnippet(t, "import sys\nsys.exit(3)\n")
	if exit != 3 || errOut != "" {
		t.Fatalf("sys.exit not preserved: exit=%d stderr=%q", exit, errOut)
	}
}
