// Coin vaults: coins locked until a date, in a way anyone can check.
//
// A vault is an ordinary FierCoin address (firc1q..., 62 characters) made from this script:
//
//	<unlock time> OP_CHECKLOCKTIMEVERIFY OP_DROP <public key> OP_CHECKSIG
//
// The network itself refuses any payment out of it before the unlock time, and after that
// only the owner of the key can move the coins. The address only shows a hash of the script,
// so the wallet that makes a vault tells the Explorer the script. The Explorer checks it,
// works out the address itself, and from then on shows "locked until <date>" on that address,
// in the rich list and on the Vaults page. Anyone can check the same thing from the script.
//
//	POST /api/vault            {"script":"<hex>"} -> {"address":"firc1...","unlock":1830000000,"pubkey":"02..."}
//	GET  /api/vaults           -> {"mediantime":...,"locked":123.4,"vaults":[{address,unlock,balance,pubkey,script,locked}]}
//	GET  /api/vaults?pubkey=02... -> every vault of one key, empty ones too (a wallet finding its own)
package main

import (
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"os"
	"sort"
	"strings"
	"sync"
	"time"
)

const (
	opCheckLockTimeVerify = 0xb1
	opDrop                = 0x75
	opCheckSig            = 0xac
	lockTimeThreshold     = 500000000 // below this a lock time is a block number, not a date
	vaultsPerIP           = 20        // new vaults per internet connection per day
	vaultsMax             = 10000
)

var errNotVault = errors.New("That isn't a coin vault script.")

// parseVault checks a vault script and returns its unlock time (unix seconds) and public key.
// The number must be written the shortest way, as the network requires.
func parseVault(s []byte) (int64, []byte, error) {
	if len(s) < 1 {
		return 0, nil, errNotVault
	}
	n := int(s[0])
	if n < 1 || n > 5 || len(s) != 1+n+3+33+1 {
		return 0, nil, errNotVault
	}
	num := s[1 : 1+n]
	if num[n-1]&0x80 != 0 { // negative
		return 0, nil, errNotVault
	}
	if num[n-1] == 0 && (n == 1 || num[n-2]&0x80 == 0) { // not the shortest form
		return 0, nil, errNotVault
	}
	var lock int64
	for i := n - 1; i >= 0; i-- {
		lock = lock<<8 | int64(num[i])
	}
	rest := s[1+n:]
	if rest[0] != opCheckLockTimeVerify || rest[1] != opDrop || rest[2] != 33 || (rest[3] != 2 && rest[3] != 3) || rest[3+33] != opCheckSig {
		return 0, nil, errNotVault
	}
	if lock < lockTimeThreshold || lock > 0xffffffff {
		return 0, nil, errors.New("A vault's unlock time must be a date.")
	}
	return lock, rest[3 : 3+33], nil
}

// ---------- bech32 addresses (BIP173), for version-0 segwit programs ----------

const bech32Chars = "qpzry9x8gf2tvdw0s3jn54khce6mua7l"

func bech32Polymod(values []byte) uint32 {
	gen := [5]uint32{0x3b6a57b2, 0x26508e6d, 0x1ea119fa, 0x3d4233dd, 0x2a1462b3}
	chk := uint32(1)
	for _, v := range values {
		top := chk >> 25
		chk = (chk&0x1ffffff)<<5 ^ uint32(v)
		for i := 0; i < 5; i++ {
			if (top>>uint(i))&1 == 1 {
				chk ^= gen[i]
			}
		}
	}
	return chk
}

func segwitAddress(hrp string, program []byte) string {
	data := []byte{0} // witness version 0
	acc, bits := 0, 0
	for _, b := range program {
		acc = (acc<<8 | int(b)) & 0xffff
		bits += 8
		for bits >= 5 {
			bits -= 5
			data = append(data, byte(acc>>uint(bits)&31))
		}
	}
	if bits > 0 {
		data = append(data, byte(acc<<uint(5-bits)&31))
	}
	values := []byte{}
	for _, c := range hrp {
		values = append(values, byte(c>>5))
	}
	values = append(values, 0)
	for _, c := range hrp {
		values = append(values, byte(c&31))
	}
	values = append(values, data...)
	mod := bech32Polymod(append(values, 0, 0, 0, 0, 0, 0)) ^ 1
	var sb strings.Builder
	sb.WriteString(hrp)
	sb.WriteByte('1')
	for _, d := range data {
		sb.WriteByte(bech32Chars[d])
	}
	for i := 0; i < 6; i++ {
		sb.WriteByte(bech32Chars[(mod>>uint(5*(5-i)))&31])
	}
	return sb.String()
}

// vaultAddress is the address of a vault script: pay-to-witness-script-hash.
func vaultAddress(hrp string, script []byte) string {
	h := sha256.Sum256(script)
	return segwitAddress(hrp, h[:])
}

// ---------- the list of known vaults ----------

type vaultEntry struct {
	Script string `json:"script"`
	Unlock int64  `json:"unlock"`
	Pubkey string `json:"pubkey"`
	Added  int64  `json:"added"`
}

type vaultBook struct {
	mu   sync.Mutex
	file string
	hrp  string
	now  func() time.Time
	list map[string]vaultEntry // address -> vault
	byIP map[string][]time.Time
}

func newVaultBook(file, hrp string) *vaultBook {
	b := &vaultBook{file: file, hrp: hrp, now: time.Now, list: map[string]vaultEntry{}, byIP: map[string][]time.Time{}}
	if data, err := os.ReadFile(file); err == nil {
		json.Unmarshal(data, &b.list)
	}
	return b
}

func (b *vaultBook) get(addr string) (vaultEntry, bool) {
	if b == nil {
		return vaultEntry{}, false
	}
	b.mu.Lock()
	defer b.mu.Unlock()
	v, ok := b.list[addr]
	return v, ok
}

