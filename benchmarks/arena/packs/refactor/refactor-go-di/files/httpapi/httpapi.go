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

	"notify/metrics"
	"notify/service"
)

func init() {
	http.HandleFunc("/notify", handleNotify)
	http.HandleFunc("/stats", handleStats)
	http.HandleFunc("/digest", handleDigest)
}

// Handler returns the handler that serves the routes above.
func Handler() http.Handler { return http.DefaultServeMux }

func handleNotify(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "POST only", http.StatusMethodNotAllowed)
		return
	}
	body, _ := io.ReadAll(r.Body)
	err := service.Notify(r.URL.Query().Get("user"), r.URL.Query().Get("subject"), string(body))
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

func handleStats(w http.ResponseWriter, _ *http.Request) {
	s := metrics.Get()
	fmt.Fprintf(w, "sent=%d dropped=%d\n", s.Sent, s.Dropped)
}

func handleDigest(w http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(w, "POST only", http.StatusMethodNotAllowed)
		return
	}
	n, err := service.Digest()
	if err != nil {
		http.Error(w, err.Error(), http.StatusBadGateway)
		return
	}
	fmt.Fprintf(w, "sent=%d\n", n)
}
