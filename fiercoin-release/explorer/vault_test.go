package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"net/http/httptest"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

// The same vault the web wallet's test checks (mesh-gateway/wallet-browser.test.js), worked out
// separately in Python: unlock time 1830000000, the secp256k1 generator point as the key.
const (
	testVaultScript = "048095136db175210279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798ac"
	testVaultAddr   = "firc1qmrd798cc8t76qt9z57ef69g7hucjecssrpe9r2u96388h9jlsg9sgxpn8d"
	testVaultPub    = "0279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798"
)

func TestSegwitAddressVectors(t *testing.T) {
	// BIP173's own examples.
	g, _ := hex.DecodeString("210279be667ef9dcbbac55a06295ce870b07029bfcdb2dce28d959f2815b16f81798ac")
	h := sha256.Sum256(g)
	if got := segwitAddress("bc", h[:]); got != "bc1qrp33g0q5c5txsp9arysrx4k6zdkfs4nce4xj0gdcccefvpysxf3qccfmv3" {
		t.Fatalf("p2wsh: %s", got)
	}
	k, _ := hex.DecodeString("751e76e8199196d454941c45d1b3a323f1433bd6")
	if got := segwitAddress("bc", k); got != "bc1qw508d6qejxtdg4y5r3zarvary0c5xw7kv8f3t4" {
		t.Fatalf("p2wpkh: %s", got)
	}
	s, _ := hex.DecodeString(testVaultScript)
	if got := vaultAddress("firc", s); got != testVaultAddr {
		t.Fatalf("vault: %s", got)
	}
	if got := vaultAddress("rfirc", s); got != "rfirc1qmrd798cc8t76qt9z57ef69g7hucjecssrpe9r2u96388h9jlsg9sktqzs9" {
		t.Fatalf("regtest vault: %s", got)
	}
}

func TestParseVault(t *testing.T) {
	good, _ := hex.DecodeString(testVaultScript)
	lock, pub, err := parseVault(good)
	if err != nil || lock != 1830000000 || hex.EncodeToString(pub) != testVaultPub {
		t.Fatalf("good: %d %x %v", lock, pub, err)
	}
	key := strings.TrimPrefix(testVaultPub, "02")
	five := "050000008000b17521" + testVaultPub + "ac" // 2^31: needs 5 bytes, the last one 00
	if l, _, err := parseVault(mustHex(five)); err != nil || l != 0x80000000 {
		t.Fatalf("5-byte lock: %d %v", l, err)
	}
	bad := map[string]string{
		"empty":                  "",
		"block number, not date": "03a08601b17521" + testVaultPub + "ac",
		"negative":               "048095138db17521" + testVaultPub + "ac",
		"longer than needed":     "058095136d00b17521" + testVaultPub + "ac",
		"other opcode":           "048095136db27521" + testVaultPub + "ac",
		"no DROP":                "048095136db17621" + testVaultPub + "ac",
		"uncompressed key":       "048095136db1752104" + key + "ac",
		"CHECKSIGVERIFY":         "048095136db17521" + testVaultPub + "ad",
		"extra byte":             testVaultScript + "51",
		"short":                  "048095136db17521" + testVaultPub,
	}
	for name, h := range bad {
		if _, _, err := parseVault(mustHex(h)); err == nil {
			t.Errorf("%s: accepted", name)
		}
	}
}

func mustHex(s string) []byte { b, _ := hex.DecodeString(s); return b }

func TestVaultBook(t *testing.T) {
	file := filepath.Join(t.TempDir(), "vaults.json")
	b := newVaultBook(file, "firc")
	now := time.Unix(1_800_000_000, 0)
	b.now = func() time.Time { return now }
	addr, v, code, msg := b.add(testVaultScript, "1.1.1.1")
	if code != 200 || addr != testVaultAddr || v.Unlock != 1830000000 || v.Pubkey != testVaultPub {
		t.Fatalf("add: %s %+v %d %s", addr, v, code, msg)
	}
	// The same vault again is fine and doesn't count against the limit.
	for i := 0; i < 30; i++ {
		if _, _, code, _ := b.add(strings.ToUpper(testVaultScript), "1.1.1.1"); code != 200 {
			t.Fatalf("again: %d", code)
		}
	}
	if _, _, code, msg := b.add("0102", "1.1.1.1"); code != 400 || !strings.Contains(msg, "coin vault") {
		t.Fatalf("junk: %d %s", code, msg)
	}
	// 20 new vaults per connection per day.
	for i := 1; i < vaultsPerIP; i++ {
		if _, _, code, msg := b.add(vaultHex(1830000000+int64(i)), "2.2.2.2"); code != 200 {
			t.Fatalf("vault %d: %d %s", i, code, msg)
		}
	}
	if _, _, code, _ := b.add(vaultHex(1830000000+100), "2.2.2.2"); code != 200 {
		t.Fatalf("20th from one connection refused")
	}
	if _, _, code, _ := b.add(vaultHex(1830000000+101), "2.2.2.2"); code != 429 {
		t.Fatalf("21st from one connection: %d", code)
	}
	now = now.Add(25 * time.Hour)
	if _, _, code, _ := b.add(vaultHex(1830000000+101), "2.2.2.2"); code != 200 {
		t.Fatalf("next day: %d", code)
	}
	// Kept across a restart.
	again := newVaultBook(file, "firc")
	if v, ok := again.get(testVaultAddr); !ok || v.Unlock != 1830000000 || len(again.all()) != 22 {
		t.Fatalf("after restart: %v %d", ok, len(again.all()))
	}
}

