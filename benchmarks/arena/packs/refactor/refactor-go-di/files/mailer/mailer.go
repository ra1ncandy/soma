// Package mailer sends messages. The only transport here is an in-memory recorder.
package mailer

import (
	"sync"

	"notify/config"
)

// Message is one outgoing email.
type Message struct {
	From, To, Subject, Body string
}

// Sender delivers a message.
type Sender interface {
	Send(msg Message) error
}

// Recorder is a Sender that remembers what it was asked to send. Fail, when set, is returned
// instead of recording.
type Recorder struct {
	mu   sync.Mutex
	sent []Message
	Fail error
}

func (r *Recorder) Send(msg Message) error {
	r.mu.Lock()
	defer r.mu.Unlock()
	if r.Fail != nil {
		return r.Fail
	}
	r.sent = append(r.sent, msg)
	return nil
}

// Messages returns a copy of everything sent so far.
func (r *Recorder) Messages() []Message {
	r.mu.Lock()
	defer r.mu.Unlock()
	return append([]Message(nil), r.sent...)
}

// Default is the sender used by the package-level Send.
var Default Sender = &Recorder{}

// Send delivers a message from the configured address through Default.
func Send(to, subject, body string) error {
	return Default.Send(Message{From: config.Get().From, To: to, Subject: subject, Body: body})
}
