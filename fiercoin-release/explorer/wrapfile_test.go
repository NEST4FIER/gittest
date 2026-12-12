package main

import (
	"bytes"
	"encoding/json"
	"errors"
	"fmt"
	"os"
	"os/exec"
	"path/filepath"
	"runtime"
	"strings"
	"sync"
	"testing"
	"time"
)

// Addresses with a valid EIP-55 checksum, worked out with an independent Keccak (pycryptodome).
const (
	victimEVM   = "0xa1B2c3d4E5f60718293a4B5C6d7E8F9012345678"
	attackerEVM = "0xfEdcBA9876543210FedCBa9876543210fEdCBa98"
)

func readPendingFile(t *testing.T, path string) map[string]string {
	t.Helper()
	b, err := os.ReadFile(path)
	if err != nil {
		t.Fatal(err)
	}
	m := map[string]string{}
	if err := json.Unmarshal(b, &m); err != nil {
		t.Fatalf("the pending file is not a JSON object of strings: %v\n%s", err, b)
	}
	return m
}

func TestPendingAddWritesTheBridgesFile(t *testing.T) {
	dir := t.TempDir()
	path := filepath.Join(dir, "wrap-pending.json")
	tx := strings.Repeat("ab", 32)
	if _, err := pendingAdd(path, tx, victimEVM); err != nil {
		t.Fatal(err)
	}
	if m := readPendingFile(t, path); len(m) != 1 || m[tx] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
	if runtime.GOOS != "windows" {
		if st, _ := os.Stat(path); st.Mode().Perm() != 0o600 {
			t.Fatalf("pending file mode %v, want 0600", st.Mode().Perm())
		}
	}
	// The temporary file was renamed into place: nothing else is left behind but the lock file.
	entries, _ := os.ReadDir(dir)
	for _, e := range entries {
		if e.Name() != "wrap-pending.json" && e.Name() != "wrap-pending.json.lock" {
			t.Errorf("left behind: %s", e.Name())
		}
	}
}

// Entries the operator added by hand stay exactly as they are.
func TestPendingAddKeepsWhatIsThere(t *testing.T) {
	path := filepath.Join(t.TempDir(), "wrap-pending.json")
	manualTx, otherTx := strings.Repeat("BB", 32), strings.Repeat("cc", 32)
	os.WriteFile(path, []byte(`{"`+manualTx+`": "0xde709f2102306220921060314715629080e2fb77",
  "`+otherTx+`":"0x27b1fdb04752bbc536007a920d24acb045561c26"}`), 0o644)
	tx := strings.Repeat("ab", 32)
	if _, err := pendingAdd(path, tx, victimEVM); err != nil {
		t.Fatal(err)
	}
	m := readPendingFile(t, path)
	want := map[string]string{
		manualTx: "0xde709f2102306220921060314715629080e2fb77",
		otherTx:  "0x27b1fdb04752bbc536007a920d24acb045561c26",
		tx:       victimEVM,
	}
	if fmt.Sprint(m) != fmt.Sprint(want) {
		t.Fatalf("pending file = %v\nwant %v", m, want)
	}
	if runtime.GOOS != "windows" {
		if st, _ := os.Stat(path); st.Mode().Perm() != 0o600 {
			t.Fatalf("pending file mode %v, want 0600", st.Mode().Perm())
		}
	}
}

// First registration wins: a txid already in the file is never given another address, whatever
// the case of its letters (the bridge reads txids in small letters).
func TestPendingAddNeverOverwrites(t *testing.T) {
	path := filepath.Join(t.TempDir(), "wrap-pending.json")
	tx, manualTx := strings.Repeat("ab", 32), strings.Repeat("CD", 32)
	os.WriteFile(path, []byte(`{"`+manualTx+`": "0xde709f2102306220921060314715629080e2fb77"}`), 0o600)
	if _, err := pendingAdd(path, tx, victimEVM); err != nil {
		t.Fatal(err)
	}
	before, _ := os.ReadFile(path)
	for _, c := range []struct{ tx, owner string }{
		{tx, victimEVM}, // the same address again is refused too: nothing is written twice
		{strings.ToLower(manualTx), "0xde709f2102306220921060314715629080e2fb77"},
	} {
		owner, err := pendingAdd(path, c.tx, attackerEVM)
		if !errors.Is(err, errAlreadyRegistered) || owner != c.owner {
			t.Errorf("second registration of %s: owner %q, err %v; want %s and errAlreadyRegistered", c.tx[:8], owner, err, c.owner)
		}
	}
	if owner, err := pendingAdd(path, tx, victimEVM); !errors.Is(err, errAlreadyRegistered) || owner != victimEVM {
		t.Errorf("same txid, same address: owner %q, err %v", owner, err)
	}
	if after, _ := os.ReadFile(path); !bytes.Equal(before, after) {
		t.Fatalf("the file changed:\n%s\n->\n%s", before, after)
	}
	owners, err := readOwners(path) // by txid in small letters, as the bridge reads them
	if err != nil || len(owners) != 2 || owners[tx] != victimEVM || owners[strings.ToLower(manualTx)] != "0xde709f2102306220921060314715629080e2fb77" {
		t.Fatalf("readOwners = %v, %v", owners, err)
	}
}

