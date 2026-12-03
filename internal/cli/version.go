package cli

import (
	"context"
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"net/http"
	"os"
	"runtime"
	"runtime/debug"
	"strings"
	"time"

	"github.com/spf13/cobra"
)

// Set at build time with
//
//	-ldflags "-X <module>/internal/cli.buildVersion=v1.2.3
//	          -X <module>/internal/cli.buildCommit=abc123
//	          -X <module>/internal/cli.buildDate=2026-01-02T03:04:05Z"
//
// When unset they fall back to the build info embedded by `go build`, then to "dev".
var (
	buildVersion = ""
	buildCommit  = ""
	buildDate    = ""
)

// VersionInfo describes the running binary.
type VersionInfo struct {
	Version   string `json:"version"`
	Commit    string `json:"commit,omitempty"`
	BuildDate string `json:"build_date,omitempty"`
	GoVersion string `json:"go_version"`
	OS        string `json:"os"`
	Arch      string `json:"arch"`
}

// Info returns the resolved version information.
func Info() VersionInfo {
	vi := VersionInfo{
		Version:   buildVersion,
		Commit:    buildCommit,
		BuildDate: buildDate,
		GoVersion: runtime.Version(),
		OS:        runtime.GOOS,
		Arch:      runtime.GOARCH,
	}
	if bi, ok := debug.ReadBuildInfo(); ok {
		dirty := false
		for _, s := range bi.Settings {
			switch s.Key {
			case "vcs.revision":
				if vi.Commit == "" {
					vi.Commit = s.Value
				}
			case "vcs.time":
				if vi.BuildDate == "" {
					vi.BuildDate = s.Value
				}
			case "vcs.modified":
				dirty = s.Value == "true"
			}
		}
		if vi.Version == "" && bi.Main.Version != "" && bi.Main.Version != "(devel)" {
			vi.Version = bi.Main.Version // `go install ...@vX.Y.Z`
		}
		if buildCommit == "" && vi.Commit != "" && dirty {
			vi.Commit += "-dirty"
		}
	}
	if vi.Version == "" {
		vi.Version = "dev"
	}
	return vi
}

// CurrentVersion returns the version string alone (recorded in reports).
func CurrentVersion() string { return Info().Version }

func shortCommit(c string) string {
	dirty := strings.HasSuffix(c, "-dirty")
	c = strings.TrimSuffix(c, "-dirty")
	if len(c) > 12 {
		c = c[:12]
	}
	if dirty {
		c += "-dirty"
	}
	return c
}

func (v VersionInfo) human() string {
	var extra []string
	if v.Commit != "" {
		extra = append(extra, "commit "+shortCommit(v.Commit))
	}
	if v.BuildDate != "" {
		extra = append(extra, "built "+v.BuildDate)
	}
	extra = append(extra, v.OS+"/"+v.Arch)
	return "soma " + v.Version + " (" + strings.Join(extra, ", ") + ")"
}

const defaultReleaseAPI = "https://api.github.com/repos/ra1ncandy/soma/releases/latest"

// releaseAPIURL is overridable for tests and mirrors.
func releaseAPIURL() string {
	if u := strings.TrimSpace(os.Getenv("SOMA_RELEASE_API_URL")); u != "" {
		return u
	}
	return defaultReleaseAPI
}

const installCommand = "curl -fsSL https://raw.githubusercontent.com/ra1ncandy/soma/main/scripts/install.sh | sh"

