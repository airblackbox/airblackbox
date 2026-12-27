//go:build unix

package recorder

import (
	"os"
	"syscall"
)

// lockFile waits for exclusive use of f. The lock ends when f is closed.
func lockFile(f *os.File) error {
	for {
		if err := syscall.Flock(int(f.Fd()), syscall.LOCK_EX); err != syscall.EINTR {
			return err
		}
	}
}
