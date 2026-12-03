package scripts

import (
	"archive/tar"
	"bytes"
	"compress/gzip"
	"crypto/sha256"
	"encoding/hex"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"testing"
)

const tag = "v9.9.9"

func platform(t *testing.T) (string, string) {
	t.Helper()
	if runtime.GOOS != "linux" && runtime.GOOS != "darwin" {
		t.Skip("installer supports linux and darwin only")
	}
	if runtime.GOARCH != "amd64" && runtime.GOARCH != "arm64" {
		t.Skip("installer supports amd64 and arm64 only")
	}
	for _, tool := range []string{"sh", "curl", "tar"} {
		if _, err := exec.LookPath(tool); err != nil {
			t.Skipf("%s not available", tool)
		}
	}
	return runtime.GOOS, runtime.GOARCH
}

// buildRelease creates a fake release: archive laid out as release.yml does, plus SHA256SUMS.
func buildRelease(t *testing.T, goos, goarch string) (archive []byte, name string) {
	t.Helper()
	name = fmt.Sprintf("soma-%s-%s-%s", tag, goos, goarch)
	var buf bytes.Buffer
	gz := gzip.NewWriter(&buf)
	tw := tar.NewWriter(gz)
	_ = tw.WriteHeader(&tar.Header{Name: name + "/", Typeflag: tar.TypeDir, Mode: 0o755})
	for _, bin := range []string{"soma", "soma-bridge-discord"} {
		body := []byte("#!/bin/sh\necho fake " + bin + "\n")
		_ = tw.WriteHeader(&tar.Header{Name: name + "/" + bin, Mode: 0o755, Size: int64(len(body)), Typeflag: tar.TypeReg})
		_, _ = tw.Write(body)
	}
	_ = tw.Close()
	_ = gz.Close()
	return buf.Bytes(), name
}

func releaseServer(t *testing.T, archiveName string, archive []byte, sums string) *httptest.Server {
	t.Helper()
	mux := http.NewServeMux()
	mux.HandleFunc("/latest", func(w http.ResponseWriter, r *http.Request) {
		http.Redirect(w, r, "/tag/"+tag, http.StatusFound)
	})
	mux.HandleFunc("/tag/"+tag, func(w http.ResponseWriter, r *http.Request) { _, _ = w.Write([]byte("release page")) })
	mux.HandleFunc("/download/"+tag+"/"+archiveName+".tar.gz", func(w http.ResponseWriter, r *http.Request) { _, _ = w.Write(archive) })
	mux.HandleFunc("/download/"+tag+"/SHA256SUMS", func(w http.ResponseWriter, r *http.Request) { _, _ = w.Write([]byte(sums)) })
	srv := httptest.NewServer(mux)
	t.Cleanup(srv.Close)
	return srv
}

func sumsFor(archiveName string, archive []byte) string {
	h := sha256.Sum256(archive)
	return fmt.Sprintf("%s  %s.tar.gz\n%s  soma-other.tar.gz\n", hex.EncodeToString(h[:]), archiveName, strings.Repeat("0", 64))
}

func runInstaller(t *testing.T, env []string) (string, error) {
	t.Helper()
	cmd := exec.Command("sh", "install.sh")
	cmd.Env = append([]string{"PATH=" + os.Getenv("PATH"), "HOME=" + t.TempDir()}, env...)
	out, err := cmd.CombinedOutput()
	return string(out), err
}

func TestInstallSuccessLatestAndPinned(t *testing.T) {
	goos, goarch := platform(t)
	archive, name := buildRelease(t, goos, goarch)
	srv := releaseServer(t, name, archive, sumsFor(name, archive))

	for _, pinned := range []bool{false, true} {
		dir := filepath.Join(t.TempDir(), "bin")
		env := []string{"SOMA_INSTALL_BASE_URL=" + srv.URL, "SOMA_INSTALL_DIR=" + dir}
		if pinned {
			env = append(env, "SOMA_VERSION="+tag)
		}
		out, err := runInstaller(t, env)
		if err != nil {
			t.Fatalf("pinned=%v install failed: %v\n%s", pinned, err, out)
		}
		for _, bin := range []string{"soma", "soma-bridge-discord"} {
			st, err := os.Stat(filepath.Join(dir, bin))
			if err != nil || st.Mode().Perm()&0o111 == 0 {
				t.Fatalf("%s not installed executable: %v", bin, err)
			}
		}
		if !strings.Contains(out, "Checksum OK") || !strings.Contains(out, "is not on your PATH") {
			t.Fatalf("expected checksum and PATH hint in output:\n%s", out)
		}
		run, err := exec.Command(filepath.Join(dir, "soma")).CombinedOutput()
		if err != nil || !strings.Contains(string(run), "fake soma") {
			t.Fatalf("installed binary does not run: %v %s", err, run)
		}
	}
}

