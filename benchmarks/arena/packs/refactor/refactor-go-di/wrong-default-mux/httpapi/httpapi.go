// Package httpapi exposes the service over HTTP.
//
//	POST /notify?user=ID&subject=S   body = message text   -> 204, 404 unknown user, 429 rate limited
//	GET  /stats                                           -> "sent=N dropped=M\n"
//	POST /digest                                          -> "sent=N\n"
package httpapi

import (
	"errors"
	"fmt"
	"io"
	"net/http"

	"notify/service"
)

// New returns a handler serving the routes above for svc. Each call builds its own mux.
func New(svc *service.Service) http.Handler {
	mux := http.DefaultServeMux
	mux.HandleFunc("/notify", func(w http.ResponseWriter, r *http.Request) { handleNotify(svc, w, r) })
	mux.HandleFunc("/stats", func(w http.ResponseWriter, r *http.Request) { handleStats(svc, w, r) })
	mux.HandleFunc("/digest", func(w http.ResponseWriter, r *http.Request) { handleDigest(svc, w, r) })
	return mux
}

func handleNotify(svc *service.Service, w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "POST only", http.StatusMethodNotAllowed)
		return
	}
	body, _ := io.ReadAll(r.Body)
	err := svc.Notify(r.URL.Query().Get("user"), r.URL.Query().Get("subject"), string(body))
	switch {
	case err == nil:
		w.WriteHeader(http.StatusNoContent)
	case errors.Is(err, service.ErrNoUser):
		http.Error(w, err.Error(), http.StatusNotFound)
	case errors.Is(err, service.ErrRateLimited):
		http.Error(w, err.Error(), http.StatusTooManyRequests)
	default:
		http.Error(w, err.Error(), http.StatusBadGateway)
	}
}

func handleStats(svc *service.Service, w http.ResponseWriter, _ *http.Request) {
	s := svc.Stats()
	fmt.Fprintf(w, "sent=%d dropped=%d\n", s.Sent, s.Dropped)
}

func handleDigest(svc *service.Service, w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "POST only", http.StatusMethodNotAllowed)
		return
	}
	n, err := svc.Digest()
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadGateway)
		return
	}
	fmt.Fprintf(w, "sent=%d\n", n)
}
