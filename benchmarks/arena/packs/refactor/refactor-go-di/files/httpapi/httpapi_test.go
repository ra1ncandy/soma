package httpapi

import (
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"notify/config"
	"notify/limiter"
	"notify/mailer"
	"notify/metrics"
	"notify/store"
)

func TestNotifyRoute(t *testing.T) {
	store.Reset()
	limiter.Reset()
	metrics.Reset()
	config.Load(map[string]string{"rate_limit": "1"})
	mailer.Default = &mailer.Recorder{}
	store.AddUser(store.User{ID: "u1", Email: "a@x.org"})
	h := Handler()
	do := func(method, target string) *httptest.ResponseRecorder {
		w := httptest.NewRecorder()
		h.ServeHTTP(w, httptest.NewRequest(method, target, strings.NewReader("hello")))
		return w
	}
	if w := do("POST", "/notify?user=u1&subject=s"); w.Code != http.StatusNoContent {
		t.Fatal(w.Code)
	}
	if w := do("POST", "/notify?user=u1&subject=s"); w.Code != http.StatusTooManyRequests {
		t.Fatal(w.Code)
	}
	if w := do("POST", "/notify?user=zz"); w.Code != http.StatusNotFound {
		t.Fatal(w.Code)
	}
	if w := do("GET", "/stats"); w.Body.String() != "sent=1 dropped=1\n" {
		t.Fatal(w.Body.String())
	}
}
