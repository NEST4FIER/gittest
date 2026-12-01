// Welcome coins: a small gift of FIRC for each new wallet, so newcomers can make their
// first payment right away instead of mining for hours first.
//
//	GET  /api/welcome  -> {"enabled":true,"available":true,"amount":25,"bits":20,"challenge":"..."}
//	POST /api/welcome  {"address":"firc1...","challenge":"...","nonce":"123"} -> {"txid":"...","amount":25}
//
// It is off unless the Explorer is started with -welcome <FIRC> (the public server does
// that; the Explorer people run at home never gives coins away). The coins come from the
// node's "welcome" wallet, which the server's own mining fills while the network is idle.
//
// Protections, because anyone can ask:
//   - a little proof of work: sha256("<challenge>|<address>|<nonce>") must start with
//     `bits` zero bits (a few seconds on a phone), with a challenge that expires and works once;
//   - one claim per address, ever (kept in welcome-claims.json in the data folder);
//   - a few claims per internet connection per day, and a total per day.
package main

import (
	"crypto/hmac"
	"crypto/rand"
	"crypto/sha256"
	"encoding/hex"
	"encoding/json"
	"log"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"regexp"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	welcomeChallengeLife = 15 * time.Minute
	welcomeWindow        = 24 * time.Hour
)

var reNonce = regexp.MustCompile(`^[0-9]{1,20}$`)

type welcomeClaim struct {
	At   int64  `json:"at"`
	Txid string `json:"txid"`
}

type welcomeAPI struct {
	amount float64 // FIRC per claim
	bits   int     // proof-of-work difficulty
	perIP  int     // claims per internet connection per day
	perDay int     // claims in total per day
	file   string  // where claimed addresses are kept
	secret []byte  // signs challenges
	now    func() time.Time

	// Talking to the node (replaced in tests).
	valid   func(addr string) bool
	balance func() (float64, error)
	send    func(addr string, amount float64) (string, error)

	mu     sync.Mutex
	claims map[string]welcomeClaim
	byIP   map[string][]time.Time
	all    []time.Time
	used   map[string]time.Time // challenge -> when it stops mattering
}

func newWelcomeAPI(amount float64, bits int, file string) *welcomeAPI {
	secret := make([]byte, 32)
	rand.Read(secret)
	w := &welcomeAPI{amount: amount, bits: bits, perIP: 3, perDay: 200, file: file, secret: secret, now: time.Now,
		claims: map[string]welcomeClaim{}, byIP: map[string][]time.Time{}, used: map[string]time.Time{}}
	if b, err := os.ReadFile(file); err == nil {
		json.Unmarshal(b, &w.claims)
	}
	return w
}

// The public server's welcome coins, paid from the node's wallet called `wallet`.
func (s *server) addWelcomeAPI(mux *http.ServeMux, amount float64, wallet string, bits int, datadir string) {
	w := newWelcomeAPI(amount, bits, filepath.Join(datadir, "welcome-claims.json"))
	w.valid = func(addr string) bool {
		var v struct {
			IsValid bool `json:"isvalid"`
		}
		return s.rpc.into(&v, "validateaddress", addr) == nil && v.IsValid
	}
	w.balance = func() (float64, error) {
		var b json.Number
		if err := s.rpc.walletInto(wallet, &b, "getbalance"); err != nil {
			return 0, err
		}
		return b.Float64()
	}
	w.send = func(addr string, amt float64) (string, error) {
		var txid string
		err := s.rpc.walletInto(wallet, &txid, "sendtoaddress", addr, amt, "FierCoin welcome coins")
		return txid, err
	}
	mux.HandleFunc("/api/welcome", w.handle)
	s.welcome = w
}

// given is how many wallets have had their welcome coins.
func (w *welcomeAPI) given() int {
	w.mu.Lock()
	defer w.mu.Unlock()
	return len(w.claims)
}

// When the Explorer gives no welcome coins, wallets are told so (and hide the offer).
func welcomeOff(rw http.ResponseWriter, r *http.Request) {
	allowAnyOrigin(rw)
	if r.Method == "OPTIONS" {
		rw.WriteHeader(204)
		return
	}
	writeJSON(rw, map[string]interface{}{"enabled": false})
}

// The phone apps call this from their own pages (the Android app's page has no web address).
func allowAnyOrigin(rw http.ResponseWriter) {
	rw.Header().Set("Access-Control-Allow-Origin", "*")
	rw.Header().Set("Access-Control-Allow-Headers", "Content-Type")
	rw.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
}

func (w *welcomeAPI) handle(rw http.ResponseWriter, r *http.Request) {
	allowAnyOrigin(rw)
	switch r.Method {
	case "OPTIONS":
		rw.WriteHeader(204)
	case "GET":
		w.status(rw)
	case "POST":
		w.claim(rw, r)
	default:
		writeErr(rw, 405, "Use GET or POST.")
	}
}

func (w *welcomeAPI) status(rw http.ResponseWriter) {
	w.mu.Lock()
	w.forgetOld()
	full := len(w.all) >= w.perDay
	w.mu.Unlock()
	bal, err := w.balance()
	writeJSON(rw, map[string]interface{}{
		"enabled":   true,
		"available": err == nil && !full && bal >= w.amount+0.01,
		"amount":    w.amount,
		"bits":      w.bits,
		"challenge": w.newChallenge(),
	})
}