func (b *vaultBook) all() map[string]vaultEntry {
	out := map[string]vaultEntry{}
	if b == nil {
		return out
	}
	b.mu.Lock()
	defer b.mu.Unlock()
	for a, v := range b.list {
		out[a] = v
	}
	return out
}

// add checks a vault script and remembers it. Returns the address, or an HTTP code and message.
func (b *vaultBook) add(scriptHex, ip string) (string, vaultEntry, int, string) {
	scriptHex = strings.ToLower(strings.TrimSpace(scriptHex))
	script, err := hex.DecodeString(scriptHex)
	if err != nil || len(script) > 100 {
		return "", vaultEntry{}, 400, errNotVault.Error()
	}
	lock, pub, err := parseVault(script)
	if err != nil {
		return "", vaultEntry{}, 400, err.Error()
	}
	addr := vaultAddress(b.hrp, script)
	b.mu.Lock()
	defer b.mu.Unlock()
	if v, ok := b.list[addr]; ok {
		return addr, v, 200, "" // already known
	}
	now := b.now()
	recent := b.byIP[ip][:0]
	for _, t := range b.byIP[ip] {
		if now.Sub(t) < 24*time.Hour {
			recent = append(recent, t)
		}
	}
	b.byIP[ip] = recent
	if len(recent) >= vaultsPerIP {
		return "", vaultEntry{}, 429, "Too many new vaults from this internet connection today. Please try again tomorrow."
	}
	if len(b.list) >= vaultsMax {
		return "", vaultEntry{}, 503, "This server can't take more vaults right now."
	}
	v := vaultEntry{Script: scriptHex, Unlock: lock, Pubkey: hex.EncodeToString(pub), Added: now.Unix()}
	b.list[addr] = v
	b.byIP[ip] = append(recent, now)
	if data, err := json.Marshal(b.list); err == nil && b.file != "" {
		tmp := b.file + ".tmp"
		if os.WriteFile(tmp, data, 0o644) == nil {
			os.Rename(tmp, b.file)
		}
	}
	return addr, v, 200, ""
}

// ---------- API ----------

func (s *server) addVaultAPI(mux *http.ServeMux, book *vaultBook) {
	s.vaults = book
	mux.HandleFunc("/api/vault", s.vaultAdd)
	mux.HandleFunc("/api/vaults", s.vaultList)
}

// medianTime is the time the network goes by for lock times: the middle of the last 11 blocks.
// A vault's coins can move once it has passed the unlock time.
func (s *server) medianTime() int64 {
	if s.mtp != nil {
		return s.mtp()
	}
	var info struct {
		MedianTime int64 `json:"mediantime"`
	}
	if err := s.rpc.into(&info, "getblockchaininfo"); err != nil {
		return 0
	}
	return info.MedianTime
}

type vaultRow struct {
	Address string  `json:"address"`
	Unlock  int64   `json:"unlock"`
	Balance float64 `json:"balance"`
	Pubkey  string  `json:"pubkey"`
	Script  string  `json:"script"`
	Locked  bool    `json:"locked"`
}

// vaultRows lists the vaults with their balances (in blocks), and the total still locked.
func (s *server) vaultRows(mt int64, pubkey string, withEmpty bool) ([]vaultRow, int64) {
	all := s.vaults.all()
	rows := []vaultRow{}
	var locked int64
	s.ix.mu.RLock()
	for a, v := range all {
		if pubkey != "" && v.Pubkey != pubkey {
			continue
		}
		var bal int64
		if info := s.ix.addrs[a]; info != nil {
			bal = info.Received - info.Sent
		}
		isLocked := v.Unlock >= mt
		if isLocked {
			locked += bal
		}
		if bal > 0 || withEmpty {
			rows = append(rows, vaultRow{Address: a, Unlock: v.Unlock, Balance: float64(bal) / 1e8, Pubkey: v.Pubkey, Script: v.Script, Locked: isLocked})
		}
	}
	s.ix.mu.RUnlock()
	sort.Slice(rows, func(i, j int) bool {
		if rows[i].Balance != rows[j].Balance {
			return rows[i].Balance > rows[j].Balance
		}
		return rows[i].Unlock < rows[j].Unlock
	})
	return rows, locked
}

func (s *server) vaultAdd(rw http.ResponseWriter, r *http.Request) {
	allowAnyOrigin(rw)
	switch r.Method {
	case "OPTIONS":
		rw.WriteHeader(204)
		return
	case "POST":
	default:
		writeErr(rw, 405, "Use POST.")
		return
	}
	var req struct {
		Script string `json:"script"`
	}
	if err := readJSONBody(r, &req); err != nil {
		writeErr(rw, 400, "Couldn't read that request.")
		return
	}
	addr, v, code, msg := s.vaults.add(req.Script, clientIP(r))
	if code != 200 {
		writeErr(rw, code, msg)
		return
	}
	writeJSON(rw, map[string]interface{}{"address": addr, "unlock": v.Unlock, "pubkey": v.Pubkey})
}

func (s *server) vaultList(rw http.ResponseWriter, r *http.Request) {
	allowAnyOrigin(rw)
	pubkey := strings.ToLower(r.URL.Query().Get("pubkey"))
	if pubkey != "" && (len(pubkey) != 66 || !reHexOnly.MatchString(pubkey)) {
		writeErr(rw, 400, "That isn't a public key.")
		return
	}
	mt := s.medianTime()
	rows, locked := s.vaultRows(mt, pubkey, pubkey != "")
	if len(rows) > 200 {
		rows = rows[:200]
	}
	writeJSON(rw, map[string]interface{}{"mediantime": mt, "locked": float64(locked) / 1e8, "vaults": rows})
}
