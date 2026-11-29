// Package config parses settings into a Config value that is passed to whoever needs it.
package config

import (
	"fmt"
	"strconv"
	"time"
)

// Config is the effective configuration.
type Config struct {
	RateLimit int           // notifications per user per window
	Window    time.Duration // length of the rate-limit window
	From      string        // sender address
	DigestMax int           // users per digest run
}

// Defaults returns the configuration used when nothing is set.
func Defaults() Config {
	return Config{RateLimit: 3, Window: time.Minute, From: "noreply@example.com", DigestMax: 5}
}

// Load parses the keys rate_limit, window (a Go duration), from and digest_max from kv, starting
// from Defaults. Unknown keys are ignored. On error the zero Config is returned.
func Load(kv map[string]string) (Config, error) {
	c := Defaults()
	if v, ok := kv["rate_limit"]; ok {
		n, err := strconv.Atoi(v)
		if err != nil || n < 1 {
			return Config{}, fmt.Errorf("config: bad rate_limit %q", v)
		}
		c.RateLimit = n
	}
	if v, ok := kv["window"]; ok {
		d, err := time.ParseDuration(v)
		if err != nil || d <= 0 {
			return Config{}, fmt.Errorf("config: bad window %q", v)
		}
		c.Window = d
	}
	if v, ok := kv["from"]; ok {
		c.From = v
	}
	if v, ok := kv["digest_max"]; ok {
		n, err := strconv.Atoi(v)
		if err != nil || n < 1 {
			return Config{}, fmt.Errorf("config: bad digest_max %q", v)
		}
		c.DigestMax = n
	}
	return c, nil
}
