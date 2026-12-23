package main

// wrap.go: the explorer's part in wrapping FIRC into wFIER, an ERC-20 token on Base (chain 8453).
//
// The bridge (wrapped-token/bridge/bridge.py) mints wFIER only for deposits listed in its pending
// file, PENDING_FILE: {"<firc txid>": "0x<Base address>"}, once per txid, for what the transaction
// paid to the custodian address. This is how a wrap started on the website gets into that file,
// without letting someone who watches the custodian address claim a stranger's deposit:
//
//  1. POST /api/wrap/request {"evm_address", "amount"}: the user names the Base address first. The
//     answer is the exact amount to send: the amount asked for, to 0.01 FIRC, plus a random tag in
//     the last six decimals (12.5 -> 12.50731942). No payment the custodian address has had (in a
//     block or in the mempool) and no other request has that amount, and no other request waiting
//     at the same time is within 0.001 FIRC of it: a payment short by its fee can't be another's.
//     The request is on disk before the answer goes out.
//  2. The user sends exactly that amount. Once the payment is in a block, the explorer finds it by
//     its amount and writes "<txid>": "<the request's address>" to PENDING_FILE: by itself every 15
//     seconds (autoRegister), or at once when the page posts the txid (POST /api/wrap/pending).
//
// The amount says where the deposit goes, and the depositor chose the address before paying.
// Registering a deposit to any other address is refused (403), and a txid already in the file is
// never given another address (409). Signatures can't do this: an EIP-191 signature only proves
// who owns a Base address (a thief signs for their own), and signmessage doesn't work for the
// bech32 (firc1q...) addresses wallets pay from.
//
// The page offers a request's deposit details for 24 hours, but the explorer keeps the request, and
// its amount, for 30 days, so a late payment is still registered. If a registered payment drops out
// of the chain (a reorg) and another payment of the same amount is mined instead (a fee bump, or the
// depositor paying again), that one is registered to the same address. Every deposit the explorer
// can't register is logged, so the operator can register it by hand: fiercoin-explorer
// -wrap-register <txid> <0x address> (wrapfile.go).
//
//	GET  /api/wrap/request?id=  a request: waiting, paused, registered (with confirmations), stopped or expired
//	GET  /api/wrap/custodian    the custodian address and the contract (public information)
//	GET  /api/wrap/supply       wFIER total supply on Base (kept for a minute)
//
// Settings come from the environment: WFIRC_CONTRACT_ADDRESS, CUSTODIAN_FIRC_ADDR, PENDING_FILE
// (a full path: the same file the bridge reads), BSC_RPC_URL (the Base server the supply is read
// from; https://mainnet.base.org if unset), WRAP_ORIGINS (websites whose pages may post here,
// besides the explorer's own; https://nest4fier.github.io if unset) and WRAP_MAX_WAITING
// (requests waiting for their payment at one time; 1000 if unset). Requests are
// kept in <datadir>/wrap-requests.json. Without PENDING_FILE, or whenever something that
// registering the payment will need isn't working, no deposit details are handed out (503): a
// deposit the explorer couldn't register would sit unminted. The settings, and the fields
// "bsc_chain_id" and "wfirc" in the answers below, keep the names they had when the coin was WFIRC,
// on BNB Smart Chain (BSC), so servers set up then, and whatever reads the answers, still work.

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"math/big"
	"net"
	"net/http"
	"net/url"
	"os"
	"path/filepath"
	"sort"
	"strconv"
	"strings"
	"sync"
	"time"
)

const (
	wrapTagSpan    = 1_000_000                     // the tag is the last six decimals: 0.00000001 to 0.00999999 FIRC
	wrapApart      = 100_000                       // amounts waiting at the same time are at least 0.001 FIRC apart
	wrapNextBases  = 10                            // amounts tried: the one asked for to 0.01 FIRC, and up to 0.09 FIRC more
	wrapMinSats    = satsPerFIRC                   // the smallest wrap, 1 FIRC (every mint costs the bridge gas on Base)
	wrapOpenFor    = 24 * time.Hour                // how long the page offers a request's deposit details
	wrapGrace      = 2 * time.Hour                 // how far off block times can be
	wrapKeepFor    = 30 * 24 * time.Hour           // requests are kept this long, paid or not: no amount is handed out twice
	wrapPerIP      = 10                            // requests one connection can make in a day
	wrapRegPerHour = 60                            // registrations by txid one connection can ask for in an hour
	wrapMaxOpen    = 1000                          // requests waiting for their payment at one time (WRAP_MAX_WAITING)
	wrapTries      = 64                            // tags tried before giving up on an amount
	wrapMaxMempool = 20000                         // a bigger mempool than this is not searched: requests wait
	wrapWebsite    = "https://nest4fier.github.io" // the website whose wrap page may post here (WRAP_ORIGINS)
)

var wrapHTTP = &http.Client{Timeout: 15 * time.Second}

type wrapSettings struct {
	Contract    string   // WFIRC_CONTRACT_ADDRESS: wFIER's contract on Base
	Custodian   string   // CUSTODIAN_FIRC_ADDR: where deposits are sent
	BSCRPC      string   // BSC_RPC_URL: the Base server the supply is read from
	PendingFile string   // PENDING_FILE: the bridge's list of deposits and where to mint them
	RequestFile string   // where wrap requests are kept
	Origins     []string // WRAP_ORIGINS: websites whose pages may post here (besides the explorer's own)
	MaxWaiting  int      // WRAP_MAX_WAITING (0: wrapMaxOpen)
}

func wrapSettingsFromEnv(datadir string) wrapSettings {
	set := wrapSettings{
		Contract:    strings.TrimSpace(os.Getenv("WFIRC_CONTRACT_ADDRESS")),
		Custodian:   strings.TrimSpace(os.Getenv("CUSTODIAN_FIRC_ADDR")),
		BSCRPC:      getEnvOrDefault("BSC_RPC_URL", "https://mainnet.base.org"),
		PendingFile: strings.TrimSpace(os.Getenv("PENDING_FILE")),
		RequestFile: filepath.Join(datadir, "wrap-requests.json"),
	}
	for _, o := range strings.Split(getEnvOrDefault("WRAP_ORIGINS", wrapWebsite), ",") {
		if o = strings.TrimRight(strings.TrimSpace(o), "/"); o != "" {
			set.Origins = append(set.Origins, o)
		}
	}
	if n, err := strconv.Atoi(strings.TrimSpace(os.Getenv("WRAP_MAX_WAITING"))); err == nil && n > 0 {
		set.MaxWaiting = n
	}
	return set
}

