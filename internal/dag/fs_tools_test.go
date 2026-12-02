package dag

import (
	"context"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/vmem"
)

func newFSToolRunner(t *testing.T) *LocalToolRunner {
	t.Helper()
	st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = st.Close() })
	return NewLocalToolRunner(vmem.NewManager(st))
}

// The model can create symlinks inside the workspace via exec; host-side fs tools must not follow
// them out of the workspace.
func TestFSToolsDoNotFollowSymlinksOutOfWorkspace(t *testing.T) {
	ctx := context.Background()
	outside := t.TempDir()
	if err := os.WriteFile(filepath.Join(outside, "secret.txt"), []byte("HOST-SECRET needle"), 0o600); err != nil {
		t.Fatal(err)
	}
	ws := t.TempDir()
	if err := os.Symlink(outside, filepath.Join(ws, "dirlink")); err != nil {
		t.Fatal(err)
	}
	if err := os.Symlink(filepath.Join(outside, "secret.txt"), filepath.Join(ws, "filelink")); err != nil {
		t.Fatal(err)
	}
	r := newFSToolRunner(t)

	for _, p := range []string{"dirlink/secret.txt", "filelink"} {
		out, err := r.Execute(ctx, ToolCall{Name: "fs_read", ArgsJSON: `{"path":"` + p + `"}`, WorkspaceDir: ws})
		if err == nil || strings.Contains(string(out.Content), "HOST-SECRET") {
			t.Fatalf("fs_read %s escaped the workspace: content=%q err=%v", p, out.Content, err)
		}
	}
	if _, err := r.Execute(ctx, ToolCall{Name: "fs_write", ArgsJSON: `{"path":"dirlink/planted.txt","content":"x"}`, WorkspaceDir: ws}); err == nil {
		t.Fatal("fs_write through a symlinked directory should fail")
	}
	if _, err := os.Stat(filepath.Join(outside, "planted.txt")); err == nil {
		t.Fatal("fs_write created a file outside the workspace")
	}
	if _, err := r.Execute(ctx, ToolCall{Name: "fs_write", ArgsJSON: `{"path":"filelink","content":"overwritten"}`, WorkspaceDir: ws}); err == nil {
		t.Fatal("fs_write through a symlinked file should fail")
	}
	if got, _ := os.ReadFile(filepath.Join(outside, "secret.txt")); !strings.Contains(string(got), "HOST-SECRET") {
		t.Fatal("fs_write overwrote a file outside the workspace")
	}
	out, err := r.Execute(ctx, ToolCall{Name: "fs_grep", ArgsJSON: `{"pattern":"needle"}`, WorkspaceDir: ws})
	if err != nil || strings.Contains(string(out.Content), "HOST-SECRET") {
		t.Fatalf("fs_grep read through a symlink: content=%q err=%v", out.Content, err)
	}
}

func TestFSToolsProtectKernelAndGitDirs(t *testing.T) {
	ctx := context.Background()
	ws := t.TempDir()
	if err := os.MkdirAll(filepath.Join(ws, ".soma"), 0o755); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(ws, ".soma", "harness.json"), []byte(`{"api_key":"sk-secret"}`), 0o600); err != nil {
		t.Fatal(err)
	}
	r := newFSToolRunner(t)
	if out, err := r.Execute(ctx, ToolCall{Name: "fs_read", ArgsJSON: `{"path":".soma/harness.json"}`, WorkspaceDir: ws}); err == nil {
		t.Fatalf("fs_read of .soma should be refused, got %q", out.Content)
	}
	if _, err := r.Execute(ctx, ToolCall{Name: "fs_write", ArgsJSON: `{"path":".git/hooks/pre-commit","content":"#!/bin/sh"}`, WorkspaceDir: ws}); err == nil {
		t.Fatal("fs_write into .git should be refused")
	}
}

func TestFSWriteReadPatchRoundTrip(t *testing.T) {
	ctx := context.Background()
	ws := t.TempDir()
	r := newFSToolRunner(t)
	if _, err := r.Execute(ctx, ToolCall{Name: "fs_write", ArgsJSON: `{"path":"a/b/c.txt","content":"one\ntwo\nthree\n"}`, WorkspaceDir: ws}); err != nil {
		t.Fatal(err)
	}
	if _, err := r.Execute(ctx, ToolCall{Name: "fs_patch", ArgsJSON: `{"path":"a/b/c.txt","search":"two","replace":"TWO"}`, WorkspaceDir: ws}); err != nil {
		t.Fatal(err)
	}
	out, err := r.Execute(ctx, ToolCall{Name: "fs_read", ArgsJSON: `{"path":"a/b/c.txt","start_line":2,"end_line":2}`, WorkspaceDir: ws})
	if err != nil || !strings.Contains(string(out.Content), "L2: TWO") {
		t.Fatalf("round trip: %q err=%v", out.Content, err)
	}
	out, err = r.Execute(ctx, ToolCall{Name: "fs_grep", ArgsJSON: `{"pattern":"T[A-Z]O","path":"a"}`, WorkspaceDir: ws})
	if err != nil || !strings.Contains(string(out.Content), "a/b/c.txt:L2: TWO") {
		t.Fatalf("grep: %q err=%v", out.Content, err)
	}
	out, err = r.Execute(ctx, ToolCall{Name: "fs_list", ArgsJSON: `{}`, WorkspaceDir: ws})
	if err != nil || strings.TrimSpace(string(out.Content)) != "a/b/c.txt" {
		t.Fatalf("list: %q err=%v", out.Content, err)
	}
}

