// Command notify serves the notification API on :8080 with two demo users.
package main

import (
	"log"
	"net/http"

	"notify/config"
	"notify/httpapi"
	"notify/store"
)

func main() {
	if err := config.Load(map[string]string{"rate_limit": "5"}); err != nil {
		log.Fatal(err)
	}
	store.AddUser(store.User{ID: "u1", Email: "ann@example.com", Digest: true})
	store.AddUser(store.User{ID: "u2", Email: "bob@example.com"})
	log.Fatal(http.ListenAndServe(":8080", httpapi.Handler()))
}
