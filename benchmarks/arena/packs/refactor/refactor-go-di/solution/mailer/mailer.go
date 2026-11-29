// Package mailer sends messages. The only transport here is an in-memory recorder.
package mailer

import "sync"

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
