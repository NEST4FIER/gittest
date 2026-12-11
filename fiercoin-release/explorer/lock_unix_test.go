//go:build linux || darwin || freebsd || netbsd || openbsd || dragonfly

package main

import (
	"io"
	"os"
	"path/filepath"
	"strings"
	"syscall"
	"testing"
)

// The operator may run -wrap-register as root, without `sudo -u fiercoin`. The pending file it writes,
// and the lock file it makes, must still belong to the explorer's user: otherwise the explorer can't
// read them any more, and wraps stop.
func TestRootLeavesThePendingFileToItsOwner(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("only root can give a file to another user")
	}
	owner := func(path string) (uint32, uint32) {
		t.Helper()
		var st syscall.Stat_t
		if err := syscall.Stat(path, &st); err != nil {
			t.Fatal(err)
		}
		return st.Uid, st.Gid
	}
	dir := t.TempDir()
	if err := os.Chown(dir, 65534, 65534); err != nil { // the explorer's folder
		t.Fatal(err)
	}
	path := filepath.Join(dir, "wrap-pending.json")
	register := func(tx string) {
		t.Helper()
		if code := wrapRegisterByHand(path, testContract, []string{tx, victimEVM}, io.Discard); code != 0 {
			t.Fatalf("-wrap-register as root: exit %d", code)
		}
	}

	register(strings.Repeat("ab", 32)) // no pending file or lock file yet: root makes both
	for _, p := range []string{path, path + ".lock"} {
		if uid, gid := owner(p); uid != 65534 || gid != 65534 {
			t.Errorf("%s belongs to %d:%d, not to the folder's owner", filepath.Base(p), uid, gid)
		}
	}
	if err := os.Chown(path, 4242, 4243); err != nil { // a file of someone else's in the folder
		t.Fatal(err)
	}
	register(strings.Repeat("cd", 32))
	if uid, gid := owner(path); uid != 4242 || gid != 4243 {
		t.Errorf("the pending file now belongs to %d:%d, not 4242:4243", uid, gid)
	}
	if m := readPendingFile(t, path); len(m) != 2 {
		t.Fatalf("pending file = %v", m)
	}
}
