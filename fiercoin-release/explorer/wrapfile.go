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
	"os/user"
	"path/filepath"
	"regexp"
	"strconv"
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
// nothing and returns what the file has for the txid, with errAlreadyRegistered.
func pendingAdd(path, txid, evm string) (string, error) {
	old, _, err := pendingWrite(path, txid, evm, false)
	return old, err
}

// pendingWrite is pendingAdd, except that with replaceStop (the operator's -wrap-register) it also
// puts evm in place of a stop: a line for the txid that the bridge doesn't take for an address, such
// as "stopped". It never replaces an address. had says whether the file had a line for the txid,
// and old is what that line was.
func pendingWrite(path, txid, evm string, replaceStop bool) (old string, had bool, err error) {
	pendingMu.Lock()
	defer pendingMu.Unlock()
	unlock, err := lockFile(path + ".lock")
	if err != nil {
		return "", false, fmt.Errorf("could not lock %s.lock: %w", path, err)
	}
	defer unlock()
	m, err := readPending(path)
	if err != nil {
		return "", false, err
	}
	for k, v := range m {
		if strings.EqualFold(k, txid) {
			if !replaceStop || bridgeAddr(v) {
				return v, true, errAlreadyRegistered
			}
			old, had = v, true
			delete(m, k)
		}
	}
	m[strings.ToLower(txid)] = evm
	data, err := json.MarshalIndent(m, "", "  ")
	if err != nil {
		return "", false, err
	}
	return old, had, writeFileAtomic(path, append(data, '\n'), 0o600)
}

// readPending reads the pending file. A missing file is an empty one; anything but a JSON object of
// strings is an error, so a file the explorer doesn't understand is never replaced. So is one with a
// deposit twice, in small and in capital letters: the bridge reads txids in small letters, and goes
// by the last of the two, which a rewrite could change.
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
	seen := make(map[string]bool, len(m))
	for k := range m {
		if k = strings.ToLower(k); seen[k] {
			return nil, fmt.Errorf("%s has deposit %s twice (in small and in capital letters); fix it by hand", path, k)
		}
		seen[k] = true
	}
	return m, nil
}

// readOwners reads the pending file's lines by txid, in small letters (as the bridge reads them).
func readOwners(path string) (map[string]string, error) {
	m, err := readPending(path)
	if err != nil {
		return nil, err
	}
	owners := make(map[string]string, len(m))
	for k, v := range m {
		owners[strings.ToLower(k)] = v
	}
	return owners, nil
}

// reBridgeAddr is what the bridge takes for an address in the pending file (web3's is_address): 40
// hex digits, with or without 0x, in any case, with a checksum or not. It skips a deposit whose line
// is anything else, such as "stopped", an empty line or null: a stop.
var reBridgeAddr = regexp.MustCompile(`^(?i:(0x)?[0-9a-f]{40})$`)

// bridgeAddr: the bridge takes v, a pending file line, for an address, and mints to it.
func bridgeAddr(v string) bool { return reBridgeAddr.MatchString(v) }

