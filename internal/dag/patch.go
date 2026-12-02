package dag

import (
	"errors"
	"fmt"
	"strconv"
	"strings"
	"unicode"
)

// HunkSpec represents a single search/replace block to apply to a file.
type HunkSpec struct {
	Search     string `json:"search"`
	Replace    string `json:"replace"`
	ReplaceAll bool   `json:"replace_all,omitempty"`
}

// ApplyFilePatch applies either SEARCH/REPLACE conflict-marker blocks, explicit HunkSpecs,
// or a unified diff to originalContent atomically. If any hunk fails to match, an error
// is returned and the caller never writes partial state.
func ApplyFilePatch(originalContent, patchText string, explicitHunks []HunkSpec) (string, int, error) {
	normOrig := strings.ReplaceAll(originalContent, "\r\n", "\n")
	useCRLF := strings.Contains(originalContent, "\r\n") && !strings.Contains(strings.ReplaceAll(originalContent, "\r\n", ""), "\n")

	hunks := append([]HunkSpec(nil), explicitHunks...)
	if strings.TrimSpace(patchText) != "" {
		parsed, err := parsePatchText(patchText)
		if err != nil {
			return "", 0, err
		}
		hunks = append(hunks, parsed...)
	}
	if len(hunks) == 0 {
		return "", 0, errors.New("fs_patch: no patch hunks provided (pass patch with SEARCH/REPLACE or unified diff, or search/replace fields)")
	}

	cur := normOrig
	for idx, h := range hunks {
		next, err := applySingleHunk(cur, h, idx+1)
		if err != nil {
			return "", idx, err
		}
		cur = next
	}

	if useCRLF {
		cur = strings.ReplaceAll(cur, "\n", "\r\n")
	}
	return cur, len(hunks), nil
}

func parsePatchText(raw string) ([]HunkSpec, error) {
	norm := strings.ReplaceAll(raw, "\r\n", "\n")

	// 1. SEARCH/REPLACE blocks. Models write the markers loosely (">>>>>>> updated", "======= new
	// code", "<<<<<<< search"), so a marker is a line that starts with seven of its character and
	// whatever follows on that line is ignored.
	lines := strings.Split(norm, "\n")
	// A unified diff's context lines start with a space, so a context line " =======" (an RST or
	// markdown underline) would read as a marker; when the text has @@ hunk headers only an
	// unindented "<<<<<<<" line counts as the start of SEARCH/REPLACE blocks.
	hasHunk := false
	for _, line := range lines {
		if strings.HasPrefix(line, "@@") {
			hasHunk = true
			break
		}
	}
	hasMarker := false
	for _, line := range lines {
		if hasHunk {
			hasMarker = strings.HasPrefix(line, "<<<<<<<")
		} else {
			hasMarker = markerKind(line) != 0
		}
		if hasMarker {
			break
		}
	}
	if hasMarker {
		return parseMarkerBlocks(lines)
	}

	// 2. Check for unified diff (@@ -start,count +start,count @@).
	if strings.Contains(norm, "@@") {
		return parseUnifiedDiffHunks(norm)
	}

	return nil, errors.New("fs_patch: unrecognized patch format; use " + patchFormHint + ", or unified diff @@ hunks")
}

// patchFormHint is the block form the parser expects, quoted in every marker error so the model
// can correct the call without guessing.
const patchFormHint = `"<<<<<<< SEARCH", old lines, "=======", new lines, ">>>>>>> REPLACE" (each marker alone on its own line; several blocks may follow one another)`

// markerKind returns '<', '=' or '>' when line is a conflict-marker line, and 0 otherwise.
func markerKind(line string) byte {
	line = strings.TrimLeft(line, " \t")
	for _, m := range []string{"<<<<<<<", "=======", ">>>>>>>"} {
		if strings.HasPrefix(line, m) {
			return m[0]
		}
	}
	return 0
}

