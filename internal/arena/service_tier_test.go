package arena

import (
	"encoding/json"
	"testing"
)

func TestWithServiceTier(t *testing.T) {
	body := []byte(`{"model":"m","messages":[{"role":"user","content":"hi"}],"stream":true}`)
	if got := withServiceTier(body, ""); string(got) != string(body) {
		t.Fatalf("no tier configured: the body must be forwarded unchanged, got %s", got)
	}
	var obj map[string]any
	if err := json.Unmarshal(withServiceTier(body, "flex"), &obj); err != nil {
		t.Fatal(err)
	}
	if obj["service_tier"] != "flex" || obj["model"] != "m" || obj["stream"] != true || len(obj["messages"].([]any)) != 1 {
		t.Fatalf("tier not added or other fields lost: %v", obj)
	}
	// A contestant's own choice wins, and anything that is not a JSON object is left alone.
	own := []byte(`{"model":"m","service_tier":"priority"}`)
	if got := withServiceTier(own, "flex"); string(got) != string(own) {
		t.Fatalf("an existing service_tier was replaced: %s", got)
	}
	for _, odd := range []string{`[1,2]`, `not json`, ``} {
		if got := withServiceTier([]byte(odd), "flex"); string(got) != odd {
			t.Fatalf("%q was changed to %q", odd, got)
		}
	}
}