// mintsTo: the bridge mints a deposit whose line is v to evm (0x and 40 hex digits).
func mintsTo(v, evm string) bool {
	return bridgeAddr(v) && len(evm) == 42 && strings.EqualFold(v[len(v)-40:], evm[2:])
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

// rootRefuses says why root doesn't write the pending file at path, or "" when it may: path is
// written plainly, with no link on the way, every folder on the way belongs to root, no one else can
// write in the file's folder, and in the folders above it others may at most change what is theirs
// (as in /tmp). Otherwise someone else could put a link on the way, or change where one leads, for
// root to follow and write wherever it leads; and ".." after a link leads elsewhere than it reads.
// uid and gid are the owner's of the folder, when why is that it isn't root's; -1 otherwise.
func rootRefuses(path string) (why string, uid, gid int, err error) {
	if filepath.Clean(path) != path {
		return path + " isn't written plainly (it has \".\", \"..\" or \"//\" in it)", -1, -1, nil
	}
	if fi, err := os.Lstat(path); err == nil && fi.Mode()&os.ModeSymlink != 0 {
		return path + " is a link", -1, -1, nil
	}
	for d, top := filepath.Dir(path), true; ; d, top = filepath.Dir(d), false {
		fi, err := os.Lstat(d)
		if err != nil {
			return "", -1, -1, err
		}
		mode := fi.Mode()
		u, g := fileOwner(fi)
		switch {
		case mode&os.ModeSymlink != 0:
			return d + " is a link", -1, -1, nil
		case u != 0:
			who := "user #" + strconv.Itoa(u) + ", who has no name here"
			if usr, err := user.LookupId(strconv.Itoa(u)); err == nil {
				who = usr.Username
			}
			return d + " belongs to " + who, u, g, nil
		case mode.Perm()&0o022 != 0 && (top || mode&os.ModeSticky == 0):
			return "other users can write in " + d, -1, -1, nil
		}
		if d == filepath.Dir(d) {
			return "", -1, -1, nil
		}
	}
}

// notAsRoot tells root why it doesn't write the pending file (rootRefuses), and gives the command to
// run instead: as the owner of the folder (uid, gid), or else as the user the explorer runs as.
func notAsRoot(why string, uid, gid int, pendingFile, contract, txid, evm string) string {
	as, run := "the user the explorer runs as", "sudo -u <the explorer's user>"
	if uid > 0 {
		if u, err := user.LookupId(strconv.Itoa(uid)); err == nil {
			as, run = u.Username, "sudo -u "+shellQuote(u.Username)
		} else { // sudo runs nothing as a user who has no name (unless it is set up to)
			as, run = "user #"+strconv.Itoa(uid), fmt.Sprintf("setpriv --reuid=%d --regid=%d --clear-groups", uid, gid)
		}
	}
	exe, err := os.Executable()
	if err != nil {
		exe = os.Args[0]
	}
	cmd := run + " env PENDING_FILE=" + shellQuote(pendingFile)
	if contract != "" {
		cmd += " WFIRC_CONTRACT_ADDRESS=" + shellQuote(contract)
	}
	cmd += " " + shellQuote(exe) + " -wrap-register " + txid + " " + evm
	return "Not registered: " + why + ". As root, this only writes a file it reaches plainly, through folders only root can change: otherwise someone else could put a link on the way, for root to follow. Run it as " + as + " instead:\n\n  " + cmd + "\n"
}

// shellQuote quotes s for a shell, if it needs it.
func shellQuote(s string) string {
	if s != "" && strings.Trim(s, "abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789_./:=@%+,-") == "" {
		return s
	}
	return "'" + strings.ReplaceAll(s, "'", `'\''`) + "'"
}

// wrapRegisterByHand is the operator's way to register a deposit the explorer couldn't, or one they
// stopped:
//
//	fiercoin-explorer -wrap-register <deposit txid> <0x BSC address>
//
// with PENDING_FILE (and WFIRC_CONTRACT_ADDRESS) set as for the explorer. It checks the txid and the
// address, which must have its checksum (as MetaMask and BscScan show it), so that a typo can't send
// the wFIERC to an address nobody has. It puts the address in place of a stop, but never changes a
// registration to an address. It returns the exit status.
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
	if os.Geteuid() == 0 {
		why, uid, gid, err := rootRefuses(pendingFile)
		if err != nil {
			fmt.Fprintf(out, "Not registered: %v\n", err)
			return 1
		}
		if why != "" {
			fmt.Fprint(out, notAsRoot(why, uid, gid, pendingFile, contract, txid, evm))
			return 2
		}
	}
	old, had, err := pendingWrite(pendingFile, txid, evm, true)
	switch {
	case errors.Is(err, errAlreadyRegistered):
		fmt.Fprintf(out, "Not changed: deposit %s is already registered, to %s. An address is never changed.\n", txid, old)
		return 1
	case err != nil:
		fmt.Fprintf(out, "Not registered: %v\n", err)
		return 1
	case had:
		fmt.Fprintf(out, "Registered: deposit %s is minted to %s once it has enough confirmations, in place of %q, the stop the pending file had for it.\n", txid, evm, old)
		return 0
	}
	fmt.Fprintf(out, "Registered: deposit %s is minted to %s once it has enough confirmations.\n", txid, evm)
	return 0
}
