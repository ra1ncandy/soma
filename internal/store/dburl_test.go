package store

import (
	"strings"
	"testing"
)

// dbFileURL is written without the host's path rules so that the Windows form can be checked on
// any platform: CI runs on Linux and macOS, where a Windows-only branch would otherwise go untested.
func TestDBFileURL(t *testing.T) {
	cases := []struct{ name, in, want string }{
		{"unix path is unchanged", "/home/u/proj/.soma/project.db", "file:///home/u/proj/.soma/project.db"},
		{"windows backslashes", `C:\Users\u\proj\.soma\project.db`, "file:///C:/Users/u/proj/.soma/project.db"},
		{"windows forward slashes", "D:/work/.soma/project.db", "file:///D:/work/.soma/project.db"},
		{"spaces are escaped", `C:\My Projects\.soma\project.db`, "file:///C:/My%20Projects/.soma/project.db"},
		{"unix path with a colon is not a drive", "/srv/a:b/.soma/project.db", "file:///srv/a:b/.soma/project.db"},
	}
	for _, tc := range cases {
		u := dbFileURL(tc.in)
		if got := u.String(); got != tc.want {
			t.Errorf("%s: dbFileURL(%q) = %q, want %q", tc.name, tc.in, got, tc.want)
		}
	}

	// The DSN built on top of it must keep the drive letter out of the URI authority, which is what
	// made SQLite reject the database on Windows.
	dsn := buildSQLiteDSN(`C:\Users\u\.soma\project.db`, false)
	if !strings.HasPrefix(dsn, "file:///C:/Users/u/.soma/project.db?") {
		t.Errorf("DSN for a Windows path = %q", dsn)
	}
}