func (w *welcomeAPI) claim(rw http.ResponseWriter, r *http.Request) {
	var req struct {
		Address   string `json:"address"`
		Challenge string `json:"challenge"`
		Nonce     string `json:"nonce"`
	}
	if err := readJSONBody(r, &req); err != nil {
		writeErr(rw, 400, "Couldn't read that request.")
		return
	}
	addr := strings.TrimSpace(req.Address)
	if !reAddr.MatchString(addr) || !w.valid(addr) {
		writeErr(rw, 400, "That isn't a FierCoin address.")
		return
	}
	ip := clientIP(r)

	w.mu.Lock()
	defer w.mu.Unlock() // one claim at a time, so two requests can't both pass the checks
	w.forgetOld()
	if msg := w.checkChallenge(req.Challenge); msg != "" {
		writeErr(rw, 400, msg)
		return
	}
	if !reNonce.MatchString(req.Nonce) || leadingZeroBits(welcomeHash(req.Challenge, addr, req.Nonce)) < w.bits {
		writeErr(rw, 400, "That proof of work isn't right. Please try again.")
		return
	}
	if _, done := w.claims[addr]; done {
		writeErr(rw, 409, "This wallet already got its welcome coins.")
		return
	}
	if len(w.byIP[ip]) >= w.perIP {
		writeErr(rw, 429, "Welcome coins for this internet connection are used up for today. Please try again tomorrow.")
		return
	}
	if len(w.all) >= w.perDay {
		writeErr(rw, 503, "Today's welcome coins are all given out. Please try again tomorrow.")
		return
	}
	if bal, err := w.balance(); err != nil || bal < w.amount+0.01 {
		writeErr(rw, 503, "The welcome coins have run out for now. They refill as the server mines. Please try again later.")
		return
	}
	w.used[req.Challenge] = w.now().Add(welcomeChallengeLife)
	txid, err := w.send(addr, w.amount)
	if err != nil {
		log.Printf("Welcome coins: sending to %s failed: %v", addr, err) // the details stay in the server's log
		writeErr(rw, 500, "Couldn't send the welcome coins right now. Please try again later.")
		return
	}
	now := w.now()
	w.claims[addr] = welcomeClaim{At: now.Unix(), Txid: txid}
	w.byIP[ip] = append(w.byIP[ip], now)
	w.all = append(w.all, now)
	w.save()
	writeJSON(rw, map[string]interface{}{"txid": txid, "amount": w.amount})
}

// Challenge: "<unix time>.<random>.<signature>". It needs no storage until it's used.
func (w *welcomeAPI) newChallenge() string {
	b := make([]byte, 8)
	rand.Read(b)
	body := strconv.FormatInt(w.now().Unix(), 10) + "." + hex.EncodeToString(b)
	return body + "." + w.sign(body)
}

func (w *welcomeAPI) sign(body string) string {
	m := hmac.New(sha256.New, w.secret)
	m.Write([]byte(body))
	return hex.EncodeToString(m.Sum(nil))[:32]
}

func (w *welcomeAPI) checkChallenge(c string) string {
	parts := strings.Split(c, ".")
	if len(parts) != 3 || !hmac.Equal([]byte(w.sign(parts[0]+"."+parts[1])), []byte(parts[2])) {
		return "That request isn't from this server. Please try again."
	}
	ts, err := strconv.ParseInt(parts[0], 10, 64)
	age := w.now().Sub(time.Unix(ts, 0))
	if err != nil || age < -time.Minute || age > welcomeChallengeLife {
		return "That request is too old. Please try again."
	}
	if _, seen := w.used[c]; seen {
		return "That request was already used. Please try again."
	}
	return ""
}

func (w *welcomeAPI) forgetOld() {
	now := w.now()
	cut := now.Add(-welcomeWindow)
	keep := func(ts []time.Time) []time.Time {
		out := ts[:0]
		for _, t := range ts {
			if t.After(cut) {
				out = append(out, t)
			}
		}
		return out
	}
	for ip, ts := range w.byIP {
		if w.byIP[ip] = keep(ts); len(w.byIP[ip]) == 0 {
			delete(w.byIP, ip)
		}
	}
	w.all = keep(w.all)
	for c, until := range w.used {
		if now.After(until) {
			delete(w.used, c)
		}
	}
}

func (w *welcomeAPI) save() {
	b, err := json.Marshal(w.claims)
	if err != nil || w.file == "" {
		return
	}
	tmp := w.file + ".tmp"
	if os.WriteFile(tmp, b, 0o600) == nil {
		os.Rename(tmp, w.file)
	}
}

func welcomeHash(challenge, addr, nonce string) []byte {
	h := sha256.Sum256([]byte(challenge + "|" + addr + "|" + nonce))
	return h[:]
}

func leadingZeroBits(h []byte) int {
	n := 0
	for _, b := range h {
		if b == 0 {
			n += 8
			continue
		}
		for b&0x80 == 0 {
			n++
			b <<= 1
		}
		break
	}
	return n
}

// The visitor's internet address. Behind Caddy (on this machine), Caddy adds the real one
// at the end of X-Forwarded-For; anything before it came from the visitor and can be faked.
func clientIP(r *http.Request) string {
	host, _, err := net.SplitHostPort(r.RemoteAddr)
	if err != nil {
		host = r.RemoteAddr
	}
	if ip := net.ParseIP(host); ip != nil && ip.IsLoopback() {
		if xff := r.Header.Get("X-Forwarded-For"); xff != "" {
			parts := strings.Split(xff, ",")
			if last := strings.TrimSpace(parts[len(parts)-1]); last != "" {
				return last
			}
		}
	}
	return host
}

// Calls the node for one of its wallets (welcome coins are paid from the "welcome" wallet).
func (c *rpcClient) walletInto(wallet string, v interface{}, method string, params ...interface{}) error {
	wc := *c
	wc.url = c.url + "wallet/" + url.PathEscape(wallet)
	return wc.into(v, method, params...)
}
