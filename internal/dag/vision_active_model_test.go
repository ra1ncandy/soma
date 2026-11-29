package dag

import (
	"bytes"
	"context"
	"encoding/base64"
	"errors"
	"image"
	"image/png"
	"io"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"

	"github.com/ra1ncandy/soma/internal/compiler"
	"github.com/ra1ncandy/soma/internal/store"
	"github.com/ra1ncandy/soma/internal/vmem"
)

func testPNG(t *testing.T, w, h int) []byte {
	t.Helper()
	var buf bytes.Buffer
	if err := png.Encode(&buf, image.NewRGBA(image.Rect(0, 0, w, h))); err != nil {
		t.Fatal(err)
	}
	return buf.Bytes()
}

// With no dedicated vision endpoint, vision_analyze shows the image to the model the branch runs
// on. Before, it returned only the file's format and size, so on a model that reads images soma
// could not check its own visual output.
func TestVisionAnalyzeUsesTheRunsOwnModel(t *testing.T) {
	t.Setenv("SOMA_VISION_URL", "")
	t.Setenv("SOMA_REASONING_EFFORT", "")
	pngBytes := testPNG(t, 32, 16)
	var got map[string]any
	fail := false
	srv := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		got = anthropicRequestBody(r)
		if fail {
			w.WriteHeader(http.StatusBadRequest)
			_, _ = io.WriteString(w, `{"type":"error","error":{"type":"invalid_request_error","message":"Could not process image"}}`)
			return
		}
		w.Header().Set("Content-Type", "application/json")
		_, _ = io.WriteString(w, `{"type":"message","stop_reason":"end_turn","content":[{"type":"thinking","thinking":"","signature":"s"},{"type":"text","text":"A blank 32x16 canvas."}]}`)
	}))
	defer srv.Close()

	ctx := context.Background()
	st, err := store.Open(filepath.Join(t.TempDir(), ".soma"))
	if err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() { _ = st.Close() })
	setupAccount(t, st, "acc_vis") // model-test
	tools := NewUnsandboxedToolRunner(vmem.NewManager(st))
	ex := NewExecutor(st, fastAnthropicProvider(srv.URL), tools, compiler.WorkerProfile())
	ws := t.TempDir()
	if err := os.WriteFile(filepath.Join(ws, "shot.png"), pngBytes, 0o644); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(ws, "scan.tiff"), []byte("II*\x00not really a tiff"), 0o644); err != nil {
		t.Fatal(err)
	}
	runID, brID, err := ex.StartRun(ctx, RunRequest{WorkspacePath: ws, GoalSpec: "x", AccountIDs: []string{"acc_vis"}})
	if err != nil {
		t.Fatal(err)
	}
	look := func(path string) string {
		t.Helper()
		out, err := tools.Execute(ctx, ToolCall{RunID: runID, BranchID: brID, Name: "vision_analyze", WorkspaceDir: ws,
			ArgsJSON: `{"image_path":"` + path + `","prompt":"What is in this image?"}`})
		if err != nil {
			t.Fatalf("vision_analyze %s: %v", path, err)
		}
		if out.TrustTier != "untrusted_external" {
			t.Fatalf("image content must stay untrusted, got %q", out.TrustTier)
		}
		return string(out.Content)
	}

	text := look("shot.png")
	if !strings.Contains(text, "dimensions=32x16") || !strings.Contains(text, "analysis:\nA blank 32x16 canvas.") {
		t.Fatalf("want the model's description after the file facts, got:\n%s", text)
	}
	if got["model"] != "model-test" || got["tools"] != nil || got["system"] != nil {
		t.Fatalf("the image goes to the branch's model in a bare request: model=%v tools=%v system=%v", got["model"], got["tools"], got["system"])
	}
	content := got["messages"].([]any)[0].(map[string]any)["content"].([]any)
	src := content[0].(map[string]any)["source"].(map[string]any)
	if src["media_type"] != "image/png" || src["data"] != base64.StdEncoding.EncodeToString(pngBytes) {
		t.Fatalf("image block wrong: %v", content[0])
	}
	if content[1].(map[string]any)["text"] != "What is in this image?" {
		t.Fatalf("prompt block wrong: %v", content[1])
	}

	// When nobody could look at the picture, the result must say so in as many words.
	got = nil
	if text = look("scan.tiff"); got != nil || !strings.Contains(text, "only the file's format and size could be read") {
		t.Fatalf("a format the model cannot read must not be sent, and the result must say so (sent=%v):\n%s", got != nil, text)
	}
	fail = true
	if text = look("shot.png"); !strings.Contains(text, "NOT looked at") || !strings.Contains(text, "Could not process image") || strings.Contains(text, "analysis:") {
		t.Fatalf("a failed look must be reported as such:\n%s", text)
	}
}

// A provider that cannot be shown images, an oversized image and a dedicated endpoint all keep
// their own paths.
func TestVisionAnalyzeFallbacks(t *testing.T) {
	t.Setenv("SOMA_VISION_URL", "")
	ws := t.TempDir()
	if err := os.WriteFile(filepath.Join(ws, "a.png"), testPNG(t, 4, 4), 0o644); err != nil {
		t.Fatal(err)
	}
	big := append(testPNG(t, 4, 4), make([]byte, maxInlineImageBytes)...)
	if err := os.WriteFile(filepath.Join(ws, "big.png"), big, 0o644); err != nil {
		t.Fatal(err)
	}
	called := 0
	describe := func(context.Context, string, []byte, string) (string, error) {
		called++
		return "", errors.New("the configured provider cannot be shown images")
	}
	run := func(path string, d DescribeImageFunc) string {
		t.Helper()
		out, err := executeVisionAnalyze(context.Background(), nil, "", "", "", ws, path, "", d)
		if err != nil {
			t.Fatal(err)
		}
		return string(out.Content)
	}
	if text := run("a.png", nil); !strings.Contains(text, "local structural image inspection complete") {
		t.Fatalf("without a describer the old result stands:\n%s", text)
	}
	if text := run("a.png", describe); called != 1 || !strings.Contains(text, "NOT looked at (the configured provider cannot be shown images)") {
		t.Fatalf("called=%d\n%s", called, text)
	}
	if text := run("big.png", describe); called != 1 || !strings.Contains(text, "larger than 3 MB") {
		t.Fatalf("an oversized image must not be sent (called=%d):\n%s", called, text)
	}
}