func getEnvOrDefault(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

// wrapRequest is one wrap asked for on the website: a deposit of exactly Sats is minted to EVM.
type wrapRequest struct {
	ID      string `json:"id"`
	EVM     string `json:"evm"`
	Sats    int64  `json:"sats"`
	Created int64  `json:"created"`
	Expires int64  `json:"expires"`           // the page offers the deposit details until then
	Txid    string `json:"txid,omitempty"`    // the payment registered for it
	Stopped bool   `json:"stopped,omitempty"` // the bridge operator put something else than EVM for Txid in the pending file
}

type wrapAPI struct {
	s       *server
	set     wrapSettings
	now     func() time.Time
	randTag func() int64
	perIP   int
	maxOpen int

	mu            sync.Mutex // the supply, kept for a minute
	supplyCache   int64
	supplyCacheAt time.Time

	reqMu      sync.Mutex              // everything below; registrations happen one at a time
	requests   map[string]*wrapRequest // by id
	bySats     map[int64]*wrapRequest  // by amount: no two requests have the same one
	asked      map[string][]time.Time  // when each connection asked for a wrap, over the last day (not saved)
	posted     map[string][]time.Time  // when each connection registered a txid, over the last hour (not saved)
	loadErr    error                   // the requests file couldn't be read: no requests until it's fixed
	noted      map[string]string       // deposits autoRegister couldn't register, and why: each is logged once
	pendingErr string                  // why autoRegister couldn't read the pending file, logged once
	fullAt     time.Time               // when "too many waiting" was last logged
	refusedAt  time.Time               // when a refused request was last logged
	refused    int                     // requests refused since then, not logged one by one
}

func newWrapAPI(s *server, set wrapSettings) *wrapAPI {
	w := &wrapAPI{s: s, set: set, now: time.Now, randTag: wrapRandomTag, perIP: wrapPerIP, maxOpen: wrapMaxOpen,
		requests: map[string]*wrapRequest{}, bySats: map[int64]*wrapRequest{}, asked: map[string][]time.Time{},
		posted: map[string][]time.Time{}, noted: map[string]string{}}
	if set.MaxWaiting > 0 {
		w.maxOpen = set.MaxWaiting
	}
	if set.RequestFile != "" {
		w.loadErr = w.load()
	}
	return w
}

// load reads the requests file. Anything wrong with it turns requests off rather than forgetting
// which amount belongs to which address.
func (w *wrapAPI) load() error {
	b, err := os.ReadFile(w.set.RequestFile)
	if errors.Is(err, os.ErrNotExist) {
		return nil
	}
	if err != nil {
		return err
	}
	fixIt := " Fix it by hand, then restart the explorer. Don't delete it: it says which deposit amount goes to which address."
	var list []*wrapRequest
	if err := json.Unmarshal(b, &list); err != nil {
		return fmt.Errorf("%s isn't a list of wrap requests (%v).%s", w.set.RequestFile, err, fixIt)
	}
	for _, r := range list {
		if r == nil || r.ID == "" || r.Sats <= 0 || !reEVMAddr.MatchString(r.EVM) || w.requests[r.ID] != nil || w.bySats[r.Sats] != nil {
			w.requests, w.bySats = map[string]*wrapRequest{}, map[int64]*wrapRequest{}
			return fmt.Errorf("%s has an entry without an id, an amount or an address, or one that repeats another's.%s", w.set.RequestFile, fixIt)
		}
		r.EVM = evmChecksum(r.EVM[2:])
		r.Txid = strings.ToLower(r.Txid)
		w.addLocked(r)
	}
	return nil
}

func (w *wrapAPI) addLocked(q *wrapRequest) {
	w.requests[q.ID] = q
	w.bySats[q.Sats] = q
}

func (w *wrapAPI) removeLocked(q *wrapRequest) {
	delete(w.requests, q.ID)
	delete(w.bySats, q.Sats)
}

// save writes the requests file. The caller holds reqMu.
func (w *wrapAPI) save() error {
	list := make([]*wrapRequest, 0, len(w.requests))
	for _, r := range w.requests {
		list = append(list, r)
	}
	sort.Slice(list, func(i, j int) bool {
		if list[i].Created != list[j].Created {
			return list[i].Created < list[j].Created
		}
		return list[i].ID < list[j].ID
	})
	b, err := json.MarshalIndent(list, "", "  ")
	if err != nil {
		return err
	}
	return writeFileAtomic(w.set.RequestFile, append(b, '\n'), 0o600)
}

// off says why the website can't take wrap requests, or "" when it can.
func (w *wrapAPI) off() string {
	switch {
	case w.set.Contract == "" || w.set.Custodian == "":
		return "The wrap bridge isn't set up on this server."
	case w.set.PendingFile == "" || !filepath.IsAbs(w.set.PendingFile) || w.set.RequestFile == "" || w.s == nil || w.s.rpc == nil:
		return "Wrapping from the website isn't set up on this server."
	case w.loadErr != nil:
		return "Wrapping from the website is paused: the server's list of wrap requests needs fixing. Please try again later."
	}
	return ""
}

func (w *wrapAPI) routes(mux *http.ServeMux) {
	mux.HandleFunc("/api/wrap/supply", corsJSON(w.supply))
	mux.HandleFunc("/api/wrap/custodian", corsJSON(w.custodian))
	mux.HandleFunc("/api/wrap/request", w.cors(w.request))
	mux.HandleFunc("/api/wrap/pending", w.cors(w.register))
}

// addWrapAPI serves /api/wrap/* and, when wraps from the website are on, registers their payments
// every 15 seconds.
func (s *server) addWrapAPI(mux *http.ServeMux, datadir string) {
	w := newWrapAPI(s, wrapSettingsFromEnv(datadir))
	w.routes(mux)
	switch {
	case w.set.Contract == "" || w.set.Custodian == "":
		return // no bridge here (Explorer for PC)
	case w.loadErr != nil:
		log.Printf("Wraps from the website are OFF: %v", w.loadErr)
		return
	case w.set.PendingFile == "":
		log.Printf("Wraps from the website are off: set PENDING_FILE to the bridge's pending file to turn them on.")
		return
	case !filepath.IsAbs(w.set.PendingFile):
		log.Printf("Wraps from the website are OFF: PENDING_FILE must be a full path (it is %q).", w.set.PendingFile)
		return
	}
	if v := os.Getenv("WRAP_MAX_WAITING"); v != "" && w.set.MaxWaiting == 0 {
		log.Printf("Wraps from the website: WRAP_MAX_WAITING=%q isn't a number above 0, so %d requests may wait at one time.", v, w.maxOpen)
	}
	if err := pendingUsable(w.set.PendingFile); err != nil {
		log.Printf("Wraps from the website: the bridge's pending file can't be used yet (%v); requests are refused until it can.", err)
	}
	log.Printf("Wraps from the website: deposits to %s are registered in %s (pages of %s may ask for wraps)",
		w.set.Custodian, w.set.PendingFile, strings.Join(w.set.Origins, ", "))
	go func() {
		for {
			time.Sleep(15 * time.Second)
			s.fresh()
			w.autoRegister()
		}
	}()
}

// cors lets anyone read what GET answers, and lets browsers post only from the website's wrap page
// (WRAP_ORIGINS) and the explorer's own copy of it: otherwise a page on another site could make its
// visitors' browsers ask for wraps, each visitor a connection of its own. Programs that aren't
// browsers send no Origin; the limits on each connection still hold for them.
func (w *wrapAPI) cors(next http.HandlerFunc) http.HandlerFunc {
	return func(rw http.ResponseWriter, r *http.Request) {
		if r.Method == http.MethodGet || r.Method == http.MethodHead {
			rw.Header().Set("Access-Control-Allow-Origin", "*")
			next(rw, r)
			return
		}
		if origin := r.Header.Get("Origin"); origin != "" {
			if !w.originAllowed(origin, r.Host) {
				writeErr(rw, http.StatusForbidden, "Wraps are asked for on the FierCoin website's wrap page.")
				return
			}
			rw.Header().Set("Access-Control-Allow-Origin", origin)
			rw.Header().Add("Vary", "Origin")
		}
		if r.Method == http.MethodOptions {
			rw.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
			rw.Header().Set("Access-Control-Allow-Headers", "Content-Type")
			rw.Header().Set("Access-Control-Max-Age", "600")
			rw.WriteHeader(http.StatusNoContent)
			return
		}
		next(rw, r)
	}
}

// originAllowed: the page posting is on one of the WRAP_ORIGINS websites, or the explorer's own.
func (w *wrapAPI) originAllowed(origin, host string) bool {
	for _, o := range w.set.Origins {
		if strings.EqualFold(origin, o) {
			return true
		}
	}
	u, err := url.Parse(origin)
	return err == nil && (u.Scheme == "https" || u.Scheme == "http") && u.Host != "" && u.Path == "" && strings.EqualFold(u.Host, host)
}

// limitKey is what the limits on each connection count: an IPv4 address, or an IPv6 /64 (a home or a
// phone gets a whole /64).
func limitKey(ip string) string {
	p := net.ParseIP(ip)
	switch {
	case p == nil:
		return ip
	case p.To4() != nil:
		return p.To4().String()
	}
	return p.Mask(net.CIDRMask(64, 128)).String() + "/64"
}

// within keeps the times less than window before now.
func within(times []time.Time, now time.Time, window time.Duration) []time.Time {
	var kept []time.Time
	for _, t := range times {
		if now.Sub(t) < window {
			kept = append(kept, t)
		}
	}
	return kept
}

// ---------- asking for a wrap ----------

func (w *wrapAPI) request(rw http.ResponseWriter, r *http.Request) {
	switch r.Method {
	case http.MethodGet:
		w.requestStatus(rw, r)
	case http.MethodPost:
		w.newRequest(rw, r)
	default:
		writeErr(rw, http.StatusMethodNotAllowed, "Use GET or POST.")
	}
}

func (w *wrapAPI) newRequest(rw http.ResponseWriter, r *http.Request) {
	if why := w.off(); why != "" {
		writeErr(rw, http.StatusServiceUnavailable, why)
		return
	}
	var body struct {
		EVM    string          `json:"evm_address"`
		Amount json.RawMessage `json:"amount"`
	}
	if err := readJSONBody(r, &body); err != nil {
		writeErr(rw, http.StatusBadRequest, `Send {"evm_address": "0x...", "amount": "12.5"}.`)
		return
	}
	evm, err := parseEVMAddress(body.EVM)
	if err != nil {
		writeErr(rw, http.StatusBadRequest, err.Error())
		return
	}
	if strings.EqualFold(evm, w.set.Contract) {
		writeErr(rw, http.StatusBadRequest, "That is the wFIER contract's address, not a wallet. Give your own wallet's address (MetaMask shows it).")
		return
	}
	sats, err := parseFIRC(jsonText(body.Amount))
	if err != nil {
		writeErr(rw, http.StatusBadRequest, err.Error())
		return
	}
	base := sats / wrapTagSpan * wrapTagSpan
	if base < wrapMinSats {
		writeErr(rw, http.StatusBadRequest, "The smallest wrap is 1 FIRC.")
		return
	}

	// The request counts against the connection before the node is asked anything; if it can't be
	// made after all, it doesn't count.
	key, now := limitKey(clientIP(r)), w.now()
	w.reqMu.Lock()
	code, msg := w.limitLocked(key, now)
	if code == 0 {
		w.asked[key] = append(w.asked[key], now)
	}
	w.reqMu.Unlock()
	if code != 0 {
		writeErr(rw, code, msg)
		return
	}
	st, code, msg := w.makeRequest(evm, base, now)
	if code != 0 {
		w.reqMu.Lock()
		w.unaskLocked(key, now)
		w.reqMu.Unlock()
		writeErr(rw, code, msg)
		return
	}
	writeJSON(rw, st)
}

// makeRequest picks the request's amount and saves the request, or says why it couldn't (an HTTP
// status and a message).
func (w *wrapAPI) makeRequest(evm string, base int64, now time.Time) (wrapStatus, int, string) {
	// Everything that registering the payment needs must work now, before anyone pays.
	if err := pendingUsable(w.set.PendingFile); err != nil {
		w.logRefused(now, "the bridge's pending file can't be used: "+err.Error())
		return wrapStatus{}, http.StatusServiceUnavailable, "Wrapping from the website is paused: the server can't record deposits for the bridge right now. Please try again later."
	}
	paid, err := w.paidAmounts()
	if err != nil {
		w.logRefused(now, err.Error())
		return wrapStatus{}, http.StatusServiceUnavailable, "The explorer isn't up to date with the FierCoin network right now. Please try again in a minute."
	}

	w.reqMu.Lock()
	defer w.reqMu.Unlock()
	if code, msg := w.fullLocked(now); code != 0 {
		return wrapStatus{}, code, msg
	}
	// Amounts waiting for their payments are far apart: a payment that misses its amount by a little
	// (the fee taken out of it, a wrong last digit) then can't be another one's. When the amount asked
	// for has no room left, the next hundredth of a FIRC up is tried. Requests no longer waiting (paid,
	// or past their day) only keep their exact amounts: otherwise a day's worth of requests could block
	// an amount for the month they are kept.
	var waiting []int64
	for a, q := range w.bySats {
		if q.Txid == "" && now.Unix() <= q.Expires {
			waiting = append(waiting, a)
		}
	}
	sort.Slice(waiting, func(i, j int) bool { return waiting[i] < waiting[j] })
	near := func(a int64) bool {
		i := sort.Search(len(waiting), func(i int) bool { return waiting[i] > a-wrapApart })
		return i < len(waiting) && waiting[i] < a+wrapApart
	}
	var amount int64
	for b := base; b < base+wrapNextBases*wrapTagSpan && amount == 0; b += wrapTagSpan {
		for i := 0; i < wrapTries && amount == 0; i++ {
			tag := w.randTag()
			if tag <= 0 || tag >= wrapTagSpan || tag%10 == 0 { // a rounded amount ends in 0: never a request's
				continue
			}
			if a := b + tag; !paid[a] && w.bySats[a] == nil && !near(a) {
				amount = a
			}
		}
	}
	if amount == 0 {
		w.logRefusedLocked(now, "no free amount near "+formatFIRC(base)+" FIRC: requests waiting for their payments take every amount tried")
		return wrapStatus{}, http.StatusServiceUnavailable, "No free amount was found near " + formatFIRC(base) + " FIRC. Please try a slightly different amount."
	}
	req := &wrapRequest{ID: randomID(), EVM: evm, Sats: amount, Created: now.Unix(), Expires: now.Add(wrapOpenFor).Unix()}
	w.pruneLocked(now)
	w.addLocked(req)
	if err := w.save(); err != nil {
		w.removeLocked(req)
		w.logRefusedLocked(now, "it couldn't be saved: "+err.Error())
		return wrapStatus{}, http.StatusServiceUnavailable, "The server couldn't save your wrap request. Please try again later."
	}
	log.Printf("Wrap request %s: %s FIRC to %s", req.ID[:8], formatFIRC(amount), evm)
	return w.statusOf(req), 0, ""
}

// logRefused logs why a wrap request was refused, at most once a minute, with how many more were
// refused since: while fiercoind is out of step, every request anyone makes would otherwise add a line.
func (w *wrapAPI) logRefused(now time.Time, why string) {
	w.reqMu.Lock()
	defer w.reqMu.Unlock()
	w.logRefusedLocked(now, why)
}

// logRefusedLocked is logRefused for a caller that holds reqMu.
func (w *wrapAPI) logRefusedLocked(now time.Time, why string) {
	if now.Sub(w.refusedAt) < time.Minute {
		w.refused++
		return
	}
	if w.refused > 0 {
		why += fmt.Sprintf(" (and %d more refused since the last line like this)", w.refused)
	}
	w.refusedAt, w.refused = now, 0
	log.Printf("Wrap request refused: %s", why)
}

// limitLocked checks how many requests one connection, and everyone, may have. The caller holds reqMu.
func (w *wrapAPI) limitLocked(key string, now time.Time) (int, string) {
	if w.asked[key] = within(w.asked[key], now, 24*time.Hour); len(w.asked[key]) == 0 {
		delete(w.asked, key)
	}
	if n := len(w.asked[key]); n >= w.perIP {
		return http.StatusTooManyRequests, fmt.Sprintf("You have asked for %d wraps today. Please pay one of them, or try again tomorrow.", n)
	}
	return w.fullLocked(now)
}

// fullLocked: as many requests as may wait for their payments at one time are waiting.
func (w *wrapAPI) fullLocked(now time.Time) (int, string) {
	open := 0
	for _, q := range w.requests {
		if q.Txid == "" && now.Unix() <= q.Expires {
			open++
		}
	}
	if open < w.maxOpen {
		return 0, ""
	}
	if now.Sub(w.fullAt) >= 10*time.Minute {
		w.fullAt = now
		log.Printf("Wrap requests refused: %d are waiting for their payments, the most allowed (WRAP_MAX_WAITING). See \"Limits\" in the wrapped-token README if they aren't real.", open)
	}
	return http.StatusServiceUnavailable, "Too many wraps are waiting for their deposits right now. Please try again later."
}

// unaskLocked takes back a request counted against a connection.
func (w *wrapAPI) unaskLocked(key string, at time.Time) {
	list := w.asked[key]
	for i := len(list) - 1; i >= 0; i-- {
		if list[i].Equal(at) {
			w.asked[key] = append(list[:i:i], list[i+1:]...)
			break
		}
	}
	if len(w.asked[key]) == 0 {
		delete(w.asked, key)
	}
}

// pruneLocked forgets requests older than wrapKeepFor, and connections that haven't asked for
// anything lately. It reports whether requests were forgotten (the file then needs saving).
func (w *wrapAPI) pruneLocked(now time.Time) bool {
	pruned := false
	for _, q := range w.requests {
		if now.Sub(time.Unix(q.Created, 0)) > wrapKeepFor {
			w.removeLocked(q)
			pruned = true
		}
	}
	for key, times := range w.asked {
		if len(within(times, now, 24*time.Hour)) == 0 {
			delete(w.asked, key)
		}
	}
	for key, times := range w.posted {
		if len(within(times, now, time.Hour)) == 0 {
			delete(w.posted, key)
		}
	}
	return pruned
}

// paidAmounts returns every amount a transaction has paid to the custodian address (all its outputs
// to the address together, as the bridge counts a deposit), in blocks and in the mempool. It fails
// unless the node is in step with the network and the explorer has read the node's newest block.
func (w *wrapAPI) paidAmounts() (map[int64]bool, error) {
	if err := w.nodeInStep(); err != nil {
		return nil, err
	}
	for try := 0; try < 3; try++ {
		w.s.fresh()
		var best string
		if err := w.s.rpc.into(&best, "getbestblockhash"); err != nil {
			return nil, fmt.Errorf("the FierCoin node doesn't answer: %v", err)
		}
		paid := map[int64]bool{}
		deps, synced := w.chain(best)
		if !synced {
			continue
		}
		for _, d := range deps {
			paid[d.Sats] = true
		}
		var ids []string
		if err := w.s.rpc.into(&ids, "getrawmempool"); err != nil {
			return nil, fmt.Errorf("the FierCoin node doesn't answer: %v", err)
		}
		if len(ids) > wrapMaxMempool {
			return nil, fmt.Errorf("the mempool has %d transactions, too many to search", len(ids))
		}
		for _, id := range ids {
			var t tx
			if err := w.s.rpc.into(&t, "getrawtransaction", id, true); err != nil {
				var rerr *rpcError
				if errors.As(err, &rerr) {
					continue // it left the mempool: a new block (checked below) or replaced
				}
				return nil, fmt.Errorf("the FierCoin node doesn't answer: %v", err)
			}
			var sum int64
			for _, o := range t.Vout {
				if o.SPK.addr() == w.set.Custodian {
					sum += sats(o.Value)
				}
			}
			if sum > 0 {
				paid[sum] = true
			}
		}
		var after string
		if err := w.s.rpc.into(&after, "getbestblockhash"); err != nil {
			return nil, fmt.Errorf("the FierCoin node doesn't answer: %v", err)
		}
		if after == best { // no block came in while the mempool was searched
			return paid, nil
		}
	}
	return nil, errors.New("the explorer hasn't read the node's newest block yet")
}

// nodeInStep checks, as the bridge does, that the node is in step with the FierCoin network: a node
// still downloading the chain, or with no other node to hear from, may not have seen a payment the
// network has, and its amount could then be handed out.
func (w *wrapAPI) nodeInStep() error {
	var chain struct {
		Blocks  int  `json:"blocks"`
		Headers int  `json:"headers"`
		IBD     bool `json:"initialblockdownload"`
	}
	if err := w.s.rpc.into(&chain, "getblockchaininfo"); err != nil {
		return fmt.Errorf("the FierCoin node doesn't answer: %v", err)
	}
	if chain.IBD || chain.Headers > chain.Blocks {
		return fmt.Errorf("the FierCoin node is still catching up with the network (it has %d of %d blocks)", chain.Blocks, chain.Headers)
	}
	var peers int
	if err := w.s.rpc.into(&peers, "getconnectioncount"); err != nil {
		return fmt.Errorf("the FierCoin node doesn't answer: %v", err)
	}
	if peers < 1 {
		return errors.New("the FierCoin node isn't connected to any other FierCoin node")
	}
	return nil
}

// wrapStatus is what the website is told about a request.
type wrapStatus struct {
	ID            string `json:"id"`
	EVM           string `json:"evm_address"`
	Amount        string `json:"amount"`
	Sats          int64  `json:"amount_sats"`
	Custodian     string `json:"fiercoin_address"`
	URI           string `json:"payment_uri"`
	Contract      string `json:"contract_address"`
	Created       int64  `json:"created"`
	Expires       int64  `json:"expires"`
	Status        string `json:"status"` // waiting, paused (nothing registers payments now: don't pay), registered, stopped (stopped or changed by the bridge operator by hand: ask them) or expired
	Txid          string `json:"txid,omitempty"`
	Confirmations int    `json:"confirmations,omitempty"` // 0 (left out) when the index has no block with the payment (left the chain, or still indexing)
}

// statusOf describes a request. The caller holds reqMu.
func (w *wrapAPI) statusOf(q *wrapRequest) wrapStatus {
	st := wrapStatus{ID: q.ID, EVM: q.EVM, Amount: formatFIRC(q.Sats), Sats: q.Sats, Custodian: w.set.Custodian,
		URI: "fiercoin:" + w.set.Custodian + "?amount=" + formatFIRC(q.Sats), Contract: w.set.Contract,
		Created: q.Created, Expires: q.Expires, Status: "waiting"}
	switch {
	case q.Txid != "" && q.Stopped:
		st.Status, st.Txid = "stopped", q.Txid
	case q.Txid != "":
		st.Status, st.Txid = "registered", q.Txid
		ix := w.s.ix
		ix.mu.RLock()
		if o := ix.outs[q.Txid+":0"]; o != nil {
			st.Confirmations = len(ix.blocks) - o.Height
		}
		ix.mu.RUnlock()
	case w.now().Unix() > q.Expires:
		st.Status = "expired"
	case w.off() != "": // wraps from the website are off: a payment now would wait unregistered
		st.Status = "paused"
	}
	return st
}

func (w *wrapAPI) requestStatus(rw http.ResponseWriter, r *http.Request) {
	if w.loadErr != nil { // the requests exist, but can't be read now: not "gone" (404), which a page forgets
		writeErr(rw, http.StatusServiceUnavailable, "The bridge's server can't look up wrap requests right now. Please try again later.")
		return
	}
	id := r.URL.Query().Get("id")
	w.reqMu.Lock()
	q := w.requests[id]
	var st wrapStatus
	if q != nil {
		st = w.statusOf(q)
	}
	w.reqMu.Unlock()
	if q == nil {
		writeErr(rw, http.StatusNotFound, "There is no wrap request with this number. Requests are kept for 30 days.")
		return
	}
	writeJSON(rw, st)
}

// ---------- registering deposits ----------

// wrapDeposit is a transaction in a block that pays the custodian address.
type wrapDeposit struct {
	Txid     string
	Sats     int64 // paid to the custodian address, all its outputs there together
	Height   int
	Time     int64
	Coinbase bool // a block reward
	Payout   bool // it spends the custodian address's own coins: a payout or a move, not a deposit
}

// chain reads, from the explorer's index, every transaction in a block that pays the custodian
// address, by txid. synced says whether the index has the node's newest block (best; "" if the node
// didn't say): only then is a transaction missing from it known not to be in the chain.
func (w *wrapAPI) chain(best string) (map[string]*wrapDeposit, bool) {
	ix := w.s.ix
	ix.mu.RLock()
	defer ix.mu.RUnlock()
	n := len(ix.blocks)
	synced := best != "" && n > 0 && ix.blocks[n-1].Hash == best
	out := map[string]*wrapDeposit{}
	info := ix.addrs[w.set.Custodian]
	if info == nil {
		return out, synced
	}
	spenders := map[string]bool{}
	for _, key := range info.Outs {
		o := ix.outs[key]
		if o == nil {
			continue
		}
		if o.Spent != "" {
			spenders[o.Spent] = true
		}
		id := key[:strings.IndexByte(key, ':')]
		d := out[id]
		if d == nil {
			d = &wrapDeposit{Txid: id, Height: o.Height, Coinbase: o.Coinbase}
			if o.Height < n {
				d.Time = ix.blocks[o.Height].Time
			}
			out[id] = d
		}
		d.Sats += o.Value
	}
	for id := range spenders {
		if d := out[id]; d != nil {
			d.Payout = true
		}
	}
	return out, synced
}

// bestBlock is the hash of the node's newest block, or "" if the node doesn't answer.
func (w *wrapAPI) bestBlock() string {
	var best string
	if err := w.s.rpc.into(&best, "getbestblockhash"); err != nil {
		return ""
	}
	return best
}

// register: POST {"txid", "evm_address"} registers a payment now instead of at the next run. It is
// only accepted for the address of the request whose amount the payment paid.
func (w *wrapAPI) register(rw http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		writeErr(rw, http.StatusMethodNotAllowed, "Use POST.")
		return
	}
	if why := w.off(); why != "" {
		writeErr(rw, http.StatusServiceUnavailable, why)
		return
	}
	key, now := limitKey(clientIP(r)), w.now()
	w.reqMu.Lock()
	recent := within(w.posted[key], now, time.Hour)
	limited := len(recent) >= wrapRegPerHour
	if !limited {
		recent = append(recent, now)
	}
	w.posted[key] = recent
	w.reqMu.Unlock()
	if limited {
		writeErr(rw, http.StatusTooManyRequests, "Too many registrations from your connection in the last hour. The bridge's server registers your payment by itself once it is in a block; please wait.")
		return
	}
	var body struct {
		Txid string `json:"txid"`
		EVM  string `json:"evm_address"`
	}
	if err := readJSONBody(r, &body); err != nil {
		writeErr(rw, http.StatusBadRequest, `Send {"txid": "<FierCoin transaction ID>", "evm_address": "0x..."}.`)
		return
	}
	txid := strings.ToLower(strings.TrimSpace(body.Txid))
	if !reHex64.MatchString(txid) {
		writeErr(rw, http.StatusBadRequest, "That isn't a FierCoin transaction ID: it has 64 letters and digits (0-9 and a-f).")
		return
	}
	evm, err := parseEVMAddress(body.EVM)
	if err != nil {
		writeErr(rw, http.StatusBadRequest, err.Error())
		return
	}
	w.s.fresh() // a payment that has just been put in a block
	best := w.bestBlock()
	w.reqMu.Lock()
	code, msg, q := http.StatusServiceUnavailable, "The server can't read the bridge's list of deposits right now. Please try again later.", (*wrapRequest)(nil)
	if owners, err := readOwners(w.set.PendingFile); err != nil {
		log.Printf("Wrap: the bridge's pending file can't be read: %v", err)
	} else {
		deps, synced := w.chain(best)
		w.syncLocked(owners, deps, synced) // a stop made by hand since the last round counts now
		code, msg, q = w.registerLocked(txid, evm, owners, deps, synced)
	}
	w.reqMu.Unlock()
	if code == http.StatusNotFound && msg == "" { // not in a block: is it on its way?
		_, err := w.s.rpc.call("getmempoolentry", txid)
		var rerr *rpcError
		switch {
		case err == nil:
			code, msg = http.StatusConflict, "This payment isn't in a block yet. It is registered once it has 1 confirmation (about 2.5 minutes); the wrap page does that by itself."
		case errors.As(err, &rerr):
			msg = "No transaction with this ID was found. Check it, or wait a minute if you have just sent it."
		default:
			code, msg = http.StatusServiceUnavailable, "The explorer can't reach the FierCoin node right now. Please try again later."
		}
	}
	if code != http.StatusOK {
		writeErr(rw, code, msg)
		return
	}
	writeJSON(rw, map[string]interface{}{"ok": true, "txid": txid, "evm_address": q.EVM, "amount": formatFIRC(q.Sats), "amount_sats": q.Sats})
}