// A pending file the explorer can't read is left alone, never replaced by one with only the new entry.
// That includes a file with a deposit twice, in small and in capital letters: which of its lines the
// bridge goes by depends on their order, which a rewrite could change.
func TestPendingAddRefusesABrokenFile(t *testing.T) {
	twice := `{"` + strings.Repeat("AB", 32) + `": "` + victimEVM + `", "` + strings.Repeat("ab", 32) + `": "` + attackerEVM + `"}`
	for _, content := range []string{`{"aa": "0x1",`, `["not", "an", "object"]`, `{"aa": 5}`, twice} {
		path := filepath.Join(t.TempDir(), "wrap-pending.json")
		os.WriteFile(path, []byte(content), 0o600)
		if _, err := pendingAdd(path, strings.Repeat("ab", 32), victimEVM); err == nil || errors.Is(err, errAlreadyRegistered) {
			t.Errorf("%s: err %v, want a read error", content, err)
		}
		if _, err := pendingAdd(path, strings.Repeat("cd", 32), victimEVM); err == nil || errors.Is(err, errAlreadyRegistered) {
			t.Errorf("%s: adding another deposit: err %v, want a read error", content, err)
		}
		if b, _ := os.ReadFile(path); string(b) != content {
			t.Errorf("%s: the file was changed to %s", content, b)
		}
	}
}

// Many registrations at once: none is lost, and one txid still gets exactly one address.
func TestPendingAddConcurrent(t *testing.T) {
	path := filepath.Join(t.TempDir(), "wrap-pending.json")
	var wg sync.WaitGroup
	for i := 0; i < 40; i++ {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			if _, err := pendingAdd(path, fmt.Sprintf("%064x", i), victimEVM); err != nil {
				t.Error(err)
			}
		}(i)
	}
	wg.Wait()
	if m := readPendingFile(t, path); len(m) != 40 {
		t.Fatalf("%d entries after 40 registrations", len(m))
	}

	same := strings.Repeat("ef", 32)
	addrs := []string{victimEVM, attackerEVM, "0xde709f2102306220921060314715629080e2fb77", "0x27b1fdb04752bbc536007a920d24acb045561c26"}
	var mu sync.Mutex
	var won []string
	for i := 0; i < 20; i++ {
		wg.Add(1)
		go func(a string) {
			defer wg.Done()
			_, err := pendingAdd(path, same, a)
			if err == nil {
				mu.Lock()
				won = append(won, a)
				mu.Unlock()
			} else if !errors.Is(err, errAlreadyRegistered) {
				t.Error(err)
			}
		}(addrs[i%len(addrs)])
	}
	wg.Wait()
	if m := readPendingFile(t, path); len(won) != 1 || m[same] != won[0] || len(m) != 41 {
		t.Fatalf("winners %v, file has %d entries, %s -> %s", won, len(m), same[:8], m[same])
	}
}

// The lock is a real file lock, so the operator (or a second explorer) can hold it too:
//
//	flock /path/to/wrap-pending.json.lock -c 'nano /path/to/wrap-pending.json'
func TestPendingAddWaitsForTheFileLock(t *testing.T) {
	if !fileLocking {
		t.Skip("no file locks on " + runtime.GOOS)
	}
	path := filepath.Join(t.TempDir(), "wrap-pending.json")
	unlock, err := lockFile(path + ".lock")
	if err != nil {
		t.Fatal(err)
	}
	done := make(chan error, 1)
	go func() {
		_, err := pendingAdd(path, strings.Repeat("ab", 32), victimEVM)
		done <- err
	}()
	select {
	case err := <-done:
		t.Fatalf("pendingAdd did not wait for the lock (err %v)", err)
	case <-time.After(200 * time.Millisecond):
	}
	unlock()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("pendingAdd still waiting after the lock was released")
	}
	if m := readPendingFile(t, path); len(m) != 1 {
		t.Fatalf("pending file = %v", m)
	}
}

