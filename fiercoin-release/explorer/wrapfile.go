package main

// wrapfile.go: the bridge's pending file (PENDING_FILE), {"<firc txid>": "0x<evm address>"}.
//
// The bridge mints a deposit only once it is in this file, to the address given here, so the
// explorer only ever adds to it: a txid that is already there (whatever the case of its letters,
// added by the explorer or by hand) is never given another address. Every change is written to a
// temporary file in the same folder and renamed over the old one, so the bridge reads either the
// old file or the new one, never half of one. While it reads and writes, the explorer holds a lock
// on <PENDING_FILE>.lock; anyone else who writes the file should take it too. The operator
// registers a deposit by hand with the explorer itself, which takes the lock and checks what was
// typed (wrapRegisterByHand):
//
//	sudo -u fiercoin env PENDING_FILE=/path/to/wrap-pending.json fiercoin-explorer -wrap-register <txid> <0x address>

import (
	"encoding/json"
	"errors"
	"fmt"
	"io"
	"io/fs"
	"os"
	"path/filepath"
	"strings"
	"sync"
	"time"
)

var errAlreadyRegistered = errors.New("already registered")

// errLockBusy: someone else held the lock for longer than lockWait. Requests and registrations
// give up instead of hanging, and the explorer registers the payment by itself later.
var errLockBusy = errors.New("someone else holds the lock (an edit by hand?)")

var lockWait = 5 * time.Second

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
// then renamed over path. The file keeps its owner (see keepOwner).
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
		err = keepOwner(f, path)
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

// wrapRegisterByHand is the operator's way to register a deposit the explorer couldn't:
//
//	fiercoin-explorer -wrap-register <deposit txid> <0x BSC address>
//
// with PENDING_FILE (and WFIRC_CONTRACT_ADDRESS) set as for the explorer. It checks the txid and the
// address, which must have its checksum (as MetaMask and BscScan show it), so that a typo can't send
// the wFIERC to an address nobody has; it never changes a registration. It returns the exit status.
func wrapRegisterByHand(pendingFile, contract string, args []string, out io.Writer) int {
	if len(args) != 2 {
		fmt.Fprintln(out, "Usage: fiercoin-explorer -wrap-register <deposit txid> <0x BSC address>  (with PENDING_FILE set, as for the explorer)")
		return 2
	}
	if pendingFile == "" || !filepath.IsAbs(pendingFile) {
		fmt.Fprintln(out, "Set PENDING_FILE to the full path of the bridge's pending file, as for the explorer.")
		return 2
	}
	txid := strings.ToLower(strings.TrimSpace(args[0]))
	if !reHex64.MatchString(txid) {
		fmt.Fprintf(out, "%q isn't a FierCoin transaction ID: it has 64 letters and digits (0-9 and a-f).\n", args[0])
		return 2
	}
	evm, err := parseEVMAddress(args[1])
	if err != nil {
		fmt.Fprintf(out, "%q: %v\n", args[1], err)
		return 2
	}
	if contract != "" && strings.EqualFold(evm, contract) {
		fmt.Fprintln(out, "That is the wFIERC contract's own address: wFIERC minted to it can't be moved. Give the depositor's wallet address.")
		return 2
	}
	owner, err := pendingAdd(pendingFile, txid, evm)
	switch {
	case errors.Is(err, errAlreadyRegistered):
		fmt.Fprintf(out, "Not changed: deposit %s is already registered, to %s. A registration is never changed.\n", txid, owner)
		return 1
	case err != nil:
		fmt.Fprintf(out, "Not registered: %v\n", err)
		return 1
	}
	fmt.Fprintf(out, "Registered: deposit %s is minted to %s once it has enough confirmations.\n", txid, evm)
	return 0
}
