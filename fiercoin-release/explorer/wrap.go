package main

// wrap.go: the explorer's part in wrapping FIRC into WFIRC (wFIERC, a BEP-20 token on BNB Smart Chain).
//
// The bridge (wrapped-token/bridge/bridge.py) mints WFIRC only for deposits listed in its pending
// file, PENDING_FILE: {"<firc txid>": "0x<bsc address>"}, once per txid, for what the transaction
// paid to the custodian address. This is how a wrap started on the website gets into that file,
// without letting someone who watches the custodian address claim a stranger's deposit:
//
//  1. POST /api/wrap/request {"evm_address", "amount"}: the user names the BSC address first. The
//     answer is the exact amount to send: the amount asked for, to 0.01 FIRC, plus a random tag in
//     the last six decimals (12.5 -> 12.50731942). No other request, and no payment the custodian
//     address has had (in a block or in the mempool), has that amount. The request is on disk
//     before the answer goes out.
//  2. The user sends exactly that amount. Once the payment is in a block, the explorer finds it by
//     its amount and writes "<txid>": "<the request's address>" to PENDING_FILE: by itself every 15
//     seconds (autoRegister), or at once when the page posts the txid (POST /api/wrap/pending).
//
// The amount says where the deposit goes, and the depositor chose the address before paying.
// Registering a deposit to any other address is refused (403), and a txid already in the file is
// never given another address (409). Signatures can't do this: an EIP-191 signature only proves
// who owns a BSC address (a thief signs for their own), and signmessage doesn't work for the
// bech32 (firc1q...) addresses wallets pay from.
//
//	GET  /api/wrap/request?id=  a request: waiting, registered (with confirmations) or expired
//	GET  /api/wrap/custodian    the custodian address and the contract (public information)
//	GET  /api/wrap/supply       WFIRC total supply on BSC (kept for a minute)
//
// Settings come from the environment: WFIRC_CONTRACT_ADDRESS, CUSTODIAN_FIRC_ADDR, PENDING_FILE
// (a full path: the same file the bridge reads) and BSC_RPC_URL. Requests are kept in
// <datadir>/wrap-requests.json. Without PENDING_FILE, or whenever something that registering the
// payment will need isn't working, no deposit details are handed out (503): a deposit the explorer
// couldn't register would sit unminted.

import (
	"bytes"
	"crypto/rand"
	"encoding/hex"
	"encoding/json"
	"errors"
	"fmt"
	"log"
	"math"
	"math/big"
	"net/http"
	"os"
	"path/filepath"
	"sort"
	"strings"
	"sync"
	"time"
)

const (
	wrapTagSpan    = 1_000_000           // the tag is the last six decimals: 0.00000001 to 0.00999999 FIRC
	wrapMinSats    = satsPerFIRC         // the smallest wrap, 1 FIRC (every mint costs the bridge BSC gas)
	wrapOpenFor    = 24 * time.Hour      // how long a request waits for its payment
	wrapGrace      = 2 * time.Hour       // block times can be this far off, so a block this late still counts
	wrapKeepFor    = 30 * 24 * time.Hour // requests are kept this long, paid or not, so no amount is handed out twice
	wrapPerIP      = 10                  // requests one connection can make in a day
	wrapMaxOpen    = 1000                // requests waiting for their payment at one time
	wrapTries      = 64                  // tags tried before giving up on an amount
	wrapMaxMempool = 20000               // a bigger mempool than this is not searched: requests wait
)

var wrapHTTP = &http.Client{Timeout: 15 * time.Second}

type wrapSettings struct {
	Contract    string // WFIRC_CONTRACT_ADDRESS
	Custodian   string // CUSTODIAN_FIRC_ADDR: where deposits are sent
	BSCRPC      string // BSC_RPC_URL, for the supply
	PendingFile string // PENDING_FILE: the bridge's list of deposits and where to mint them
	RequestFile string // where wrap requests are kept
}

