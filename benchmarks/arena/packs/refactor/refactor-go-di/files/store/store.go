// Package store keeps users in memory.
package store

import (
	"errors"
	"sort"
	"sync"
)

// User is a notification recipient.
type User struct {
	ID     string
	Email  string
	Digest bool // wants the periodic digest
}

// ErrExists is returned when adding a user whose ID is taken.
var ErrExists = errors.New("store: user exists")

var (
	mu    sync.Mutex
	users = map[string]User{}
)

// AddUser stores u; the ID must be new.
func AddUser(u User) error {
	mu.Lock()
	defer mu.Unlock()
	if _, ok := users[u.ID]; ok {
		return ErrExists
	}
	users[u.ID] = u
	return nil
}

// GetUser looks a user up by ID.
func GetUser(id string) (User, bool) {
	mu.Lock()
	defer mu.Unlock()
	u, ok := users[id]
	return u, ok
}

// AllUsers returns every user sorted by ID.
func AllUsers() []User {
	mu.Lock()
	defer mu.Unlock()
	out := make([]User, 0, len(users))
	for _, u := range users {
		out = append(out, u)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out
}

// Reset forgets every user (tests).
func Reset() {
	mu.Lock()
	defer mu.Unlock()
	users = map[string]User{}
}
