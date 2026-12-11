//go:build linux || darwin || freebsd || netbsd || openbsd || dragonfly

package main

import (
	"errors"
	"fmt"
	"os"
	"os/exec"
	"os/user"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
)

// The operator may run -wrap-register from a root shell. Root doesn't write in a folder that anyone
// else can change, such as the explorer's own: whoever runs as the explorer could have left a link
// there, and root would follow it to make a file anywhere (a file root left there, the explorer
// couldn't change either). It refuses, and gives the command to run instead.
func TestRootIsToldToRunWrapRegisterAsTheFolderOwner(t *testing.T) {
	if os.Geteuid() != 0 {
		t.Skip("needs root")
	}
	tx := strings.Repeat("ab", 32)
	register := func(path string) (int, string) {
		t.Helper()
		var out strings.Builder
		code := wrapRegisterByHand(path, testContract, []string{tx, victimEVM}, &out)
		return code, out.String()
	}
	nobody := "#65534"
	if u, err := user.LookupId("65534"); err == nil {
		nobody = u.Username
	}

	dir := t.TempDir()
	if err := os.Chown(dir, 65534, 65534); err != nil { // the explorer's folder
		t.Fatal(err)
	}
	path := filepath.Join(dir, "wrap-pending.json")
	elsewhere := filepath.Join(t.TempDir(), "made-by-root")
	if err := os.Symlink(elsewhere, path+".lock"); err != nil { // left there by the explorer's user
		t.Fatal(err)
	}
	code, out := register(path)
	if code != 2 {
		t.Fatalf("as root, in a folder of %s's: exit %d, want 2\n%s", nobody, code, out)
	}
	exe, err := os.Executable()
	if err != nil {
		t.Fatal(err)
	}
	want := "sudo -u " + shellQuote(nobody) + " env PENDING_FILE=" + shellQuote(path) +
		" WFIRC_CONTRACT_ADDRESS=" + testContract + " " + shellQuote(exe) + " -wrap-register " + tx + " " + victimEVM
	if !strings.Contains(out, want) {
		t.Errorf("it doesn't give the command to run instead,\n  %s\n%s", want, out)
	}
	for _, p := range []string{path, elsewhere} {
		if _, err := os.Lstat(p); !errors.Is(err, os.ErrNotExist) {
			t.Errorf("root made %s", p)
		}
	}

	// Root's folders, that others can add a file to, or a link. (Go's Chmod wants os.ModeSticky, not 0o1000.)
	for _, mode := range []os.FileMode{0o777 | os.ModeSticky, 0o770, 0o707} {
		open := t.TempDir()
		if err := os.Chmod(open, mode); err != nil {
			t.Fatal(err)
		}
		if fi, err := os.Stat(open); err != nil || fi.Mode()&(os.ModePerm|os.ModeSticky) != mode {
			t.Fatalf("%s: mode %v (%v), want %v", open, fi.Mode(), err, mode)
		}
		if code, out := register(filepath.Join(open, "wrap-pending.json")); code != 2 || !strings.Contains(out, "other users can write in "+open) {
			t.Errorf("as root, in a folder of mode %v: exit %d, want 2\n%s", mode, code, out)
		}
	}

	// Root's folder, in a folder of someone else's (who could put another folder in its place).
	above := t.TempDir()
	if err := os.Chown(above, 65534, 65534); err != nil {
		t.Fatal(err)
	}
	inner := filepath.Join(above, "wraps")
	if err := os.Mkdir(inner, 0o700); err != nil {
		t.Fatal(err)
	}
	if code, out := register(filepath.Join(inner, "wrap-pending.json")); code != 2 || !strings.Contains(out, above+" belongs to "+nobody) {
		t.Errorf("as root, in %s: exit %d, want 2, for %s\n%s", inner, code, above, out)
	}

	// A link on the way (even one of root's, to a folder of root's), or as the file: someone may change
	// where it leads, or have changed it since it was made. A path that isn't written plainly ("..",
	// "." or "//" in it) isn't followed either: ".." after a link leads elsewhere than it reads.
	own := t.TempDir()
	if err := os.Mkdir(filepath.Join(own, "sub"), 0o700); err != nil {
		t.Fatal(err)
	}
	linked := filepath.Join(t.TempDir(), "wraps")
	if err := os.Symlink(own, linked); err != nil {
		t.Fatal(err)
	}
	fileLink := filepath.Join(t.TempDir(), "wrap-pending.json")
	if err := os.Symlink(filepath.Join(own, "wrap-pending.json"), fileLink); err != nil {
		t.Fatal(err)
	}
	for path, why := range map[string]string{
		filepath.Join(linked, "wrap-pending.json"): linked + " is a link",
		filepath.Join(inner+"-link", "x.json"):     "", // made below: a link to a folder of someone else's
		fileLink:                                   fileLink + " is a link",
		own + "/./wrap-pending.json":               "isn't written plainly",
		own + "//wrap-pending.json":                "isn't written plainly",
		own + "/sub/../wrap-pending.json":          "isn't written plainly",
	} {
		if why == "" {
			if err := os.Symlink(inner, filepath.Dir(path)); err != nil {
				t.Fatal(err)
			}
			why = filepath.Dir(path) + " is a link"
		}
		if code, out := register(path); code != 2 || !strings.Contains(out, why) || !strings.Contains(out, "sudo -u <the explorer's user> env PENDING_FILE=") {
			t.Errorf("as root, with PENDING_FILE=%s: exit %d, want 2, as %s\n%s", path, code, why, out)
		}
	}
	for _, p := range []string{filepath.Join(own, "wrap-pending.json"), filepath.Join(inner, "wrap-pending.json")} {
		if _, err := os.Lstat(p); !errors.Is(err, os.ErrNotExist) {
			t.Errorf("root wrote %s", p)
		}
	}

	// A folder of a user with no name: sudo can't run anything as them (unless it is set up to), so the
	// command given runs it as their numbers.
	uid := 54321
	for ; uid < 54400; uid++ {
		if _, err := user.LookupId(strconv.Itoa(uid)); err != nil {
			break
		}
	}
	nameless := t.TempDir()
	if err := os.Chown(nameless, uid, uid+1); err != nil {
		t.Fatal(err)
	}
	code, out = register(filepath.Join(nameless, "wrap-pending.json"))
	prefix := fmt.Sprintf("setpriv --reuid=%d --regid=%d --clear-groups", uid, uid+1)
	if code != 2 || !strings.Contains(out, fmt.Sprintf("%s belongs to user #%d, who has no name here", nameless, uid)) ||
		!strings.Contains(out, prefix+" env PENDING_FILE="+shellQuote(filepath.Join(nameless, "wrap-pending.json"))) || strings.Contains(out, "sudo") {
		t.Errorf("as root, in a folder of user #%d: exit %d, want 2 and %s\n%s", uid, code, prefix, out)
	}
	if _, err := exec.LookPath("setpriv"); err == nil {
		if got, err := exec.Command("sh", "-c", prefix+" id -u").Output(); err != nil || strings.TrimSpace(string(got)) != strconv.Itoa(uid) {
			t.Errorf("%s id -u: %q, %v", prefix, got, err)
		}
	}

	// Only root can change the folder, or those above it (as in /tmp, others may only change what is
	// theirs there).
	if code, out := register(filepath.Join(own, "wrap-pending.json")); code != 0 {
		t.Fatalf("as root, in %s, a folder of root's own: exit %d, want 0\n%s", own, code, out)
	}
	if m := readPendingFile(t, filepath.Join(own, "wrap-pending.json")); m[tx] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
}
