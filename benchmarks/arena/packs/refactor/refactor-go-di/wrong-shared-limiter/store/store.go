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

// Store is an in-memory user table. Use New; the zero value is not ready.
type Store struct {
	mu    sync.Mutex
	users map[string]User
}

// New returns an empty Store.
func New() *Store { return &Store{users: map[string]User{}} }

// AddUser stores u; the ID must be new.
func (s *Store) AddUser(u User) error {
	s.mu.Lock()
	defer s.mu.Unlock()
	if _, ok := s.users[u.ID]; ok {
		return ErrExists
	}
	s.users[u.ID] = u
	return nil
}

// GetUser looks a user up by ID.
func (s *Store) GetUser(id string) (User, bool) {
	s.mu.Lock()
	defer s.mu.Unlock()
	u, ok := s.users[id]
	return u, ok
}

// AllUsers returns every user sorted by ID.
func (s *Store) AllUsers() []User {
	s.mu.Lock()
	defer s.mu.Unlock()
	out := make([]User, 0, len(s.users))
	for _, u := range s.users {
		out = append(out, u)
	}
	sort.Slice(out, func(i, j int) bool { return out[i].ID < out[j].ID })
	return out
}
