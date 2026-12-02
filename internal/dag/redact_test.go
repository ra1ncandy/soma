package dag

import (
	"strings"
	"testing"
)

func TestRedactSecrets(t *testing.T) {
	in := strings.Join([]string{
		"OPENAI_API_KEY=sk-proj-abcdefghijklmnopqrstuvwxyz0123",
		"token ghp_abcdefghijklmnopqrstuvwxyz0123456789",
		"aws AKIAIOSFODNN7EXAMPLE",
		"Authorization: Bearer abcdefghijklmnopqrstuvwxyz.0123456789",
		`{"password": "hunter2hunter2"}`,
		"-----BEGIN OPENSSH PRIVATE KEY-----\nAAAAB3NzaC1yc2E\n-----END OPENSSH PRIVATE KEY-----",
		"ordinary text: tests passed in 0.42s, commit 9f86d081884c7d659a2feaa0",
	}, "\n")
	out := string(RedactSecrets([]byte(in)))
	for _, leak := range []string{"sk-proj-abc", "ghp_abc", "AKIAIOSFODNN7EXAMPLE", "abcdefghijklmnopqrstuvwxyz.0123456789", "hunter2hunter2", "AAAAB3NzaC1yc2E"} {
		if strings.Contains(out, leak) {
			t.Errorf("secret %q not redacted:\n%s", leak, out)
		}
	}
	if !strings.Contains(out, "tests passed in 0.42s, commit 9f86d081884c7d659a2feaa0") {
		t.Errorf("ordinary text was changed:\n%s", out)
	}
	if !strings.Contains(out, "OPENAI_API_KEY=[REDACTED]") {
		t.Errorf("assignment form not masked as expected:\n%s", out)
	}
}

// Ordinary program output that merely mentions a secret-ish word must reach the model unchanged;
// real assignments must still be masked.
func TestRedactSecretsAssignmentPrecision(t *testing.T) {
	redact := []string{
		"API_KEY=sk-abcdefghijklmnopqrstuvwxyz",
		"OPENAI_API_KEY=Xk29fjQ81mZpL03vB",
		`{"password": "hunter2hunter2"}`,
		"password: hunter2hunter2",
		"token: ghp_abcdefghijklmnopqrstuvwxyz0123456789",
		"AWS_SECRET_ACCESS_KEY=wJalrXUtnFEMI/K7MDENG/bPxRfiCYEXAMPLEKEY",
		"Authorization: Bearer abcdefghijklmnopqrstuvwxyz.0123456789",
		"client_secret = 'a8Fk2Lq9ZxP4mW7c'",
		"export DB_PASSWORD=Tr0ub4dor3xyz",
		"x-api-key: 4f9c2a7e81b3d605",
		"db.password=Tr0ub4dor3xyz",
		"--password=Zq81mLk39xPw",
		"SLACK_TOKEN=xoxb-1234567890-abcdefghij",
	}
	keep := []string{
		"docs/data.secret: differs",
		"missing: cache/x.key: no such file",
		"x.key: 12 bytes",
		"password.txt: 12 lines",
		"key: value",
		"secret: differs",
		"password: required",
		"password: ********",
		"--- a/config/secret.yaml",
		"+++ b/internal/auth/password_hash.go",
		"diff --git a/token.go b/token.go",
		"token: /var/run/secrets/token",
		"secret: ${SECRET_FROM_ENV}",
		"password: changeit",
		"api_key: http://example.com/docs",
		"token_count: 1234567890",
		"mypassword: abcdefgh1234",
		"secret=data.secret.bak",
		"token: see the documentation below",
		"secret: cache/x.key",
	}
	for _, in := range redact {
		out := string(RedactSecrets([]byte(in)))
		if !strings.Contains(out, "[REDACTED]") {
			t.Errorf("should redact, left unchanged: %q", in)
		}
	}
	for _, in := range keep {
		if out := string(RedactSecrets([]byte(in))); out != in {
			t.Errorf("should keep, got %q for %q", out, in)
		}
	}
}