// When the operator's flock (run as root) makes the lock file, the explorer can't open it for
// writing. Locking doesn't need that: pendingAdd must still take the lock, and still wait for it.
func TestPendingAddLocksALockFileItCannotWrite(t *testing.T) {
	if !fileLocking {
		t.Skip("no file locks on " + runtime.GOOS)
	}
	if os.Geteuid() == 0 {
		t.Skip("root can write any file: run this test as another user")
	}
	path := filepath.Join(t.TempDir(), "wrap-pending.json")
	if err := os.WriteFile(path+".lock", nil, 0o400); err != nil {
		t.Fatal(err)
	}
	unlock, err := lockFile(path + ".lock")
	if err != nil {
		t.Fatalf("a lock file the explorer can't write could not be locked: %v", err)
	}
	done := make(chan error, 1)
	go func() {
		_, err := pendingAdd(path, strings.Repeat("cd", 32), victimEVM)
		done <- err
	}()
	select {
	case err := <-done:
		t.Fatalf("pendingAdd did not wait for the lock (err %v)", err)
	case <-time.After(200 * time.Millisecond):
	}
	unlock()
	select {
	case err := <-done:
		if err != nil {
			t.Fatal(err)
		}
	case <-time.After(5 * time.Second):
		t.Fatal("pendingAdd still waiting after the lock was released")
	}
	if m := readPendingFile(t, path); len(m) != 1 {
		t.Fatalf("pending file = %v", m)
	}
}

// Someone holding the lock for long (an edit by hand left open) doesn't make the explorer hang: after
// lockWait, writing gives up with an error, and the explorer tries again later.
func TestPendingAddGivesUpWhenTheLockIsHeld(t *testing.T) {
	if !fileLocking {
		t.Skip("no file locks on " + runtime.GOOS)
	}
	defer func(d time.Duration) { lockWait = d }(lockWait)
	lockWait = 300 * time.Millisecond
	path := filepath.Join(t.TempDir(), "wrap-pending.json")
	unlock, err := lockFile(path + ".lock")
	if err != nil {
		t.Fatal(err)
	}
	defer unlock()
	start := time.Now()
	_, err = pendingAdd(path, strings.Repeat("ab", 32), victimEVM)
	if !errors.Is(err, errLockBusy) || time.Since(start) < lockWait || time.Since(start) > 3*time.Second {
		t.Fatalf("pendingAdd with the lock held: %v after %v", err, time.Since(start))
	}
	if _, err := os.Stat(path); !os.IsNotExist(err) {
		t.Fatal("the pending file was written without the lock")
	}
}

// The operator registers a deposit by hand with the explorer itself, which checks what was typed and
// never changes a registration:
//
//	fiercoin-explorer -wrap-register <txid> <0x address>
func TestWrapRegisterByHand(t *testing.T) {
	path := filepath.Join(t.TempDir(), "wrap-pending.json")
	tx := strings.Repeat("ab", 32)
	var out bytes.Buffer
	run := func(file string, args ...string) int {
		out.Reset()
		return wrapRegisterByHand(file, testContract, args, &out)
	}
	for _, bad := range [][]string{
		{},
		{tx},
		{tx, victimEVM, "extra"},
		{"xyz", victimEVM},
		{tx[:63], victimEVM},
		{tx, strings.ToLower(victimEVM)}, // no checksum: a typo could not be told
		{tx, "0xa1B2c3d4E5f60718293a4B5C6d7E8F9012345679"}, // a typo
		{victimEVM, tx},
		{tx, testContract}, // the WFIRC contract itself: tokens minted to it are stuck
	} {
		if code := run(path, bad...); code == 0 || out.Len() == 0 {
			t.Errorf("%q: exit %d, %q", bad, code, out.String())
		}
	}
	if code := run("", tx, victimEVM); code == 0 || !strings.Contains(out.String(), "PENDING_FILE") {
		t.Errorf("no PENDING_FILE: exit %d, %q", code, out.String())
	}
	if code := run("wrap-pending.json", tx, victimEVM); code == 0 {
		t.Errorf("a PENDING_FILE that isn't a full path: exit %d", code)
	}
	if _, err := os.Stat(path); !os.IsNotExist(err) {
		t.Fatal("a refused registration was written")
	}
	if code := run(path, strings.ToUpper(tx), victimEVM); code != 0 || !strings.Contains(out.String(), victimEVM) {
		t.Fatalf("exit %d, %q", code, out.String())
	}
	if code := run(path, tx, attackerEVM); code == 0 || !strings.Contains(out.String(), victimEVM) {
		t.Fatalf("a second registration: exit %d, %q", code, out.String())
	}
	if m := readPendingFile(t, path); len(m) != 1 || m[tx] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
	if runtime.GOOS != "windows" {
		if st, _ := os.Stat(path); st.Mode().Perm() != 0o600 {
			t.Fatalf("mode %v", st.Mode())
		}
	}
}