// registerLocked writes a deposit to the bridge's pending file, to the address of the request it
// pays. evm is the address the caller says it is for ("" when the explorer registers it itself);
// owners is what the pending file has (readOwners), after syncLocked; deps and synced are what chain
// says. It returns an HTTP status and a message; 404 with no message means the transaction isn't in
// a block. The caller holds reqMu.
func (w *wrapAPI) registerLocked(txid, evm string, owners map[string]string, deps map[string]*wrapDeposit, synced bool) (int, string, *wrapRequest) {
	dep := deps[txid]
	var q *wrapRequest
	var why string
	if dep != nil {
		q, why = w.payee(dep, deps, synced)
	}

	// The first registration of a txid stands, whoever made it (this explorer, or the operator by hand).
	if owner, ok := owners[txid]; ok {
		switch {
		case evm != "" && mintsTo(owner, evm):
			return http.StatusConflict, "This deposit is already registered, to this address. The bridge mints the wFIER once the deposit has enough confirmations.", q
		case !bridgeAddr(owner) || q != nil && q.Txid == txid && !mintsTo(owner, q.EVM):
			return http.StatusConflict, "The bridge operator stopped or changed this deposit's registration by hand. Please contact the bridge operator about it.", nil
		}
		return http.StatusConflict, "This deposit is already registered to another address. A registration is never changed.", nil
	}
	switch {
	case dep == nil:
		ix := w.s.ix
		ix.mu.RLock()
		_, known := ix.outs[txid+":0"]
		ix.mu.RUnlock()
		if known {
			return http.StatusBadRequest, "This transaction doesn't pay the bridge's address " + w.set.Custodian + ".", nil
		}
		return http.StatusNotFound, "", nil
	case dep.Coinbase:
		return http.StatusBadRequest, "This is a block reward, not a deposit.", nil
	case dep.Payout:
		return http.StatusBadRequest, "This transaction spends the bridge's own coins, so it isn't a deposit.", nil
	case q == nil:
		return http.StatusNotFound, "No wrap request asked for exactly " + formatFIRC(dep.Sats) + " FIRC. A deposit is matched to its request by its exact amount; please contact the bridge operator about this one.", nil
	case evm != "" && !strings.EqualFold(evm, q.EVM):
		return http.StatusForbidden, "This deposit paid a wrap request for another address. It can only be registered to the address given when the wrap was asked for.", nil
	case why != "":
		return http.StatusConflict, "This deposit can't be registered: " + why + ". Please contact the bridge operator about it.", nil
	}
	if _, err := pendingAdd(w.set.PendingFile, txid, q.EVM); err != nil {
		if errors.Is(err, errAlreadyRegistered) {
			return http.StatusConflict, "This deposit is already registered. A registration is never changed.", nil
		}
		log.Printf("Wrap: deposit %s not written to the bridge's pending file: %v", txid, err)
		return http.StatusServiceUnavailable, "The server couldn't record this deposit for the bridge right now. It is tried again by itself; your deposit is safe.", nil
	}
	before := q.Txid
	q.Txid = txid
	if err := w.save(); err != nil {
		log.Printf("Wrap: request %s not saved as paid (the pending file has it, so the next run does it): %v", q.ID[:8], err)
	}
	switch before {
	case "":
		log.Printf("Wrap: deposit %s (%s FIRC) registered to %s", txid, formatFIRC(dep.Sats), q.EVM)
	case txid: // the pending file had lost it
		log.Printf("Wrap: deposit %s (%s FIRC) is back in the pending file, registered to %s", txid, formatFIRC(dep.Sats), q.EVM)
	default:
		log.Printf("Wrap: deposit %s (%s FIRC) registered to %s in place of %s, which isn't in the block chain any more", txid, formatFIRC(dep.Sats), q.EVM, before)
	}
	return http.StatusOK, "", q
}

