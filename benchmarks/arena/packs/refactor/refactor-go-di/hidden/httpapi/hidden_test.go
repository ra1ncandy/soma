package httpapi_test

import (
	"errors"
	"net/http"
	"net/http/httptest"
	"strings"
	"testing"

	"notify/config"
	"notify/httpapi"
	"notify/mailer"
	"notify/service"
	"notify/store"
)

func newHandler(t *testing.T, rec *mailer.Recorder, limit string) (http.Handler, *service.Service) {
	t.Helper()
	cfg, _ := config.Load(map[string]string{"rate_limit": limit})
	st := store.New()
	st.AddUser(store.User{ID: "u1", Email: "a@x.org", Digest: true})
	svc, err := service.New(service.Deps{Config: cfg, Store: st, Mailer: rec})
	if err != nil {
		t.Fatal(err)
	}
	return httpapi.New(svc), svc
}

func do(h http.Handler, method, target string) *httptest.ResponseRecorder {
	w := httptest.NewRecorder()
	h.ServeHTTP(w, httptest.NewRequest(method, target, strings.NewReader("hello")))
	return w
}

func TestRoutes(t *testing.T) {
	rec := &mailer.Recorder{}
	h, _ := newHandler(t, rec, "2")
	if w := do(h, "POST", "/notify?user=u1&subject=s"); w.Code != 204 {
		t.Fatal(w.Code)
	}
	if w := do(h, "GET", "/notify?user=u1"); w.Code != 405 {
		t.Fatal(w.Code)
	}
	if w := do(h, "POST", "/notify?user=zz"); w.Code != 404 || !strings.Contains(w.Body.String(), "no such user") {
		t.Fatal(w.Code, w.Body.String())
	}
	do(h, "POST", "/notify?user=u1")
	if w := do(h, "POST", "/notify?user=u1"); w.Code != 429 {
		t.Fatal(w.Code)
	}
	if w := do(h, "GET", "/stats"); w.Code != 200 || w.Body.String() != "sent=2 dropped=1\n" {
		t.Fatal(w.Code, w.Body.String())
	}
	if w := do(h, "POST", "/digest"); w.Code != 200 || w.Body.String() != "sent=1\n" {
		t.Fatal(w.Code, w.Body.String())
	}
	if w := do(h, "GET", "/digest"); w.Code != 405 {
		t.Fatal(w.Code)
	}
	if m := rec.Messages(); len(m) != 3 || m[0].Body != "hello\n-- sent at "+m[0].Body[len("hello\n-- sent at "):] {
		t.Fatalf("%+v", m)
	}
	rec.Fail = errors.New("down")
	if w := do(h, "POST", "/digest"); w.Code != 502 {
		t.Fatal(w.Code)
	}
}

func TestHandlersAreIndependentAndLeaveTheDefaultMuxAlone(t *testing.T) {
	h1, _ := newHandler(t, &mailer.Recorder{}, "1")
	h2, _ := newHandler(t, &mailer.Recorder{}, "1")
	do(h1, "POST", "/notify?user=u1")
	if w := do(h2, "POST", "/notify?user=u1"); w.Code != 204 {
		t.Fatalf("second handler shares state: %d", w.Code)
	}
	if w := do(h1, "GET", "/stats"); w.Body.String() != "sent=1 dropped=0\n" {
		t.Fatal(w.Body.String())
	}
	for _, path := range []string{"/notify", "/stats", "/digest"} {
		_, pattern := http.DefaultServeMux.Handler(httptest.NewRequest("GET", path, nil))
		if pattern != "" {
			t.Fatalf("%s registered on http.DefaultServeMux", path)
		}
	}
}
