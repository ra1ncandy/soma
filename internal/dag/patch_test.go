package dag

import (
	"strings"
	"testing"
)

const patchSample = "alpha\nbeta\ngamma\ndelta\n"

func TestPatchAcceptsLooseMarkers(t *testing.T) {
	cases := map[string]string{
		"canonical":       "<<<<<<< SEARCH\nbeta\n=======\nBETA\n>>>>>>> REPLACE",
		"footer text":     "<<<<<<< SEARCH\nbeta\n=======\nBETA\n>>>>>>> updated",
		"separator text":  "<<<<<<< SEARCH\nbeta\n======= with the fix\nBETA\n>>>>>>> REPLACE",
		"lowercase head":  "<<<<<<< search\nbeta\n=======\nBETA\n>>>>>>>",
		"longer markers":  "<<<<<<<<< SEARCH\nbeta\n=========\nBETA\n>>>>>>>>> REPLACE",
		"fenced":          "```\n<<<<<<< SEARCH\nbeta\n=======\nBETA\n>>>>>>> REPLACE\n```\n",
		"crlf patch text": "<<<<<<< SEARCH\r\nbeta\r\n=======\r\nBETA\r\n>>>>>>> REPLACE\r\n",
	}
	for name, patch := range cases {
		got, n, err := ApplyFilePatch(patchSample, patch, nil)
		if err != nil || n != 1 || got != "alpha\nBETA\ngamma\ndelta\n" {
			t.Errorf("%s: got %q n=%d err=%v", name, got, n, err)
		}
	}
}

func TestPatchSeveralBlocksInOneCall(t *testing.T) {
	patch := "<<<<<<< SEARCH\nalpha\n=======\nA\n>>>>>>> REPLACE\n\n<<<<<<< SEARCH\ndelta\n=======\nD\n>>>>>>> done\n"
	got, n, err := ApplyFilePatch(patchSample, patch, nil)
	if err != nil || n != 2 || got != "A\nbeta\ngamma\nD\n" {
		t.Fatalf("got %q n=%d err=%v", got, n, err)
	}
}

func TestPatchEmptyReplaceDeletes(t *testing.T) {
	got, _, err := ApplyFilePatch(patchSample, "<<<<<<< SEARCH\nbeta\n=======\n>>>>>>> REPLACE", nil)
	if err != nil || got != "alpha\n\ngamma\ndelta\n" {
		t.Fatalf("got %q err=%v", got, err)
	}
}

func TestPatchUnifiedDiffStillWorks(t *testing.T) {
	patch := "--- a/f\n+++ b/f\n@@ -1,3 +1,3 @@\n alpha\n-beta\n+BETA\n gamma\n"
	got, _, err := ApplyFilePatch(patchSample, patch, nil)
	if err != nil || got != "alpha\nBETA\ngamma\ndelta\n" {
		t.Fatalf("got %q err=%v", got, err)
	}
}

// A context line " =======" in a unified diff is an RST underline, not a SEARCH/REPLACE marker.
func TestPatchUnifiedDiffWithUnderlineContext(t *testing.T) {
	doc := "Title\n=======\nold text\n"
	patch := "--- a/f\n+++ b/f\n@@ -1,3 +1,3 @@\n Title\n =======\n-old text\n+new text\n"
	got, _, err := ApplyFilePatch(doc, patch, nil)
	if err != nil || got != "Title\n=======\nnew text\n" {
		t.Fatalf("got %q err=%v", got, err)
	}
}