// payee finds the request a deposit pays: the one that asked for its exact amount. why says, when it
// isn't "", why the deposit can't be registered to it (or that there is no such request). A payment
// in a block from before the request was made isn't its payment: the explorer never hands out an
// amount already paid, so it is someone else's payment that the explorer missed. And a request is
// paid once: while its registered payment is in the chain (or might be: the index isn't up to
// date), another payment of the amount isn't registered. When the registered payment has left the
// chain, the next one is (a fee bump that replaced it, or the depositor paying again), unless the
// bridge operator stopped or changed the request's registration by hand (syncLocked).
func (w *wrapAPI) payee(dep *wrapDeposit, deps map[string]*wrapDeposit, synced bool) (*wrapRequest, string) {
	q := w.bySats[dep.Sats]
	switch {
	case q == nil:
		return nil, "no wrap request asked for exactly " + formatFIRC(dep.Sats) + " FIRC"
	case dep.Time < q.Created-int64(wrapGrace/time.Second):
		return q, "its block is from before the wrap request for " + formatFIRC(dep.Sats) + " FIRC was made"
	case q.Txid != "" && q.Txid != dep.Txid && (deps[q.Txid] != nil || !synced):
		return q, "the wrap request for " + formatFIRC(dep.Sats) + " FIRC was already paid, by " + q.Txid
	case q.Stopped:
		return q, "the bridge operator stopped or changed the registration of the wrap request for " + formatFIRC(dep.Sats) + " FIRC by hand"
	}
	return q, ""
}