func wrapSettingsFromEnv(datadir string) wrapSettings {
	return wrapSettings{
		Contract:    strings.TrimSpace(os.Getenv("WFIRC_CONTRACT_ADDRESS")),
		Custodian:   strings.TrimSpace(os.Getenv("CUSTODIAN_FIRC_ADDR")),
		BSCRPC:      getEnvOrDefault("BSC_RPC_URL", "https://bsc-dataseed.binance.org/"),
		PendingFile: strings.TrimSpace(os.Getenv("PENDING_FILE")),
		RequestFile: filepath.Join(datadir, "wrap-requests.json"),
	}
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
	Expires int64  `json:"expires"`
	Height  int    `json:"height"`         // the last block searched when it was made: its payment is in a later one
	Txid    string `json:"txid,omitempty"` // the payment registered for it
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

	reqMu    sync.Mutex              // everything below; registrations happen one at a time
	requests map[string]*wrapRequest // by id
	byIP     map[string][]time.Time  // when each connection asked, over the last day (not saved)
	loadErr  error                   // the requests file couldn't be read: no requests until it's fixed
	noted    map[string]string       // why autoRegister left a deposit alone, so it's logged once
}

func newWrapAPI(s *server, set wrapSettings) *wrapAPI {
	w := &wrapAPI{s: s, set: set, now: time.Now, randTag: wrapRandomTag, perIP: wrapPerIP, maxOpen: wrapMaxOpen,
		requests: map[string]*wrapRequest{}, byIP: map[string][]time.Time{}, noted: map[string]string{}}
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
	amounts := map[int64]bool{}
	for _, r := range list {
		if r == nil || r.ID == "" || r.Sats <= 0 || !reEVMAddr.MatchString(r.EVM) || w.requests[r.ID] != nil || amounts[r.Sats] {
			return fmt.Errorf("%s has an entry without an id, an amount or an address, or one that repeats another's.%s", w.set.RequestFile, fixIt)
		}
		r.EVM = evmChecksum(r.EVM[2:])
		r.Txid = strings.ToLower(r.Txid)
		w.requests[r.ID] = r
		amounts[r.Sats] = true
	}
	return nil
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
	mux.HandleFunc("/api/wrap/request", corsJSON(w.request))
	mux.HandleFunc("/api/wrap/pending", corsJSON(w.register))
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
	if err := pendingUsable(w.set.PendingFile); err != nil {
		log.Printf("Wraps from the website: the bridge's pending file can't be used yet (%v); requests are refused until it can.", err)
	}
	log.Printf("Wraps from the website: deposits to %s are registered in %s", w.set.Custodian, w.set.PendingFile)
	go func() {
		for {
			time.Sleep(15 * time.Second)
			s.fresh()
			w.autoRegister()
		}
	}()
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
		writeErr(rw, http.StatusBadRequest, "That is the wFIERC contract's address, not a wallet. Give your own wallet's address (MetaMask shows it).")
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
	ip := clientIP(r)
	w.reqMu.Lock()
	code, msg := w.limitLocked(ip)
	w.reqMu.Unlock()
	if code != 0 {
		writeErr(rw, code, msg)
		return
	}

	// Everything that registering the payment needs must work now, before anyone pays.
	if err := pendingUsable(w.set.PendingFile); err != nil {
		log.Printf("Wrap request refused: the bridge's pending file can't be used: %v", err)
		writeErr(rw, http.StatusServiceUnavailable, "Wrapping from the website is paused: the server can't record deposits for the bridge right now. Please try again later.")
		return
	}
	paid, height, err := w.paidAmounts()
	if err != nil {
		log.Printf("Wrap request refused: %v", err)
		writeErr(rw, http.StatusServiceUnavailable, "The explorer isn't up to date with the FierCoin network right now. Please try again in a minute.")
		return
	}

	w.reqMu.Lock()
	defer w.reqMu.Unlock()
	if code, msg := w.limitLocked(ip); code != 0 {
		writeErr(rw, code, msg)
		return
	}
	held := map[int64]bool{}
	for _, q := range w.requests {
		held[q.Sats] = true
	}
	var amount int64
	for i := 0; i < wrapTries && amount == 0; i++ {
		tag := w.randTag()
		if tag <= 0 || tag >= wrapTagSpan || tag%10 == 0 { // a rounded amount ends in 0: never a request's
			continue
		}
		if a := base + tag; !paid[a] && !held[a] {
			amount = a
		}
	}
	if amount == 0 {
		writeErr(rw, http.StatusServiceUnavailable, "No free amount was found near "+formatFIRC(base)+" FIRC. Please try a slightly different amount.")
		return
	}
	now := w.now()
	req := &wrapRequest{ID: randomID(), EVM: evm, Sats: amount, Created: now.Unix(), Expires: now.Add(wrapOpenFor).Unix(), Height: height}
	w.pruneLocked(now)
	w.requests[req.ID] = req
	if err := w.save(); err != nil {
		delete(w.requests, req.ID)
		log.Printf("Wrap request not saved: %v", err)
		writeErr(rw, http.StatusServiceUnavailable, "The server couldn't save your wrap request. Please try again later.")
		return
	}
	w.byIP[ip] = append(w.byIP[ip], now)
	log.Printf("Wrap request %s: %s FIRC to %s", req.ID[:8], formatFIRC(amount), evm)
	writeJSON(rw, w.statusOf(req))
}

