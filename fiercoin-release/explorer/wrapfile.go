package main

// wrapfile.go: the bridge's pending file (PENDING_FILE), {"<firc txid>": "0x<evm address>"}.
//
// The bridge mints a deposit only once it is in this file, to the address given here, so the
// explorer only ever adds to it: a txid that is already there (whatever the case of its letters,
// added by the explorer or by hand) is never given another address. Every change is written to a
// temporary file in the same folder and renamed over the old one, so the bridge reads either the
// old file or the new one, never half of one. While it reads and writes, the explorer holds a lock
// on <PENDING_FILE>.lock, which the operator can hold too when editing by hand (as the user the
// explorer runs as, so the file stays readable to it):
//
//	sudo -u fiercoin flock /path/to/wrap-pending.json.lock -c 'nano /path/to/wrap-pending.json'

import (
	"encoding/json"
	"errors"
	"fmt"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"sync"
)

var errAlreadyRegistered = errors.New("already registered")

var pendingMu sync.Mutex // one writer at a time in this process; the file lock covers other processes

// pendingAdd adds txid -> evm to the pending file, unless the txid is in it already: then it changes
// nothing and returns the address the txid is registered to, with errAlreadyRegistered.
func pendingAdd(path, txid, evm string) (string, error) {
	pendingMu.Lock()
	defer pendingMu.Unlock()
	unlock, err := lockFile(path + ".lock")
	if err != nil {
		return "", fmt.Errorf("could not lock %s.lock: %w", path, err)
	}
	defer unlock()
	m, err := readPending(path)
	if err != nil {
		return "", err
	}
	if owner, ok := pendingOwner(m, txid); ok {
		return owner, errAlreadyRegistered
	}
	m[strings.ToLower(txid)] = evm
	data, err := json.MarshalIndent(m, "", "  ")
	if err != nil {
		return "", err
	}
	return "", writeFileAtomic(path, append(data, '\n'), 0o600)
}

// pendingGet returns the address a txid is registered to in the pending file, or "".
func pendingGet(path, txid string) (string, error) {
	m, err := readPending(path)
	if err != nil {
		return "", err
	}
	owner, _ := pendingOwner(m, txid)
	return owner, nil
}

// readPending reads the pending file. A missing file is an empty one; anything but a JSON object of
// strings is an error, so a file the explorer doesn't understand is never replaced.
func readPending(path string) (map[string]string, error) {
	b, err := os.ReadFile(path)
	if errors.Is(err, fs.ErrNotExist) {
		return map[string]string{}, nil
	}
	if err != nil {
		return nil, err
	}
	var m map[string]string
	if err := json.Unmarshal(b, &m); err != nil || m == nil {
		return nil, fmt.Errorf("%s is not a JSON object of txid -> address (%v); fix it by hand", path, err)
	}
	return m, nil
}

func pendingOwner(m map[string]string, txid string) (string, bool) {
	for k, v := range m {
		if strings.EqualFold(k, txid) {
			return v, true
		}
	}
	return "", false
}

// writeFileAtomic replaces path with data: a temporary file in the same folder, flushed to disk,
// then renamed over path.
func writeFileAtomic(path string, data []byte, perm os.FileMode) error {
	dir := filepath.Dir(path)
	f, err := os.CreateTemp(dir, "."+filepath.Base(path)+".*.tmp")
	if err != nil {
		return err
	}
	tmp := f.Name()
	defer os.Remove(tmp) // nothing to remove once it has been renamed
	if _, err = f.Write(data); err == nil {
		err = f.Chmod(perm)
	}
	if err == nil {
		err = f.Sync()
	}
	if cerr := f.Close(); err == nil {
		err = cerr
	}
	if err != nil {
		return err
	}
	if err := os.Rename(tmp, path); err != nil {
		return err
	}
	if d, err := os.Open(dir); err == nil { // so the rename itself survives a power cut
		d.Sync()
		d.Close()
	}
	return nil
}

// pendingUsable checks, before a deposit is asked for, that it can be registered once it is paid:
// the file's folder takes new files (every write renames a new file over the old one), the lock can
// be taken, and the file, if there is one, can be read.
func pendingUsable(path string) error {
	f, err := os.CreateTemp(filepath.Dir(path), "."+filepath.Base(path)+".*.check")
	if err != nil {
		return err
	}
	f.Close()
	os.Remove(f.Name())
	pendingMu.Lock()
	defer pendingMu.Unlock()
	unlock, err := lockFile(path + ".lock")
	if err != nil {
		return err
	}
	defer unlock()
	_, err = readPending(path)
	return err
}