// A stopped deposit is minted after all once the operator registers it by hand: -wrap-register puts
// the address in place of a stop, which is anything the bridge doesn't take for an address ("stopped",
// an empty line, null). It never replaces an address: neither one the explorer wrote, nor one the
// bridge takes as it is (without 0x, in capital letters). The explorer itself never replaces a stop.
func TestWrapRegisterByHandReplacesAStop(t *testing.T) {
	path := filepath.Join(t.TempDir(), "wrap-pending.json")
	stopped, empty, null, addr, bare, upper := txid(1), txid(2), txid(3), txid(4), txid(5), txid(6)
	bareAddr, upperAddr := strings.ToLower(attackerEVM[2:]), "0X"+strings.ToUpper(attackerEVM[2:])
	os.WriteFile(path, []byte(fmt.Sprintf(`{"%s": "stopped", "%s": "", "%s": null, "%s": "%s", "%s": "%s", "%s": "%s"}`,
		stopped, empty, null, addr, attackerEVM, bare, bareAddr, upper, upperAddr)), 0o600)
	if owner, err := pendingAdd(path, stopped, victimEVM); !errors.Is(err, errAlreadyRegistered) || owner != "stopped" {
		t.Errorf("the explorer's own registration over a stop: %q, %v", owner, err)
	}
	var out bytes.Buffer
	for _, tx := range []string{stopped, empty, null} {
		out.Reset()
		if code := wrapRegisterByHand(path, testContract, []string{tx, victimEVM}, &out); code != 0 || !strings.Contains(out.String(), "in place of") {
			t.Errorf("-wrap-register over a stop (%s): exit %d\n%s", tx, code, &out)
		}
	}
	for _, tx := range []string{addr, bare, upper} {
		out.Reset()
		if code := wrapRegisterByHand(path, testContract, []string{tx, victimEVM}, &out); code != 1 || !strings.Contains(out.String(), "Not changed") {
			t.Errorf("-wrap-register over an address (%s): exit %d\n%s", tx, code, &out)
		}
	}
	want := map[string]string{stopped: victimEVM, empty: victimEVM, null: victimEVM, addr: attackerEVM, bare: bareAddr, upper: upperAddr}
	if m := readPendingFile(t, path); fmt.Sprint(m) != fmt.Sprint(want) {
		t.Fatalf("pending file = %v\nwant %v", m, want)
	}
}

// The command -wrap-register prints for root to run instead must survive a shell as it is: a path
// with a space, a user known only by number (sudo's "#uid", which a shell takes for a comment), a quote.
func TestShellQuote(t *testing.T) {
	for in, want := range map[string]string{
		"/var/lib/fiercoin-wrap/wrap-pending.json": "/var/lib/fiercoin-wrap/wrap-pending.json",
		"fiercoin":        "fiercoin",
		"/srv/my wraps/x": "'/srv/my wraps/x'",
		"#4242":           "'#4242'",
		"it's":            `'it'\''s'`,
		"$(reboot)":       "'$(reboot)'",
		"":                "''",
	} {
		if got := shellQuote(in); got != want {
			t.Errorf("shellQuote(%q) = %s, want %s", in, got, want)
		}
		if _, err := exec.LookPath("sh"); err != nil {
			continue // no shell here to try it on (Windows)
		}
		if out, err := exec.Command("sh", "-c", "printf %s "+shellQuote(in)).Output(); err != nil || string(out) != in {
			t.Errorf("sh gets %q back for %q (%v)", out, in, err)
		}
	}
}