// limitLocked checks how many requests one connection, and everyone, may have. The caller holds reqMu.
func (w *wrapAPI) limitLocked(ip string) (int, string) {
	now := w.now()
	var recent []time.Time
	for _, t := range w.byIP[ip] {
		if now.Sub(t) < 24*time.Hour {
			recent = append(recent, t)
		}
	}
	if len(recent) == 0 {
		delete(w.byIP, ip)
	} else {
		w.byIP[ip] = recent
	}
	if len(recent) >= w.perIP {
		return http.StatusTooManyRequests, fmt.Sprintf("You have asked for %d wraps today. Please pay one of them, or try again tomorrow.", len(recent))
	}
	open := 0
	for _, q := range w.requests {
		if q.Txid == "" && now.Unix() <= q.Expires {
			open++
		}
	}
	if open >= w.maxOpen {
		return http.StatusServiceUnavailable, "Too many wraps are waiting for their deposits right now. Please try again later."
	}
	return 0, ""
}

// pruneLocked forgets requests older than wrapKeepFor, and connections that haven't asked for a day.
func (w *wrapAPI) pruneLocked(now time.Time) {
	for id, q := range w.requests {
		if now.Sub(time.Unix(q.Created, 0)) > wrapKeepFor {
			delete(w.requests, id)
		}
	}
	for ip, times := range w.byIP {
		if len(times) == 0 || now.Sub(times[len(times)-1]) >= 24*time.Hour {
			delete(w.byIP, ip)
		}
	}
}