func TestPatchMissingMarkersNameTheMarker(t *testing.T) {
	cases := []struct{ name, patch, want string }{
		{"no separator", "<<<<<<< SEARCH\nbeta\n>>>>>>> REPLACE", `missing its "=======" line`},
		{"eof in search", "<<<<<<< SEARCH\nbeta\n", `missing its "=======" line`},
		{"no footer", "<<<<<<< SEARCH\nbeta\n=======\nBETA\n", `missing its closing ">>>>>>> REPLACE" line`},
		{"no footer before next block", "<<<<<<< SEARCH\nbeta\n=======\nBETA\n<<<<<<< SEARCH\ngamma\n=======\nG\n>>>>>>> REPLACE", `missing its ">>>>>>> REPLACE" line before the next`},
		{"no header", "beta\n=======\nBETA\n>>>>>>> REPLACE", `no "<<<<<<< SEARCH" line`},
	}
	for _, c := range cases {
		_, _, err := ApplyFilePatch(patchSample, c.patch, nil)
		if err == nil || !strings.Contains(err.Error(), c.want) || !strings.Contains(err.Error(), "expected form:") {
			t.Errorf("%s: err=%v, want it to contain %q and the expected form", c.name, err, c.want)
		}
		if err != nil && strings.Contains(err.Error(), "\n") {
			t.Errorf("%s: marker error must be one line: %q", c.name, err)
		}
	}
}

func TestPatchSearchMissShowsClosestLines(t *testing.T) {
	file := "package main\n\nfunc add(a, b int) int {\n\treturn a + b\n}\n\nfunc sub(a, b int) int {\n\treturn a - b\n}\n"
	patch := "<<<<<<< SEARCH\nfunc sub(a, b int) int {\n\treturn a - b - 1\n}\n=======\nfunc sub() {}\n>>>>>>> REPLACE"
	_, _, err := ApplyFilePatch(file, patch, nil)
	if err == nil {
		t.Fatal("expected a miss")
	}
	msg := err.Error()
	for _, want := range []string{"hunk #1", "L7: func sub(a, b int) int {", "L8: \treturn a - b", "nothing was written"} {
		if !strings.Contains(msg, want) {
			t.Errorf("error lacks %q:\n%s", want, msg)
		}
	}
}

func TestPatchSearchMissWithNothingSimilar(t *testing.T) {
	_, _, err := ApplyFilePatch(patchSample, "<<<<<<< SEARCH\nzzz qqq\n=======\nx\n>>>>>>> REPLACE", nil)
	if err == nil || !strings.Contains(err.Error(), "fs_read") {
		t.Fatalf("err=%v", err)
	}
}

func TestPatchNeverAppliesAmbiguously(t *testing.T) {
	file := "x = 1\ny = 2\nx = 1\nz = 3\n"
	_, _, err := ApplyFilePatch(file, "<<<<<<< SEARCH\nx = 1\n=======\nx = 9\n>>>>>>> REPLACE", nil)
	if err == nil || !strings.Contains(err.Error(), "matched 2 locations") {
		t.Fatalf("exact duplicate: err=%v", err)
	}
	// Same ambiguity found only once whitespace is ignored.
	_, _, err = ApplyFilePatch("  x = 1\ny = 2\n\tx = 1\n", "<<<<<<< SEARCH\nx = 1\n=======\nx = 9\n>>>>>>> REPLACE", nil)
	if err == nil || !strings.Contains(err.Error(), "matched 2 locations") {
		t.Fatalf("fuzzy duplicate: err=%v", err)
	}
	got, _, err := ApplyFilePatch(file, "", []HunkSpec{{Search: "x = 1", Replace: "x = 9", ReplaceAll: true}})
	if err != nil || got != "x = 9\ny = 2\nx = 9\nz = 3\n" {
		t.Fatalf("replace_all: got %q err=%v", got, err)
	}
}

func TestPatchIsAllOrNothing(t *testing.T) {
	patch := "<<<<<<< SEARCH\nalpha\n=======\nA\n>>>>>>> REPLACE\n<<<<<<< SEARCH\nmissing\n=======\nM\n>>>>>>> REPLACE"
	got, _, err := ApplyFilePatch(patchSample, patch, nil)
	if err == nil || got != "" || !strings.Contains(err.Error(), "hunk #2") {
		t.Fatalf("got %q err=%v", got, err)
	}
}
