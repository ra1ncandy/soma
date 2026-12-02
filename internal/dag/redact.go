package dag

import (
	"context"
	"regexp"
	"strings"
)

// Secret redaction for tool output. Credentials that appear in command output, files or web
// pages (a printed .env, a CI log, an error echoing an Authorization header) would otherwise be
// stored in @pages, indexed for session search, shown in every UI and exported in trajectories.
// They are masked before the observation is recorded anywhere.

var secretPatterns = []*regexp.Regexp{
	regexp.MustCompile(`-----BEGIN (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----[\s\S]*?-----END (?:RSA |EC |OPENSSH |DSA |PGP )?PRIVATE KEY(?: BLOCK)?-----`),
	regexp.MustCompile(`\bsk-(?:ant-|proj-|or-v1-)?[A-Za-z0-9_\-]{20,}`),                      // OpenAI / Anthropic / OpenRouter
	regexp.MustCompile(`\b(?:ghp|gho|ghu|ghs|ghr)_[A-Za-z0-9]{30,}\b`),                        // GitHub tokens
	regexp.MustCompile(`\bgithub_pat_[A-Za-z0-9_]{40,}\b`),                                    // GitHub fine-grained
	regexp.MustCompile(`\b(?:AKIA|ASIA)[A-Z0-9]{16}\b`),                                       // AWS access key id
	regexp.MustCompile(`\bxox[abprs]-[A-Za-z0-9-]{10,}\b`),                                    // Slack
	regexp.MustCompile(`\bAIza[0-9A-Za-z_\-]{35}\b`),                                          // Google API key
	regexp.MustCompile(`\bglpat-[A-Za-z0-9_\-]{20,}\b`),                                       // GitLab
	regexp.MustCompile(`\bhf_[A-Za-z0-9]{30,}\b`),                                             // Hugging Face
	regexp.MustCompile(`\b\d{8,10}:[A-Za-z0-9_\-]{35}\b`),                                     // Telegram bot token
	regexp.MustCompile(`(?i)\b(?:authorization:\s*)?bearer\s+[A-Za-z0-9._~+/=\-]{20,}`),       // bearer tokens
	regexp.MustCompile(`eyJ[A-Za-z0-9_\-]{10,}\.eyJ[A-Za-z0-9_\-]{10,}\.[A-Za-z0-9_\-]{10,}`), // JWTs
}

// Assignment of a secret-looking name to a value: API_KEY=..., "password": "...". The regexp only
// finds candidates; secretAssignmentMatch decides, because "docs/data.secret: differs" or
// "password.txt: 12 lines" is ordinary program output that must reach the model unchanged.
// Groups: 1 the identifier before the name (AWS_, docs/data.), 2 the name, 3 name-to-value text
// up to the value, 4 the separator character, 5 the value.
var secretAssignment = regexp.MustCompile(`(?i)([A-Za-z0-9_.\-/]*?)(secret[_-]?access[_-]?key|api[_-]?key|secret[_-]?key|client[_-]?secret|private[_-]?key|access[_-]?token|auth[_-]?token|password|passwd|secret|token)(["']?\s*([:=])\s*["']?)([^\s"',;]{8,})`)

var (
	fileExtensionValue = regexp.MustCompile(`^[\w-]+\.[A-Za-z]{1,5}$`)
	pathExtensionValue = regexp.MustCompile(`\.[A-Za-z0-9]{1,5}$`)
)

// looksLikeCredential reports whether a value has the shape of a generated secret rather than a
// word, a path, a variable reference or a file name.
func looksLikeCredential(v string) bool {
	v = strings.TrimRight(v, "=") // base64 padding
	if len(v) < 8 || strings.ContainsAny(v, ":=") || strings.Contains(v, "[REDACTED]") {
		return false
	}
	switch v[0] {
	case '/', '~', '.', '$', '<', '{', '(', '%':
		return false
	}
	if strings.HasPrefix(v, "http") && strings.Contains(v, "//") {
		return false
	}
	if fileExtensionValue.MatchString(v) {
		return false
	}
	if strings.Contains(v, "/") && pathExtensionValue.MatchString(v) {
		return false
	}
	var lower, upper, digit, other bool
	for _, r := range v {
		switch {
		case r >= 'a' && r <= 'z':
			lower = true
		case r >= 'A' && r <= 'Z':
			upper = true
		case r >= '0' && r <= '9':
			digit = true
		default:
			other = true
		}
	}
	// A single character class is an ordinary word or a mask such as ********.
	classes := 0
	for _, c := range []bool{lower, upper, digit, other} {
		if c {
			classes++
		}
	}
	return classes >= 2 && (digit || (lower && upper))
}

// secretAssignmentMatch decides whether one candidate is a real credential assignment. prefix is
// the identifier text before the name, sep the ':' or '=' that joins name and value.
func secretAssignmentMatch(prefix, sep, value string) bool {
	// The name must be a whole word: OPENAI_API_KEY and x-api-key qualify, "mypassword" does not.
	if prefix != "" && !strings.HasSuffix(prefix, "_") && !strings.HasSuffix(prefix, "-") && !strings.HasSuffix(prefix, ".") {
		return false
	}
	// A '/' in the identifier makes it a path; a '.' makes it a file extension ("data.secret:"),
	// except in the properties form "db.password=value", which is a real assignment.
	if strings.Contains(prefix, "/") || (strings.Contains(prefix, ".") && sep != "=") {
		return false
	}
	return looksLikeCredential(value)
}

// RedactSecrets masks credentials in b. It never changes text that does not look like a secret.
func RedactSecrets(b []byte) []byte {
	out := b
	for _, re := range secretPatterns {
		out = re.ReplaceAll(out, []byte("[REDACTED]"))
	}
	idx := secretAssignment.FindAllSubmatchIndex(out, -1)
	if len(idx) == 0 {
		return out
	}
	var buf []byte
	last := 0
	for _, m := range idx {
		prefix := string(out[m[2]:m[3]])
		sep := string(out[m[8]:m[9]])
		value := string(out[m[10]:m[11]])
		if !secretAssignmentMatch(prefix, sep, value) {
			continue
		}
		buf = append(buf, out[last:m[10]]...)
		buf = append(buf, "[REDACTED]"...)
		last = m[11]
	}
	if last == 0 {
		return out
	}
	return append(buf, out[last:]...)
}

// redactedTools produce output that is not a faithful copy of a workspace file. File reads are
// deliberately excluded: masking them would let the model write "[REDACTED]" back over a real
// credential when it rewrites a config file.
var redactedTools = map[string]bool{
	"exec": true, "bg_exec": true, "bg_poll": true, "bg_kill": true, "execute_code": true,
	"web_search": true, "web_extract": true, "mcp_call": true, "broker_call": true,
	"browser_task": true, "desktop_task": true, "delegate_task": true,
}

// execTool runs a tool and redacts secrets from its output before anything records it.
func (e *Executor) execTool(ctx context.Context, call ToolCall) (ToolOutput, error) {
	out, err := e.Tools.Execute(ctx, call)
	if len(out.Content) > 0 && redactedTools[call.Name] {
		out.Content = RedactSecrets(out.Content)
	}
	return out, err
}
