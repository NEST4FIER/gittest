//go:build !(linux || darwin || freebsd || netbsd || openbsd || dragonfly)

package main

// fileLocking: no file lock on this system (the Explorer for Windows PCs, where the wrap bridge
// never runs). Writers in this process still wait for each other (pendingMu).
const fileLocking = false

func lockFile(path string) (func(), error) { return func() {}, nil }
