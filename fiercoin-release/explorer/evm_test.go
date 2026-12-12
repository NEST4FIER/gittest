package main

import (
	"encoding/hex"
	"strings"
	"testing"
)

// Vectors from an independent Keccak-256 (pycryptodome). 135, 136 and 200 bytes cross the
// 136-byte block boundary, where padding mistakes show up.
func TestKeccak256Vectors(t *testing.T) {
	for _, c := range []struct{ in, want string }{
		{"", "c5d2460186f7233c927e7db2dcc703c0e500b653ca82273b7bfad8045d85a470"},
		{"abc", "4e03657aea45a94fc7d47ba826c8d667c0d1e6e33a64a036ec44f58fa12d6c45"},
		{strings.Repeat("c", 135), "c05b1ba4c8f046ae743faa70cbe7d4f3f75081d584c7f1bf675dd6e7cc1fc7e8"},
		{strings.Repeat("b", 136), "121b76d0b19f3c2c7632310b92c54cddd59d16a6b5aafe84696426f10e5733bf"},
		{strings.Repeat("a", 200), "96ea54061def936c4be90b518992fdc6f12f535068a256229aca54267b4d084d"},
	} {
		h := keccak256([]byte(c.in))
		if got := hex.EncodeToString(h[:]); got != c.want {
			t.Errorf("keccak256(%d bytes) = %s, want %s", len(c.in), got, c.want)
		}
	}
	// Function selectors everyone knows.
	for sig, want := range map[string]string{"totalSupply()": "18160ddd", "transfer(address,uint256)": "a9059cbb"} {
		h := keccak256([]byte(sig))
		if got := hex.EncodeToString(h[:4]); got != want {
			t.Errorf("selector of %s = %s, want %s", sig, got, want)
		}
	}
}

// EIP-55: an address is taken only exactly as its checksum writes it, so a typing mistake is caught.
func TestParseEVMAddress(t *testing.T) {
	good := []string{
		// the vectors in EIP-55 itself, including the ones whose checksum is all capitals or all small letters
		"0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
		"0xfB6916095ca1df60bB79Ce92cE3Ea74c37c5d359",
		"0xdbF03B407c01E7cD3CBea99509d93f8DDDC8C6FB",
		"0xD1220A0cf47c7B9Be7A2E6BA89F429762e7b9aDb",
		"0x52908400098527886E0F7030069857D2E4169EE7",
		"0x8617E340B3D01FA5F11F306F4090FD50E238070D",
		"0xde709f2102306220921060314715629080e2fb77",
		"0x27b1fdb04752bbc536007a920d24acb045561c26",
	}
	for _, a := range good {
		got, err := parseEVMAddress("  " + a + "\n")
		if err != nil || got != a {
			t.Errorf("parseEVMAddress(%s) = %q, %v; want it back unchanged", a, got, err)
		}
	}
	bad := map[string]string{
		"no checksum (all small letters)":   "0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed",
		"no checksum (all capitals)":        "0x5AAEB6053F3E94C9B9A09F33669435E7EF1BEAED",
		"one letter's case changed":         "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeD",
		"one character changed":             "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAee",
		"too short":                         "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeA",
		"too long":                          "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed00",
		"no 0x":                             "5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed",
		"not hex":                           "0x5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAeg",
		"a FierCoin address":                "firc1ql00f5dqvxenlrlelme62q3pglerff2yy3mncyp",
		"empty":                             "",
		"the zero address (a mint reverts)": "0x0000000000000000000000000000000000000000",
	}
	for why, a := range bad {
		if got, err := parseEVMAddress(a); err == nil {
			t.Errorf("%s: parseEVMAddress(%q) = %q, want an error", why, a, got)
		}
	}
}

func TestParseFIRC(t *testing.T) {
	for in, want := range map[string]int64{
		"1": 100000000, "12.5": 1250000000, "0.00000001": 1, " 3.14159265 ": 314159265,
		"84000000": 8400000000000000, "007.10": 710000000,
	} {
		if got, err := parseFIRC(in); err != nil || got != want {
			t.Errorf("parseFIRC(%q) = %d, %v; want %d", in, got, err, want)
		}
	}
	for _, in := range []string{"", "0", "0.00000000", "-1", "+1", "1e3", "1.", ".5", "1.000000001", "1,5", "abc", "84000000.00000001", "99999999999"} {
		if got, err := parseFIRC(in); err == nil {
			t.Errorf("parseFIRC(%q) = %d, want an error", in, got)
		}
	}
	for sats, want := range map[int64]string{1: "0.00000001", 100000000: "1.00000000", 1234731942: "12.34731942"} {
		if got := formatFIRC(sats); got != want {
			t.Errorf("formatFIRC(%d) = %s, want %s", sats, got, want)
		}
	}
}