// depositsInOrder is the deposits among deps (not block rewards, nor payouts), the first in the chain
// first: the first payment of a request is the one registered.
func depositsInOrder(deps map[string]*wrapDeposit) []*wrapDeposit {
	list := make([]*wrapDeposit, 0, len(deps))
	for _, d := range deps {
		if !d.Coinbase && !d.Payout {
			list = append(list, d)
		}
	}
	sort.Slice(list, func(i, j int) bool {
		if list[i].Height != list[j].Height {
			return list[i].Height < list[j].Height
		}
		return list[i].Txid < list[j].Txid
	})
	return list
}

// syncLocked brings the requests in line with the pending file (owners: readOwners), before anything
// is registered. A payment the file has is the payment of the request for its amount, unless payee
// wouldn't take it for that (the request has another payment in the chain, or the payment's block
// is older than the request): the explorer registered it, but stopped before it saved that, or an
// older copy of the requests file was put back. A request whose payment's line has anything but
// the request's address was stopped or changed by the bridge operator by hand: no other payment is
// registered for it, and its page sends the depositor to the operator, until the request's address
// is put back. A line the file has lost changes nothing: a stop stays, a registration is written
// again (autoRegister). The caller holds reqMu.
func (w *wrapAPI) syncLocked(owners map[string]string, deps map[string]*wrapDeposit, synced bool) {
	changed := false
	for _, d := range depositsInOrder(deps) {
		q := w.bySats[d.Sats]
		if _, ok := owners[d.Txid]; !ok || q == nil || q.Txid == d.Txid || d.Time < q.Created-int64(wrapGrace/time.Second) ||
			q.Txid != "" && (deps[q.Txid] != nil || !synced) {
			continue
		}
		q.Txid, changed = d.Txid, true
		log.Printf("Wrap: deposit %s (%s FIRC), which the pending file has, is the payment of wrap request %s", d.Txid, formatFIRC(d.Sats), q.ID[:8])
	}
	for _, q := range w.requests {
		v, ok := owners[q.Txid]
		if q.Txid == "" || !ok || q.Stopped == !mintsTo(v, q.EVM) {
			continue
		}
		q.Stopped, changed = !q.Stopped, true
		if q.Stopped {
			log.Printf("Wrap: deposit %s (%s FIRC) was stopped or changed by hand: the pending file has %q for it, not %s. The explorer leaves it so, and registers no other payment for its wrap request.", q.Txid, formatFIRC(q.Sats), v, q.EVM)
		} else {
			log.Printf("Wrap: deposit %s (%s FIRC) is registered again, to %s. If an older copy of the pending file was put back, stop it again (see the wrapped-token README).", q.Txid, formatFIRC(q.Sats), q.EVM)
		}
	}
	if changed {
		if err := w.save(); err != nil {
			log.Printf("Wrap: requests file not saved: %v", err)
		}
	}
}

