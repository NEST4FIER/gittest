//go:build !(linux || darwin || freebsd || netbsd || openbsd || dragonfly)

package main

import "os"

// fileLocking: no file lock on this system (the Explorer for Windows PCs, where the wrap bridge
// never runs). Writers in this process still wait for each other (pendingMu).
const fileLocking = false

func lockFile(path string) (func(), error) { return func() {}, nil }

// fileOwner: there are no file owners to check here (nor a root: os.Geteuid is -1).
func fileOwner(fi os.FileInfo) (uid, gid int) { return -1, -1 }