func parseMarkerBlocks(lines []string) ([]HunkSpec, error) {
	const (
		outside = iota
		inSearch
		inReplace
	)
	state := outside
	var hunks []HunkSpec
	var search, replace []string
	for _, line := range lines {
		kind := markerKind(line)
		block := len(hunks) + 1
		switch state {
		case outside:
			switch kind {
			case '<':
				state, search, replace = inSearch, nil, nil
			case '=', '>':
				return nil, fmt.Errorf("fs_patch: a %q line appears outside a block (block %d has no \"<<<<<<< SEARCH\" line before it); expected form: %s", strings.TrimSpace(line), block, patchFormHint)
			}
		case inSearch:
			switch kind {
			case '=':
				state = inReplace
			case '>':
				return nil, fmt.Errorf("fs_patch: block %d is missing its \"=======\" line between the search and replace text; expected form: %s", block, patchFormHint)
			default:
				// A second "<<<<<<<" inside the search text is ordinary content.
				search = append(search, line)
			}
		case inReplace:
			switch kind {
			case '>':
				hunks = append(hunks, HunkSpec{Search: strings.Join(search, "\n"), Replace: strings.Join(replace, "\n")})
				state = outside
			case '<':
				return nil, fmt.Errorf("fs_patch: block %d is missing its \">>>>>>> REPLACE\" line before the next \"<<<<<<< SEARCH\"; expected form: %s", block, patchFormHint)
			default:
				replace = append(replace, line)
			}
		}
	}
	switch state {
	case inSearch:
		return nil, fmt.Errorf("fs_patch: block %d is missing its \"=======\" line and its \">>>>>>> REPLACE\" line; expected form: %s", len(hunks)+1, patchFormHint)
	case inReplace:
		return nil, fmt.Errorf("fs_patch: block %d is missing its closing \">>>>>>> REPLACE\" line; expected form: %s", len(hunks)+1, patchFormHint)
	}
	if len(hunks) == 0 {
		return nil, errors.New("fs_patch: no valid SEARCH/REPLACE blocks found; expected form: " + patchFormHint)
	}
	return hunks, nil
}

func parseUnifiedDiffHunks(norm string) ([]HunkSpec, error) {
	lines := strings.Split(norm, "\n")
	var hunks []HunkSpec
	var inHunk bool
	var oldLines, newLines []string

	flush := func() {
		if inHunk && (len(oldLines) > 0 || len(newLines) > 0) {
			hunks = append(hunks, HunkSpec{
				Search:  strings.Join(oldLines, "\n"),
				Replace: strings.Join(newLines, "\n"),
			})
		}
		oldLines = nil
		newLines = nil
		inHunk = false
	}

	for _, line := range lines {
		if strings.HasPrefix(line, "--- ") || strings.HasPrefix(line, "+++ ") || strings.HasPrefix(line, "diff --git ") || strings.HasPrefix(line, "index ") {
			continue
		}
		if strings.HasPrefix(line, "@@") {
			flush()
			inHunk = true
			continue
		}
		if !inHunk {
			continue
		}
		if strings.HasPrefix(line, `\ No newline at end of file`) {
			continue
		}
		if line == "" {
			// Empty context line in unified diff.
			oldLines = append(oldLines, "")
			newLines = append(newLines, "")
			continue
		}
		switch line[0] {
		case ' ':
			oldLines = append(oldLines, line[1:])
			newLines = append(newLines, line[1:])
		case '-':
			oldLines = append(oldLines, line[1:])
		case '+':
			newLines = append(newLines, line[1:])
		default:
			oldLines = append(oldLines, line)
			newLines = append(newLines, line)
		}
	}
	flush()
	// Trim trailing empty context noise that split("\n") adds at end of diff text.
	for i := range hunks {
		for strings.HasSuffix(hunks[i].Search, "\n") && strings.HasSuffix(hunks[i].Replace, "\n") {
			hunks[i].Search = strings.TrimSuffix(hunks[i].Search, "\n")
			hunks[i].Replace = strings.TrimSuffix(hunks[i].Replace, "\n")
		}
	}
	if len(hunks) == 0 {
		return nil, errors.New("fs_patch: unified diff contained 0 applicable @@ hunks")
	}
	return hunks, nil
}

func applySingleHunk(content string, h HunkSpec, hunkNum int) (string, error) {
	search := strings.ReplaceAll(h.Search, "\r\n", "\n")
	replace := strings.ReplaceAll(h.Replace, "\r\n", "\n")
	if search == "" {
		return "", fmt.Errorf("fs_patch hunk #%d: empty search block", hunkNum)
	}

	// Tier 1: Exact substring match.
	count := strings.Count(content, search)
	if count == 1 || (count > 1 && h.ReplaceAll) {
		if h.ReplaceAll {
			return strings.ReplaceAll(content, search, replace), nil
		}
		return strings.Replace(content, search, replace, 1), nil
	}
	if count > 1 && !h.ReplaceAll {
		return "", fmt.Errorf("fs_patch hunk #%d: search block matched %d locations (include more surrounding context lines or set replace_all=true)", hunkNum, count)
	}

	// Tier 2: Line-by-line right-trimmed whitespace match.
	if patched, ok, n := matchByLineTransform(content, search, replace, func(s string) string {
		return strings.TrimRight(s, " \t")
	}); ok {
		if n > 1 && !h.ReplaceAll {
			return "", fmt.Errorf("fs_patch hunk #%d: search block matched %d locations when trailing whitespace is ignored (include more surrounding context lines or set replace_all=true)", hunkNum, n)
		}
		return patched, nil
	}

	// Tier 3: Indentation-insensitive fuzzy line match (strips both leading & trailing horizontal whitespace).
	if patched, ok, n := matchByLineTransform(content, search, replace, func(s string) string {
		return strings.TrimSpace(s)
	}); ok {
		if n > 1 && !h.ReplaceAll {
			return "", fmt.Errorf("fs_patch hunk #%d: search block matched %d locations when indentation is ignored (include more surrounding context lines or set replace_all=true)", hunkNum, n)
		}
		return patched, nil
	}

	preview := search
	if len(preview) > 120 {
		preview = preview[:117] + "..."
	}
	return "", fmt.Errorf("fs_patch hunk #%d failed to match target file (search=%s); nothing was written.%s", hunkNum, strconv.Quote(preview), nearestLines(content, search))
}