// autoRegister registers the payments of requests that are in blocks, so nobody has to paste a txid,
// and logs every deposit it can't register (once each time the explorer starts, and once when it
// comes in), so the operator can register it by hand. The explorer runs it every 15 seconds.
func (w *wrapAPI) autoRegister() {
	if w.off() != "" {
		return
	}
	best := w.bestBlock()
	w.reqMu.Lock()
	defer w.reqMu.Unlock()
	if w.pruneLocked(w.now()) {
		if err := w.save(); err != nil {
			log.Printf("Wrap: requests file not saved: %v", err)
		}
	}
	owners, err := readOwners(w.set.PendingFile)
	if err != nil {
		if w.pendingErr != err.Error() {
			w.pendingErr = err.Error()
			log.Printf("Wrap: the bridge's pending file can't be read, so no deposit is registered until it can: %v", err)
		}
		return
	}
	w.pendingErr = ""
	deps, synced := w.chain(best)
	w.syncLocked(owners, deps, synced)
	noted := map[string]string{}
	busy := false // the pending file couldn't be written: the rest waits for the next run
	for _, d := range depositsInOrder(deps) {
		if _, ok := owners[d.Txid]; ok {
			continue // registered (by the explorer or by hand), or stopped: its line is left as it is
		}
		_, why := w.payee(d, deps, synced)
		switch { // a line the pending file lost is written again, as it was
		case why == "" && busy:
			continue
		case why == "":
			code, msg, _ := w.registerLocked(d.Txid, "", owners, deps, synced)
			if code == http.StatusOK {
				continue
			}
			if code == http.StatusServiceUnavailable { // logged by registerLocked; tried again next run
				busy = true
				continue
			}
			why = msg
		}
		noted[d.Txid] = why
		if w.noted[d.Txid] != why {
			log.Printf("Wrap: deposit %s (%s FIRC, block %d) is not registered: %s. If you know whose it is, register it by hand (see the wrapped-token README).",
				d.Txid, formatFIRC(d.Sats), d.Height, strings.TrimSuffix(why, "."))
		}
	}
	w.noted = noted
}

