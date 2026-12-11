//go:build linux || darwin || freebsd || netbsd || openbsd || dragonfly

package main

import (
	"errors"
	"os"
	"path/filepath"
	"syscall"
	"time"
)

// fileLocking: lockFile really locks, against other processes too.
const fileLocking = true

// lockFile takes an exclusive flock on path (created if missing) and returns its release. It waits up
// to lockWait for someone else's lock to go, then gives up with errLockBusy. The file may belong to
// another user (a flock run as root can create it). A lock doesn't need write access, so a file
// that can't be opened for writing is opened read-only. One this makes as root goes to the folder's
// owner, the explorer's user (keepOwner).
func lockFile(path string) (func(), error) {
	_, err := os.Stat(path)
	made := errors.Is(err, os.ErrNotExist)
	f, err := os.OpenFile(path, os.O_RDWR|os.O_CREATE, 0o600)
	if errors.Is(err, os.ErrPermission) {
		f, err = os.Open(path)
	}
	if err == nil && made {
		err = keepOwner(f, filepath.Dir(path)) // a new lock file, made by root: the folder's owner gets it
	}
	if err != nil {
		if f != nil {
			f.Close()
		}
		return nil, err
	}
	deadline := time.Now().Add(lockWait)
	for {
		err = syscall.Flock(int(f.Fd()), syscall.LOCK_EX|syscall.LOCK_NB)
		if err != syscall.EWOULDBLOCK && err != syscall.EINTR {
			break
		}
		if time.Now().After(deadline) {
			err = errLockBusy
			break
		}
		time.Sleep(25 * time.Millisecond)
	}
	if err != nil {
		f.Close()
		return nil, err
	}
	return func() {
		syscall.Flock(int(f.Fd()), syscall.LOCK_UN)
		f.Close()
	}, nil
}

// keepOwner gives f, a new file that is to be path, to whoever owns path, or path's folder when there
// is no path yet. It only does something for root: the operator running -wrap-register from a root
// shell would otherwise leave a file the explorer (its own user) can't read.
func keepOwner(f *os.File, path string) error {
	if os.Geteuid() != 0 {
		return nil
	}
	var st syscall.Stat_t
	err := syscall.Stat(path, &st)
	if errors.Is(err, os.ErrNotExist) {
		err = syscall.Stat(filepath.Dir(path), &st)
	}
	if err != nil {
		return err
	}
	return f.Chown(int(st.Uid), int(st.Gid))
}