func fsCall(t *testing.T, r *LocalToolRunner, ws, name, args string) string {
	t.Helper()
	out, err := r.Execute(context.Background(), ToolCall{Name: name, ArgsJSON: args, WorkspaceDir: ws})
	if err != nil {
		t.Fatalf("%s %s: %v", name, args, err)
	}
	return string(out.Content)
}

func TestFSReadNotesCRLFOnlyWhenPresent(t *testing.T) {
	ws := t.TempDir()
	r := newFSToolRunner(t)
	if err := os.WriteFile(filepath.Join(ws, "crlf.csv"), []byte("a,b\r\n1,2\r\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(ws, "mixed.txt"), []byte("a\r\nb\nc\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(ws, "lf.txt"), []byte("a\nb\n"), 0o644); err != nil {
		t.Fatal(err)
	}
	if got := fsCall(t, r, ws, "fs_read", `{"path":"crlf.csv"}`); !strings.HasPrefix(got, "note: file uses CRLF") || !strings.HasSuffix(got, "a,b\r\n1,2\r\n") {
		t.Fatalf("whole-file CRLF read: %q", got)
	}
	if got := fsCall(t, r, ws, "fs_read", `{"path":"crlf.csv","start_line":1,"end_line":2}`); !strings.HasPrefix(got, "note: file uses CRLF") || !strings.Contains(got, "L2: 1,2") {
		t.Fatalf("range CRLF read: %q", got)
	}
	if got := fsCall(t, r, ws, "fs_read", `{"path":"mixed.txt"}`); !strings.HasPrefix(got, "note: file has mixed line endings (1 CRLF, 2 LF-only)\n") {
		t.Fatalf("mixed read: %q", got)
	}
	if got := fsCall(t, r, ws, "fs_read", `{"path":"lf.txt"}`); got != "a\nb\n" {
		t.Fatalf("LF whole-file read must be untouched: %q", got)
	}
	if got := fsCall(t, r, ws, "fs_read", `{"path":"lf.txt","start_line":1,"end_line":1}`); strings.Contains(got, "note:") {
		t.Fatalf("LF range read must carry no note: %q", got)
	}
}

func TestFSWriteReportsWhatLanded(t *testing.T) {
	ws := t.TempDir()
	r := newFSToolRunner(t)
	cases := []struct {
		args string
		want string
		not  string
	}{
		{`{"path":"a.txt","content":"x\ny\n"}`, "wrote 4 bytes to a.txt (2 lines)", "CRLF"},
		{`{"path":"b.csv","content":"a,b\r\n1,2\r\n"}`, `wrote 10 bytes to b.csv (2 lines, uses CRLF ("\r\n") line endings)`, "JSON"},
		{`{"path":"c.json","content":"{\"a\":1}"}`, "wrote 7 bytes to c.json (1 lines, valid JSON)", "NOT"},
		{`{"path":"d.json","content":"{\"a\":1,}"}`, "NOT valid JSON", ""},
		{`{"path":"d.json","content":"\n]","append":true}`, "appended 2 bytes to d.json (now ", ""},
	}
	for _, c := range cases {
		got := fsCall(t, r, ws, "fs_write", c.args)
		if !strings.Contains(got, c.want) || (c.not != "" && strings.Contains(got, c.not)) || strings.Contains(got, "\n") {
			t.Errorf("%s -> %q, want %q without %q", c.args, got, c.want, c.not)
		}
	}
}

func TestFSPatchMissReportsNearbyLines(t *testing.T) {
	ws := t.TempDir()
	r := newFSToolRunner(t)
	fsCall(t, r, ws, "fs_write", `{"path":"m.txt","content":"one\ntwo words here\nthree\n"}`)
	_, err := r.Execute(context.Background(), ToolCall{Name: "fs_patch", ArgsJSON: `{"path":"m.txt","patch":"<<<<<<< SEARCH\ntwo words there\n=======\nx\n>>>>>>> REPLACE"}`, WorkspaceDir: ws})
	if err == nil || !strings.Contains(err.Error(), "L2: two words here") {
		t.Fatalf("err=%v", err)
	}
}