func vaultHex(lock int64) string {
	n := []byte{}
	for x := lock; x > 0; x >>= 8 {
		n = append(n, byte(x))
	}
	return hex.EncodeToString(append([]byte{byte(len(n))}, n...)) + "b17521" + testVaultPub + "ac"
}

func TestVaultAPI(t *testing.T) {
	ix := newIndex()
	s := &server{ix: ix, mtp: func() int64 { return 1820000000 }}
	b := newVaultBook(filepath.Join(t.TempDir(), "vaults.json"), "firc")
	s.vaults = b
	soon := vaultHex(1810000000) // already open
	other := vaultAddress("firc", mustHex(soon))
	for _, h := range []string{testVaultScript, soon} {
		if _, _, code, _ := b.add(h, "1.1.1.1"); code != 200 {
			t.Fatal("add")
		}
	}
	// 100 FIRC in the locked vault, 5 in the open one.
	ix.addrs[testVaultAddr] = &addrInfo{Received: 100e8}
	ix.addrs[other] = &addrInfo{Received: 5e8}
	ix.addrs["firc1qsomeoneelsepppppppppp"] = &addrInfo{Received: 500e8}

	rec := httptest.NewRecorder()
	s.vaultList(rec, httptest.NewRequest("GET", "/api/vaults", nil))
	var list struct {
		Locked float64    `json:"locked"`
		Vaults []vaultRow `json:"vaults"`
	}
	json.Unmarshal(rec.Body.Bytes(), &list)
	if list.Locked != 100 || len(list.Vaults) != 2 || list.Vaults[0].Address != testVaultAddr || !list.Vaults[0].Locked || list.Vaults[1].Locked {
		t.Fatalf("list: %s", rec.Body.String())
	}
	// A wallet finding its own vaults: by key, empty ones too.
	b.add(vaultHex(1840000000), "1.1.1.1")
	rec = httptest.NewRecorder()
	s.vaultList(rec, httptest.NewRequest("GET", "/api/vaults?pubkey="+testVaultPub, nil))
	json.Unmarshal(rec.Body.Bytes(), &list)
	if len(list.Vaults) != 3 {
		t.Fatalf("by key: %s", rec.Body.String())
	}
	rec = httptest.NewRecorder()
	s.vaultList(rec, httptest.NewRequest("GET", "/api/vaults?pubkey=zz", nil))
	if rec.Code != 400 {
		t.Fatalf("bad key: %d", rec.Code)
	}

	// Registering over the API (text/plain, as the phone apps send it).
	rec = httptest.NewRecorder()
	req := httptest.NewRequest("POST", "/api/vault", strings.NewReader(`{"script":"`+vaultHex(1850000000)+`"}`))
	req.Header.Set("Content-Type", "text/plain")
	s.vaultAdd(rec, req)
	if rec.Code != 200 || !strings.Contains(rec.Body.String(), `"unlock":1850000000`) || rec.Header().Get("Access-Control-Allow-Origin") != "*" {
		t.Fatalf("register: %d %s", rec.Code, rec.Body.String())
	}

	// The address page and the rich list say it's a vault.
	rec = httptest.NewRecorder()
	s.address(rec, httptest.NewRequest("GET", "/api/address/"+testVaultAddr, nil))
	if !strings.Contains(rec.Body.String(), `"vault":{"locked":true,"pubkey":"`+testVaultPub) || !strings.Contains(rec.Body.String(), `"unlock":1830000000`) {
		t.Fatalf("address: %s", rec.Body.String())
	}
	rec = httptest.NewRecorder()
	s.address(rec, httptest.NewRequest("GET", "/api/address/firc1qsomeoneelsepppppppppp", nil))
	if !strings.Contains(rec.Body.String(), `"vault":null`) {
		t.Fatalf("ordinary address: %s", rec.Body.String())
	}
	rec = httptest.NewRecorder()
	s.richlist(rec, httptest.NewRequest("GET", "/api/richlist", nil))
	var rows []map[string]interface{}
	json.Unmarshal(rec.Body.Bytes(), &rows)
	if len(rows) != 3 || rows[0]["unlock"] != nil || rows[1]["unlock"] != 1830000000.0 {
		t.Fatalf("rich list: %s", rec.Body.String())
	}
}
