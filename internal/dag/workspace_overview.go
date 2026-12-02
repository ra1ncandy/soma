package dag

import (
	"fmt"
	"io/fs"
	"os"
	"strings"

	"github.com/ra1ncandy/soma/internal/sandbox"
)

const (
	overviewMaxEntries = 120
	overviewMaxChars   = 4000
)

// workspaceOverview lists the workspace's files (path and size) for the first turn of a run, so
// the model can go straight to reading what matters instead of spending a call on fs_list. It is
// bounded: large trees are cut off with a pointer to fs_list and fs_grep. A final line names the
// common programs the command sandbox has. Returns "" only when dir is empty.
func workspaceOverview(dir string) string {
	if strings.TrimSpace(dir) == "" {
		return ""
	}
	var lines []string
	chars, more := 0, 0
	_ = fs.WalkDir(os.DirFS(dir), ".", func(p string, d fs.DirEntry, err error) error {
		if err != nil || p == "." {
			return nil
		}
		name := d.Name()
		if d.IsDir() {
			if name == ".git" || name == ".soma" || heavyDir(name) {
				return fs.SkipDir
			}
			return nil
		}
		if name == ".soma" || !d.Type().IsRegular() {
			return nil
		}
		if len(lines) >= overviewMaxEntries || chars >= overviewMaxChars {
			more++
			return nil
		}
		line := p
		if info, iErr := d.Info(); iErr == nil {
			line = fmt.Sprintf("%s (%s)", p, humanSize(info.Size()))
		}
		lines = append(lines, line)
		chars += len(line) + 1
		return nil
	})
	var b strings.Builder
	if len(lines) > 0 {
		b.WriteString("Workspace files at the start of this run (no need to call fs_list for these):\n")
		b.WriteString(strings.Join(lines, "\n"))
		if more > 0 {
			fmt.Fprintf(&b, "\n... and %d more files not shown; use fs_list or fs_grep to find them.", more)
		}
		b.WriteString("\n")
	}
	// An empty workspace still gets the sandbox line: that is where a task written from scratch
	// most needs to know what it can run.
	b.WriteString(sandboxProgramsLine())
	return b.String()
}

// commonPrograms are the programs a model tends to probe for, in the order they are reported.
var commonPrograms = []string{
	"python3", "pytest", "pip", "node", "npm", "go", "java", "javac", "gcc", "g++",
	"make", "git", "sqlite3", "jq", "curl", "cargo", "ruby",
}

// sandboxProgramsLine says which common programs a sandboxed command finds on its PATH, so the
// model does not spend a call per program to find out, and how /tmp and the working directory
// behave across commands. The lookup reads the sandbox's own PATH and mounts.
func sandboxProgramsLine() string {
	found, missing := sandbox.InstalledPrograms(commonPrograms)
	var b strings.Builder
	b.WriteString("Shell commands:")
	if len(found) > 0 {
		b.WriteString(" installed: " + strings.Join(found, " ") + ".")
	}
	if len(missing) > 0 {
		b.WriteString(" not installed: " + strings.Join(missing, " ") + ".")
	}
	b.WriteString(" /tmp persists between this run's commands; each command starts in the workspace directory.")
	return b.String()
}

func humanSize(n int64) string {
	switch {
	case n >= 1<<20:
		return fmt.Sprintf("%.1f MB", float64(n)/(1<<20))
	case n >= 1<<10:
		return fmt.Sprintf("%.1f KB", float64(n)/(1<<10))
	}
	return fmt.Sprintf("%d B", n)
}