// ---------- small helpers ----------

// wrapRandomTag picks a tag from 1 to 999999 that doesn't end in 0.
func wrapRandomTag() int64 {
	n, err := rand.Int(rand.Reader, big.NewInt(900_000))
	if err != nil {
		return 0 // not a tag: the caller picks again
	}
	v := n.Int64()
	return v/9*10 + v%9 + 1
}

func randomID() string {
	b := make([]byte, 16)
	rand.Read(b)
	return hex.EncodeToString(b)
}

// jsonText is a JSON string or number as text ("" for anything else).
func jsonText(raw json.RawMessage) string {
	var s string
	if err := json.Unmarshal(raw, &s); err == nil {
		return s
	}
	var n json.Number
	if err := json.Unmarshal(raw, &n); err == nil {
		return n.String()
	}
	return ""
}

// ---------- the bridge's public details ----------

func (w *wrapAPI) configured() bool {
	return w.set.Contract != "" && w.set.Custodian != ""
}

// fetchTotalSupply asks Base (the server at BSC_RPC_URL) for the contract's totalSupply() (selector
// 0x18160ddd). A server where the contract doesn't exist answers "0x": an error, not a supply of 0.
func (w *wrapAPI) fetchTotalSupply() (int64, error) {
	payload := map[string]interface{}{
		"jsonrpc": "2.0",
		"id":      1,
		"method":  "eth_call",
		"params": []interface{}{
			map[string]string{"to": w.set.Contract, "data": "0x18160ddd"},
			"latest",
		},
	}
	body, _ := json.Marshal(payload)
	resp, err := wrapHTTP.Post(w.set.BSCRPC, "application/json", bytes.NewReader(body))
	if err != nil {
		return 0, err
	}
	defer resp.Body.Close()
	var out struct {
		Result string `json:"result"`
	}
	if err := json.NewDecoder(resp.Body).Decode(&out); err != nil {
		return 0, err
	}
	raw := strings.TrimPrefix(out.Result, "0x")
	if len(raw) == 0 {
		return 0, fmt.Errorf("empty result")
	}
	var val int64
	fmt.Sscanf(raw, "%x", &val) // good enough for supply values < 2^63
	return val, nil
}

