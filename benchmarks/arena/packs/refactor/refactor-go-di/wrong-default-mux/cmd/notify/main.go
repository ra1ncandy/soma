// Command notify serves the notification API on :8080 with two demo users.
package main

import (
	"log"
	"net/http"

	"notify/config"
	"notify/httpapi"
	"notify/mailer"
	"notify/service"
	"notify/store"
)

func main() {
	cfg, err := config.Load(map[string]string{"rate_limit": "5"})
	if err != nil {
		log.Fatal(err)
	}
	st := store.New()
	st.AddUser(store.User{ID: "u1", Email: "ann@example.com", Digest: true})
	st.AddUser(store.User{ID: "u2", Email: "bob@example.com"})
	svc, err := service.New(service.Deps{Config: cfg, Store: st, Mailer: &mailer.Recorder{}})
	if err != nil {
		log.Fatal(err)
	}
	log.Fatal(http.ListenAndServe(":8080", httpapi.New(svc)))
}