// nearestLines shows the lines of content that look most like the search text, with line
// numbers, so the model can fix the SEARCH block without reading the file again. It anchors on
// the search line that resembles some file line best and shows the file region that would
// line up with the whole block.
func nearestLines(content, search string) string {
	cLines := strings.Split(content, "\n")
	sLines := strings.Split(search, "\n")
	bestScore, bestC, bestS := 0.0, -1, 0
	for j, sl := range sLines {
		st := lineTokens(sl)
		if len(st) == 0 {
			continue
		}
		for i, cl := range cLines {
			if score := tokenOverlap(st, lineTokens(cl)); score > bestScore {
				bestScore, bestC, bestS = score, i, j
			}
		}
	}
	if bestC < 0 || bestScore < 0.5 {
		return " No line of the file resembles the search text; use fs_read to see the current content."
	}
	const window = 8
	first := max(bestC-bestS, 0)
	last := min(first+min(len(sLines), window), len(cLines))
	var sb strings.Builder
	fmt.Fprintf(&sb, " Closest lines in the file (lines %d-%d; the search text must match them exactly apart from indentation):", first+1, last)
	for i := first; i < last; i++ {
		// A minified or generated line would otherwise cost the whole error message.
		line := cLines[i]
		if len(line) > 200 {
			line = line[:200] + "..."
		}
		fmt.Fprintf(&sb, "\nL%d: %s", i+1, line)
	}
	return sb.String()
}

func lineTokens(s string) map[string]bool {
	toks := map[string]bool{}
	for _, t := range strings.FieldsFunc(s, func(r rune) bool {
		return !(unicode.IsLetter(r) || unicode.IsDigit(r) || r == '_')
	}) {
		toks[t] = true
	}
	return toks
}

// tokenOverlap is the Jaccard similarity of two token sets.
func tokenOverlap(a, b map[string]bool) float64 {
	if len(a) == 0 || len(b) == 0 {
		return 0
	}
	shared := 0
	for t := range a {
		if b[t] {
			shared++
		}
	}
	return float64(shared) / float64(len(a)+len(b)-shared)
}

// matchByLineTransform replaces the first run of lines equal to search under normFn and reports
// how many such runs the content has.
func matchByLineTransform(content, search, replace string, normFn func(string) string) (string, bool, int) {
	cLines := strings.Split(content, "\n")
	sLines := strings.Split(search, "\n")
	if len(sLines) == 0 || len(sLines) > len(cLines) {
		return "", false, 0
	}

	var matchIndices []int
	for i := 0; i+len(sLines) <= len(cLines); i++ {
		matched := true
		for j := 0; j < len(sLines); j++ {
			if normFn(cLines[i+j]) != normFn(sLines[j]) {
				matched = false
				break
			}
		}
		if matched {
			matchIndices = append(matchIndices, i)
		}
	}
	if len(matchIndices) == 0 {
		return "", false, 0
	}

	firstIdx := matchIndices[0]
	rLines := strings.Split(replace, "\n")

	// Preserve leading indentation offset if Tier-3 indentation shift occurred on the first non-empty line.
	indentPrefix := ""
	for j := 0; j < len(sLines); j++ {
		if strings.TrimSpace(sLines[j]) != "" && strings.TrimSpace(cLines[firstIdx+j]) != "" {
			cIndent := leadingWhitespace(cLines[firstIdx+j])
			sIndent := leadingWhitespace(sLines[j])
			if len(cIndent) > len(sIndent) && strings.HasPrefix(cIndent, sIndent) {
				indentPrefix = cIndent[len(sIndent):]
			}
			break
		}
	}
	if indentPrefix != "" {
		for j := range rLines {
			if strings.TrimSpace(rLines[j]) != "" {
				rLines[j] = indentPrefix + rLines[j]
			}
		}
	}

	var outLines []string
	outLines = append(outLines, cLines[:firstIdx]...)
	outLines = append(outLines, rLines...)
	outLines = append(outLines, cLines[firstIdx+len(sLines):]...)
	return strings.Join(outLines, "\n"), true, len(matchIndices)
}

func leadingWhitespace(s string) string {
	for i, r := range s {
		if r != ' ' && r != '\t' {
			return s[:i]
		}
	}
	return s
}
