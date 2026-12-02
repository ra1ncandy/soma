package sandbox

import (
	"os"
	"path/filepath"
	"strings"
)

// sandboxPath returns the PATH a sandboxed command gets: the scrubbed default unless the
// operator's tool environment sets its own.
func sandboxPath(env map[string]string) string {
	for _, kv := range ScrubEnv(env) {
		if v, ok := strings.CutPrefix(kv, "PATH="); ok {
			return v
		}
	}
	return ""
}

// systemRoots are the host trees every bwrap sandbox shows read-only at the same path.
var systemRoots = []string{"/usr", "/bin", "/sbin", "/lib", "/lib64"}

// hostPath maps a path as the sandbox sees it to the host file backing it, or "" when the
// sandbox does not show that path (for example anything under /etc or the user's home).
func hostPath(p string, mounts []ToolMount) string {
	for _, m := range mounts {
		dest := m.Dest
		if dest == "" {
			dest = m.Host
		}
		if within(p, dest) {
			return filepath.Join(m.Host, strings.TrimPrefix(p, dest))
		}
	}
	for _, r := range systemRoots {
		if within(p, r) {
			return p
		}
	}
	return ""
}

// runnableInSandbox reports whether p, followed through symlinks the way the sandbox would
// follow them, ends at an executable regular file. A link out to a path the sandbox does not
// show (Debian's /usr/bin/java points into /etc/alternatives) counts as absent.
func runnableInSandbox(p string, mounts []ToolMount) bool {
	for hops := 0; hops < 16; hops++ {
		host := hostPath(p, mounts)
		if host == "" {
			return false
		}
		info, err := os.Lstat(host)
		if err != nil {
			return false
		}
		if info.Mode()&os.ModeSymlink == 0 {
			return info.Mode().IsRegular() && info.Mode().Perm()&0o111 != 0
		}
		target, err := os.Readlink(host)
		if err != nil {
			return false
		}
		if !filepath.IsAbs(target) {
			target = filepath.Join(filepath.Dir(p), target)
		}
		p = filepath.Clean(target)
	}
	return false
}

// InstalledPrograms splits names into those a sandboxed command would find on its PATH and
// those it would not, keeping the order of names. It reads the same PATH and mounts the
// sandbox is given, so the answer follows the operator's configuration.
func InstalledPrograms(names []string) (found, missing []string) {
	t := loadOperatorTools()
	var dirs []string
	if t.err == nil {
		dirs = strings.Split(sandboxPath(t.env), ":")
	} else {
		dirs = strings.Split(sandboxPath(nil), ":")
	}
	for _, name := range names {
		ok := false
		for _, d := range dirs {
			if d != "" && runnableInSandbox(filepath.Join(d, name), t.mounts) {
				ok = true
				break
			}
		}
		if ok {
			found = append(found, name)
		} else {
			missing = append(missing, name)
		}
	}
	return found, missing
}
