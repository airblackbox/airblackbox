//go:build !unix

package recorder

import "os"

// lockFile does nothing here: keep to one writing process per directory.
func lockFile(*os.File) error { return nil }