func TestInstallNoPathHintWhenOnPath(t *testing.T) {
	goos, goarch := platform(t)
	archive, name := buildRelease(t, goos, goarch)
	srv := releaseServer(t, name, archive, sumsFor(name, archive))
	dir := filepath.Join(t.TempDir(), "bin")
	out, err := runInstaller(t, []string{"SOMA_INSTALL_BASE_URL=" + srv.URL, "SOMA_INSTALL_DIR=" + dir, "SOMA_VERSION=" + tag, "PATH=" + dir + ":" + os.Getenv("PATH")})
	if err != nil {
		t.Fatalf("%v\n%s", err, out)
	}
	if strings.Contains(out, "is not on your PATH") {
		t.Fatalf("unexpected PATH hint:\n%s", out)
	}
}

func TestInstallRefusesCorruptedChecksum(t *testing.T) {
	goos, goarch := platform(t)
	archive, name := buildRelease(t, goos, goarch)
	bad := fmt.Sprintf("%s  %s.tar.gz\n", strings.Repeat("a", 64), name)
	srv := releaseServer(t, name, archive, bad)
	dir := filepath.Join(t.TempDir(), "bin")
	out, err := runInstaller(t, []string{"SOMA_INSTALL_BASE_URL=" + srv.URL, "SOMA_INSTALL_DIR=" + dir, "SOMA_VERSION=" + tag})
	if err == nil || !strings.Contains(out, "checksum mismatch") {
		t.Fatalf("expected refusal, err=%v\n%s", err, out)
	}
	if _, statErr := os.Stat(filepath.Join(dir, "soma")); statErr == nil {
		t.Fatal("binary installed despite checksum mismatch")
	}
}

func TestInstallRefusesArchiveMissingFromSums(t *testing.T) {
	goos, goarch := platform(t)
	archive, name := buildRelease(t, goos, goarch)
	srv := releaseServer(t, name, archive, strings.Repeat("b", 64)+"  something-else.tar.gz\n")
	dir := filepath.Join(t.TempDir(), "bin")
	out, err := runInstaller(t, []string{"SOMA_INSTALL_BASE_URL=" + srv.URL, "SOMA_INSTALL_DIR=" + dir, "SOMA_VERSION=" + tag})
	if err == nil || !strings.Contains(out, "not listed in SHA256SUMS") {
		t.Fatalf("err=%v\n%s", err, out)
	}
}

func TestInstallWindowsShellPointsToWSL2(t *testing.T) {
	if _, err := exec.LookPath("sh"); err != nil {
		t.Skip("no sh")
	}
	fake := t.TempDir()
	if err := os.WriteFile(filepath.Join(fake, "uname"), []byte("#!/bin/sh\necho MINGW64_NT-10.0\n"), 0o755); err != nil {
		t.Fatal(err)
	}
	out, err := runInstaller(t, []string{"PATH=" + fake + ":" + os.Getenv("PATH")})
	if err == nil || !strings.Contains(out, "WSL2") {
		t.Fatalf("expected WSL2 refusal, err=%v\n%s", err, out)
	}
}

func TestInstallScriptSyntax(t *testing.T) {
	if out, err := exec.Command("sh", "-n", "install.sh").CombinedOutput(); err != nil {
		t.Fatalf("sh -n: %v\n%s", err, out)
	}
	if sc, err := exec.LookPath("shellcheck"); err == nil {
		if out, err := exec.Command(sc, "install.sh").CombinedOutput(); err != nil {
			t.Fatalf("shellcheck: %v\n%s", err, out)
		}
	}
}