func (w *wrapAPI) supply(rw http.ResponseWriter, r *http.Request) {
	if !w.configured() {
		writeErr(rw, http.StatusServiceUnavailable, "wrap bridge not configured")
		return
	}
	w.mu.Lock()
	fresh := time.Since(w.supplyCacheAt) < 60*time.Second
	cached := w.supplyCache
	w.mu.Unlock()

	var sats int64
	if fresh {
		sats = cached
	} else {
		var err error
		sats, err = w.fetchTotalSupply()
		if err != nil {
			writeErr(rw, http.StatusBadGateway, "Base RPC error")
			return
		}
		w.mu.Lock()
		w.supplyCache = sats
		w.supplyCacheAt = time.Now()
		w.mu.Unlock()
	}
	writeJSON(rw, map[string]interface{}{
		"sats":  sats,
		"firc":  float64(sats) / 1e8,
		"wfirc": float64(sats) / 1e8, // the same, under its old name
	})
}

func (w *wrapAPI) custodian(rw http.ResponseWriter, r *http.Request) {
	if !w.configured() {
		writeErr(rw, http.StatusServiceUnavailable, "wrap bridge not configured")
		return
	}
	writeJSON(rw, map[string]interface{}{
		"fiercoin_address": w.set.Custodian,
		"contract_address": w.set.Contract,
		"bsc_chain_id":     "8453",        // Base, where wFIER is (the name is from when the coin was on BSC, chain 56)
		"website_wraps":    w.off() == "", // wraps can be asked for on the website (POST /api/wrap/request)
		"min_firc":         wrapMinSats / satsPerFIRC,
	})
}

// corsJSON lets the website (another origin) call these endpoints, and answers the browser's
// preflight request.
func corsJSON(h http.HandlerFunc) http.HandlerFunc {
	return func(rw http.ResponseWriter, r *http.Request) {
		rw.Header().Set("Access-Control-Allow-Origin", "*")
		rw.Header().Set("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
		rw.Header().Set("Access-Control-Allow-Headers", "Content-Type")
		if r.Method == http.MethodOptions {
			rw.WriteHeader(http.StatusNoContent)
			return
		}
		h(rw, r)
	}
}
