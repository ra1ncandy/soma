// Package clock is the one place the program asks what time it is.
package clock

import "time"

// Now returns the current time. Tests replace it.
var Now = time.Now