func newVersionCmd() *cobra.Command {
	var asJSON, check bool
	cmd := &cobra.Command{
		Use:   "version",
		Short: "Print the soma version (--check asks GitHub for a newer release)",
		Args:  cobra.NoArgs,
		RunE: func(cmd *cobra.Command, _ []string) error {
			out := cmd.OutOrStdout()
			vi := Info()
			if !check {
				if asJSON {
					return writeJSONLine(out, vi)
				}
				_, _ = fmt.Fprintln(out, vi.human())
				return nil
			}
			res, err := checkLatest(cmd.Context(), http.DefaultClient, releaseAPIURL(), vi.Version)
			if asJSON {
				doc := struct {
					VersionInfo
					Latest          string `json:"latest,omitempty"`
					UpdateAvailable bool   `json:"update_available"`
					CheckError      string `json:"check_error,omitempty"`
				}{VersionInfo: vi, Latest: res.Latest, UpdateAvailable: res.UpdateAvailable}
				if err != nil {
					doc.CheckError = err.Error()
				}
				if wErr := writeJSONLine(out, doc); wErr != nil {
					return wErr
				}
				return err
			}
			_, _ = fmt.Fprintln(out, vi.human())
			if err != nil {
				return fmt.Errorf("update check failed: %w", err)
			}
			switch {
			case res.UpdateAvailable:
				_, _ = fmt.Fprintf(out, "Update available: %s (you have %s). Install it with:\n  %s\n", res.Latest, vi.Version, installCommand)
			case res.Comparable:
				_, _ = fmt.Fprintf(out, "You are up to date (latest release is %s).\n", res.Latest)
			default:
				_, _ = fmt.Fprintf(out, "Latest release is %s; this build (%s) is not a release version, so it cannot be compared. Install the release with:\n  %s\n", res.Latest, vi.Version, installCommand)
			}
			return nil
		},
	}
	cmd.Flags().BoolVar(&asJSON, "json", false, "Print version information as JSON")
	cmd.Flags().BoolVar(&check, "check", false, "Ask GitHub whether a newer release exists (one request, only when this flag is given)")
	return cmd
}

func writeJSONLine(w io.Writer, v any) error {
	enc := json.NewEncoder(w)
	enc.SetIndent("", "  ")
	return enc.Encode(v)
}

type checkResult struct {
	Latest          string
	UpdateAvailable bool
	Comparable      bool // the running version parsed as a release version
}

// checkLatest performs the single on-demand GET. It sends only a generic User-Agent.
func checkLatest(ctx context.Context, hc *http.Client, url, current string) (checkResult, error) {
	if ctx == nil {
		ctx = context.Background()
	}
	cctx, cancel := context.WithTimeout(ctx, 10*time.Second)
	defer cancel()
	req, err := http.NewRequestWithContext(cctx, http.MethodGet, url, nil)
	if err != nil {
		return checkResult{}, err
	}
	req.Header.Set("User-Agent", "soma/"+current)
	req.Header.Set("Accept", "application/vnd.github+json")
	resp, err := hc.Do(req)
	if err != nil {
		return checkResult{}, err
	}
	defer func() { _ = resp.Body.Close() }()
	if resp.StatusCode != http.StatusOK {
		return checkResult{}, fmt.Errorf("release API answered HTTP %d", resp.StatusCode)
	}
	var doc struct {
		TagName string `json:"tag_name"`
	}
	if err := json.NewDecoder(io.LimitReader(resp.Body, 1<<20)).Decode(&doc); err != nil {
		return checkResult{}, fmt.Errorf("decode release response: %w", err)
	}
	if doc.TagName == "" {
		return checkResult{}, errors.New("release response had no tag_name")
	}
	res := checkResult{Latest: doc.TagName}
	cur, curOK := parseSemver(current)
	lat, latOK := parseSemver(doc.TagName)
	if curOK && latOK {
		res.Comparable = true
		res.UpdateAvailable = compareSemver(lat, cur) > 0
	}
	return res, nil
}

// parseSemver parses vMAJOR.MINOR[.PATCH], ignoring any -prerelease, +build or git-describe suffix.
func parseSemver(s string) ([3]int, bool) {
	var out [3]int
	s = strings.TrimPrefix(strings.TrimSpace(s), "v")
	if i := strings.IndexAny(s, "-+ "); i >= 0 {
		s = s[:i]
	}
	parts := strings.Split(s, ".")
	if len(parts) < 2 || len(parts) > 3 {
		return out, false
	}
	for i, p := range parts {
		if p == "" {
			return out, false
		}
		n := 0
		for _, r := range p {
			if r < '0' || r > '9' {
				return out, false
			}
			n = n*10 + int(r-'0')
		}
		out[i] = n
	}
	return out, true
}

func compareSemver(a, b [3]int) int {
	for i := range a {
		if a[i] != b[i] {
			if a[i] > b[i] {
				return 1
			}
			return -1
		}
	}
	return 0
}