// paidAmounts returns every amount a transaction has paid to the custodian address (all its outputs
// to the address together, as the bridge counts a deposit), in blocks and in the mempool, and the
// height of the last block searched. It fails unless the explorer has read the node's newest block.
func (w *wrapAPI) paidAmounts() (map[int64]bool, int, error) {
	for try := 0; try < 3; try++ {
		w.s.fresh()
		var best string
		if err := w.s.rpc.into(&best, "getbestblockhash"); err != nil {
			return nil, 0, fmt.Errorf("the FierCoin node doesn't answer: %v", err)
		}
		paid := map[int64]bool{}
		ix := w.s.ix
		ix.mu.RLock()
		n := len(ix.blocks)
		synced := n > 0 && ix.blocks[n-1].Hash == best
		if synced {
			for _, d := range w.custodyTxs(-1) {
				paid[d.Sats] = true
			}
		}
		ix.mu.RUnlock()
		if !synced {
			continue
		}
		var ids []string
		if err := w.s.rpc.into(&ids, "getrawmempool"); err != nil {
			return nil, 0, fmt.Errorf("the FierCoin node doesn't answer: %v", err)
		}
		if len(ids) > wrapMaxMempool {
			return nil, 0, fmt.Errorf("the mempool has %d transactions, too many to search", len(ids))
		}
		for _, id := range ids {
			var t tx
			if err := w.s.rpc.into(&t, "getrawtransaction", id, true); err != nil {
				var rerr *rpcError
				if errors.As(err, &rerr) {
					continue // it left the mempool: a new block (checked below) or replaced
				}
				return nil, 0, fmt.Errorf("the FierCoin node doesn't answer: %v", err)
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
			return nil, 0, fmt.Errorf("the FierCoin node doesn't answer: %v", err)
		}
		if after == best { // no block came in while the mempool was searched
			return paid, n - 1, nil
		}
	}
	return nil, 0, errors.New("the explorer hasn't read the node's newest block yet")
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
	Status        string `json:"status"` // waiting, registered or expired
	Txid          string `json:"txid,omitempty"`
	Confirmations int    `json:"confirmations,omitempty"`
}

// statusOf describes a request. The caller holds reqMu.
func (w *wrapAPI) statusOf(q *wrapRequest) wrapStatus {
	st := wrapStatus{ID: q.ID, EVM: q.EVM, Amount: formatFIRC(q.Sats), Sats: q.Sats, Custodian: w.set.Custodian,
		URI: "fiercoin:" + w.set.Custodian + "?amount=" + formatFIRC(q.Sats), Contract: w.set.Contract,
		Created: q.Created, Expires: q.Expires, Status: "waiting"}
	switch {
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
	}
	return st
}

func (w *wrapAPI) requestStatus(rw http.ResponseWriter, r *http.Request) {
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

// custodyTxs lists the transactions in blocks above minHeight that pay the custodian address, by
// txid. The caller holds ix.mu for reading.
func (w *wrapAPI) custodyTxs(minHeight int) map[string]*wrapDeposit {
	ix := w.s.ix
	out := map[string]*wrapDeposit{}
	info := ix.addrs[w.set.Custodian]
	if info == nil {
		return out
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
		if o.Height <= minHeight {
			continue
		}
		id := key[:strings.IndexByte(key, ':')]
		d := out[id]
		if d == nil {
			d = &wrapDeposit{Txid: id, Height: o.Height, Coinbase: o.Coinbase}
			if o.Height < len(ix.blocks) {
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
	return out
}

// requestFor returns the request with exactly this amount. Amounts are never shared. The caller holds reqMu.
func (w *wrapAPI) requestFor(sats int64) *wrapRequest {
	for _, q := range w.requests {
		if q.Sats == sats {
			return q
		}
	}
	return nil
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
	w.reqMu.Lock()
	code, msg, q := w.registerLocked(txid, evm)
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
// pays. evm is the address the caller says it is for ("" when the explorer registers it itself).
// It returns an HTTP status and a message; 404 with no message means the transaction isn't in a
// block. The caller holds reqMu.
func (w *wrapAPI) registerLocked(txid, evm string) (int, string, *wrapRequest) {
	ix := w.s.ix
	ix.mu.RLock()
	dep := w.custodyTxs(-1)[txid]
	_, known := ix.outs[txid+":0"]
	ix.mu.RUnlock()
	var q *wrapRequest
	if dep != nil {
		q = w.requestFor(dep.Sats)
	}

	// The first registration of a txid stands, whoever made it (this explorer, or the operator by hand).
	owner, err := pendingGet(w.set.PendingFile, txid)
	if err != nil {
		log.Printf("Wrap: the bridge's pending file can't be read: %v", err)
		return http.StatusServiceUnavailable, "The server can't read the bridge's list of deposits right now. Please try again later.", nil
	}
	if owner != "" {
		if q != nil && q.Txid == "" && strings.EqualFold(owner, q.EVM) {
			q.Txid = txid // registered, but the explorer stopped before saving that
			if err := w.save(); err != nil {
				log.Printf("Wrap: request %s not saved as paid: %v", q.ID[:8], err)
			}
		}
		if evm != "" && strings.EqualFold(owner, evm) {
			return http.StatusConflict, "This deposit is already registered, to this address. The bridge mints the wFIERC once the deposit has enough confirmations.", q
		}
		return http.StatusConflict, "This deposit is already registered to another address. A registration is never changed.", nil
	}
	switch {
	case dep == nil && known:
		return http.StatusBadRequest, "This transaction doesn't pay the bridge's address " + w.set.Custodian + ".", nil
	case dep == nil:
		return http.StatusNotFound, "", nil
	case dep.Coinbase:
		return http.StatusBadRequest, "This is a block reward, not a deposit.", nil
	case dep.Payout:
		return http.StatusBadRequest, "This transaction spends the bridge's own coins, so it isn't a deposit.", nil
	case q == nil:
		return http.StatusNotFound, "No wrap request asked for exactly " + formatFIRC(dep.Sats) + " FIRC. A deposit is matched to its request by its exact amount; please contact the bridge operator about this one.", nil
	case evm != "" && !strings.EqualFold(evm, q.EVM):
		return http.StatusForbidden, "This deposit paid a wrap request for another address. It can only be registered to the address given when the wrap was asked for.", nil
	case q.Txid != "":
		return http.StatusConflict, "The wrap request for " + formatFIRC(q.Sats) + " FIRC was already paid, by transaction " + q.Txid + ". Please contact the bridge operator about this second payment.", nil
	case dep.Height <= q.Height:
		return http.StatusConflict, "This payment is older than the wrap request for its amount, so it isn't for it. Please contact the bridge operator.", nil
	case dep.Time > q.Expires+int64(wrapGrace/time.Second):
		return http.StatusConflict, "This payment came after its wrap request had expired. Please contact the bridge operator.", nil
	}
	if _, err := pendingAdd(w.set.PendingFile, txid, q.EVM); err != nil {
		if errors.Is(err, errAlreadyRegistered) {
			return http.StatusConflict, "This deposit is already registered. A registration is never changed.", nil
		}
		log.Printf("Wrap: deposit %s not written to the bridge's pending file: %v", txid, err)
		return http.StatusServiceUnavailable, "The server couldn't record this deposit for the bridge right now. It is tried again by itself; your deposit is safe.", nil
	}
	q.Txid = txid
	if err := w.save(); err != nil {
		log.Printf("Wrap: request %s not saved as paid (the pending file has it, so the next run does it): %v", q.ID[:8], err)
	}
	log.Printf("Wrap: deposit %s (%s FIRC) registered to %s", txid, formatFIRC(dep.Sats), q.EVM)
	return http.StatusOK, "", q
}

// autoRegister registers the payments of requests that are in blocks, so nobody has to paste a txid.
// The explorer runs it every 15 seconds.
func (w *wrapAPI) autoRegister() {
	if w.off() != "" {
		return
	}
	w.reqMu.Lock()
	defer w.reqMu.Unlock()
	low := math.MaxInt
	for _, q := range w.requests {
		if q.Txid == "" && q.Height < low {
			low = q.Height
		}
	}
	if low == math.MaxInt {
		return
	}
	w.s.ix.mu.RLock()
	found := w.custodyTxs(low)
	w.s.ix.mu.RUnlock()
	deps := make([]*wrapDeposit, 0, len(found))
	for _, d := range found {
		deps = append(deps, d)
	}
	sort.Slice(deps, func(i, j int) bool { // the first payment of a request is the one registered
		if deps[i].Height != deps[j].Height {
			return deps[i].Height < deps[j].Height
		}
		return deps[i].Txid < deps[j].Txid
	})
	for _, d := range deps {
		q := w.requestFor(d.Sats)
		if q == nil || q.Txid != "" || d.Coinbase || d.Payout {
			continue
		}
		if _, msg, _ := w.registerLocked(d.Txid, ""); q.Txid == "" && w.noted[d.Txid] != msg {
			w.noted[d.Txid] = msg
			log.Printf("Wrap: deposit %s (%s FIRC) not registered: %s", d.Txid, formatFIRC(d.Sats), msg)
		}
	}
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

// fetchTotalSupply asks BSC for the contract's totalSupply() (selector 0x18160ddd).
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
			writeErr(rw, http.StatusBadGateway, "bsc rpc error")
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
		"wfirc": float64(sats) / 1e8,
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
		"bsc_chain_id":     "56",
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
