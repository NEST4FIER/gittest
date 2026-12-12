package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"log"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"regexp"
	"runtime"
	"sort"
	"strconv"
	"strings"
	"sync"
	"sync/atomic"
	"testing"
	"time"
)

const (
	testCustodian = "firc1ql00f5dqvxenlrlelme62q3pglerff2yy3mncyp"
	testContract  = "0x80dF93531922dc14e9cb1C8197c112A73D8fb0E0"
	victim2EVM    = "0xde709f2102306220921060314715629080e2fb77"
)

// ---------- a small blockchain: the explorer's real index, and a fake node in front of it ----------

type testChain struct {
	t       *testing.T
	ix      *index
	start   int64         // time of block 0
	times   map[int]int64 // block times set by a test
	miner   string        // where block rewards go
	blocks  []chainBlock  // the node's chain, as mine and reorg made it
	reorgs  int
	mu      sync.Mutex    // guards mempool, the switches and calls below
	mempool map[string]tx // unconfirmed transactions

	nodeAhead bool           // the node has a block the explorer can't read yet
	nodeDown  bool           // the node doesn't answer
	syncing   bool           // the node is still in its initial download of the chain
	behind    bool           // the node knows of a newer block (its header) that it hasn't got yet
	peers     int            // other nodes the node is connected to
	calls     map[string]int // RPC calls the node answered, by method
}

type chainBlock struct {
	hash     string
	coinbase string // its coinbase's txid
	time     int64
	miner    string
	txs      []tx // after the coinbase
}

func newTestChain(t *testing.T, clock time.Time) *testChain {
	c := &testChain{t: t, ix: newIndex(), start: clock.Unix() - 3600, times: map[int]int64{}, mempool: map[string]tx{},
		miner: "firc1qminer", peers: 8, calls: map[string]int{}}
	c.mine() // block 0
	return c
}

func firc(sats int64) json.Number {
	return json.Number(strconv.FormatFloat(float64(sats)/1e8, 'f', 8, 64))
}

func txid(n int) string { return fmt.Sprintf("%064x", n) }

// mine adds a block (a coinbase to a miner, then txs) and returns its height.
func (c *testChain) mine(txs ...tx) int {
	c.ix.mu.Lock()
	defer c.ix.mu.Unlock()
	h := c.addLocked(txs)
	c.mu.Lock()
	for _, t := range txs {
		delete(c.mempool, t.Txid)
	}
	c.mu.Unlock()
	return h
}

// addLocked puts a block on the chain. The caller holds ix.mu.
func (c *testChain) addLocked(txs []tx) int {
	h := len(c.ix.blocks)
	series := 0x100000 * c.reorgs // blocks mined after a reorg get hashes (and coinbases) of their own
	b := chainBlock{hash: txid(0xb10c000 + series + h), coinbase: txid(0xc0b0000 + series + h),
		time: c.start + int64(h)*150, miner: c.miner, txs: txs}
	if t, ok := c.times[h]; ok {
		b.time = t
	}
	c.indexLocked(h, b)
	c.blocks = append(c.blocks, b)
	return h
}

func (c *testChain) indexLocked(h int, b chainBlock) {
	cb := tx{Txid: b.coinbase, Vin: []vin{{Coinbase: "01"}},
		Vout: []vout{{Value: firc(50 * satsPerFIRC), N: 0, SPK: scriptPubKey{Address: b.miner}}}}
	c.ix.addBlock(&block{Hash: b.hash, Height: h, Time: b.time, NTx: 1 + len(b.txs), Tx: append([]tx{cb}, b.txs...)})
}

// reorg replaces the blocks from height `from` on with new ones, one for each list of transactions,
// the way the explorer sees it once it has rebuilt its index (sync rebuilds it on a reorg).
// Transactions of the old blocks that aren't in the new ones are gone (double-spent).
func (c *testChain) reorg(from int, blocks ...[]tx) {
	c.ix.mu.Lock()
	defer c.ix.mu.Unlock()
	kept := c.blocks[:from]
	c.reorgs++
	c.blocks = nil
	fresh := newIndex()
	c.ix.blocks, c.ix.outs, c.ix.addrs, c.ix.supply = fresh.blocks, fresh.outs, fresh.addrs, 0
	for h, b := range kept {
		c.indexLocked(h, b)
		c.blocks = append(c.blocks, b)
	}
	for _, txs := range blocks {
		c.addLocked(txs)
	}
}

// height is the newest block's height.
func (c *testChain) height() int {
	c.ix.mu.RLock()
	defer c.ix.mu.RUnlock()
	return len(c.ix.blocks) - 1
}

func (c *testChain) send(t tx) {
	c.mu.Lock()
	c.mempool[t.Txid] = t
	c.mu.Unlock()
}

func (c *testChain) called(method string) int {
	c.mu.Lock()
	defer c.mu.Unlock()
	return c.calls[method]
}

// payment: someone pays the custodian address these amounts (one output each), with change elsewhere.
func payment(id string, toCustodian ...int64) tx {
	t := tx{Txid: id, Vin: []vin{{Txid: strings.Repeat("ee", 32), Vout: 7}}}
	for i, s := range toCustodian {
		t.Vout = append(t.Vout, vout{Value: firc(s), N: i, SPK: scriptPubKey{Type: "witness_v0_keyhash", Address: testCustodian}})
	}
	t.Vout = append(t.Vout, vout{Value: firc(99_000_000), N: len(toCustodian), SPK: scriptPubKey{Type: "witness_v0_keyhash", Address: "firc1qsomeoneschange"}})
	return t
}

// node answers the RPC calls the explorer makes, from the test chain.
func (c *testChain) node() *httptest.Server {
	return httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter, r *http.Request) {
		var req struct {
			Method string            `json:"method"`
			Params []json.RawMessage `json:"params"`
		}
		json.NewDecoder(r.Body).Decode(&req)
		reply := func(v interface{}) { json.NewEncoder(rw).Encode(map[string]interface{}{"result": v, "error": nil}) }
		fail := func(code int, msg string) {
			json.NewEncoder(rw).Encode(map[string]interface{}{"result": nil, "error": map[string]interface{}{"code": code, "message": msg}})
		}
		param := func(i int) string {
			var s string
			if i < len(req.Params) {
				json.Unmarshal(req.Params[i], &s)
			}
			return s
		}
		c.mu.Lock()
		defer c.mu.Unlock()
		if c.nodeDown {
			rw.WriteHeader(500)
			return
		}
		c.calls[req.Method]++
		c.ix.mu.RLock()
		n := len(c.ix.blocks)
		tip := c.ix.blocks[n-1].Hash
		hashes := make([]string, n)
		for i, b := range c.ix.blocks {
			hashes[i] = b.Hash
		}
		c.ix.mu.RUnlock()
		switch req.Method {
		case "getbestblockhash":
			if c.nodeAhead {
				tip = txid(0xfeed)
			}
			reply(tip)
		case "getblockcount":
			if c.nodeAhead {
				n++
			}
			reply(n - 1)
		case "getblockchaininfo":
			headers := n - 1
			if c.nodeAhead || c.behind {
				headers++
			}
			blocks := n - 1
			if c.nodeAhead {
				blocks++
			}
			reply(map[string]interface{}{"blocks": blocks, "headers": headers, "bestblockhash": tip, "initialblockdownload": c.syncing})
		case "getconnectioncount":
			reply(c.peers)
		case "getblockhash":
			var h int
			json.Unmarshal(req.Params[0], &h)
			if h < len(hashes) {
				reply(hashes[h])
			} else {
				fail(-8, "Block height out of range")
			}
		case "getrawmempool":
			ids := []string{}
			for id := range c.mempool {
				ids = append(ids, id)
			}
			reply(ids)
		case "getrawtransaction":
			if t, ok := c.mempool[param(0)]; ok {
				reply(t)
			} else {
				fail(-5, "No such mempool or blockchain transaction")
			}
		case "getmempoolentry":
			if _, ok := c.mempool[param(0)]; ok {
				reply(map[string]interface{}{"vsize": 141, "time": c.start})
			} else {
				fail(-5, "Transaction not in mempool")
			}
		default:
			fail(-32601, "Method not found")
		}
	}))
}

// ---------- the wrap API under test ----------

type wrapTest struct {
	t      *testing.T
	chain  *testChain
	clock  time.Time
	s      *server
	w      *wrapAPI
	mux    *http.ServeMux
	set    wrapSettings
	tags   []int64 // tags handed out next, before random ones
	origin string  // the Origin a browser sends: the website's wrap page
}

const testWebsite = "https://nest4fier.github.io"

func newWrapTest(t *testing.T) *wrapTest {
	clock := time.Unix(1_800_000_000, 0)
	c := newTestChain(t, clock)
	node := c.node()
	t.Cleanup(node.Close)
	dir := t.TempDir()
	wt := &wrapTest{t: t, chain: c, clock: clock, origin: testWebsite,
		s: &server{rpc: &rpcClient{url: node.URL + "/", http: node.Client()}, ix: c.ix},
		set: wrapSettings{Contract: testContract, Custodian: testCustodian, Origins: []string{testWebsite},
			PendingFile: filepath.Join(dir, "wrap-pending.json"), RequestFile: filepath.Join(dir, "wrap-requests.json")}}
	wt.restart()
	return wt
}

// restart starts the wrap API afresh from its files, like the explorer does after a restart.
func (wt *wrapTest) restart() {
	wt.w = newWrapAPI(wt.s, wt.set)
	wt.w.now = func() time.Time { return wt.clock }
	wt.w.randTag = func() int64 {
		if len(wt.tags) > 0 {
			tag := wt.tags[0]
			wt.tags = wt.tags[1:]
			return tag
		}
		return wrapRandomTag()
	}
	wt.mux = http.NewServeMux()
	wt.w.routes(wt.mux)
}

// captureLog collects what the explorer logs while a test runs.
func captureLog(t *testing.T) *bytes.Buffer {
	var buf bytes.Buffer
	var mu sync.Mutex
	log.SetOutput(writerFunc(func(p []byte) (int, error) {
		mu.Lock()
		defer mu.Unlock()
		return buf.Write(p)
	}))
	t.Cleanup(func() { log.SetOutput(os.Stderr) })
	return &buf
}

type writerFunc func([]byte) (int, error)

func (f writerFunc) Write(p []byte) (int, error) { return f(p) }

type wrapReply struct {
	ID            string `json:"id"`
	EVM           string `json:"evm_address"`
	Amount        string `json:"amount"`
	Sats          int64  `json:"amount_sats"`
	Custodian     string `json:"fiercoin_address"`
	URI           string `json:"payment_uri"`
	Expires       int64  `json:"expires"`
	Status        string `json:"status"`
	Txid          string `json:"txid"`
	Confirmations int    `json:"confirmations"`
	Error         string `json:"error"`
}

// raw sends a request as it reaches the explorer behind Caddy, from ip, with this Origin ("" for
// none: a program that isn't a browser).
func (wt *wrapTest) raw(method, path, ip, origin string, body interface{}) *httptest.ResponseRecorder {
	wt.t.Helper()
	var rd *bytes.Reader
	switch b := body.(type) {
	case nil:
		rd = bytes.NewReader(nil)
	case string:
		rd = bytes.NewReader([]byte(b))
	default:
		j, _ := json.Marshal(b)
		rd = bytes.NewReader(j)
	}
	req := httptest.NewRequest(method, path, rd)
	req.Host = "explorer.example"
	req.RemoteAddr = "127.0.0.1:4444" // behind Caddy
	req.Header.Set("X-Forwarded-For", ip)
	if origin != "" {
		req.Header.Set("Origin", origin)
	}
	rec := httptest.NewRecorder()
	wt.mux.ServeHTTP(rec, req)
	return rec
}

// call sends a request from the website's page (in a browser, from wt.origin).
func (wt *wrapTest) call(method, path, ip string, body interface{}) (int, wrapReply) {
	wt.t.Helper()
	rec := wt.raw(method, path, ip, wt.origin, body)
	want := "*" // anyone may read what GET answers
	if method != "GET" && wt.origin != "" {
		want = wt.origin // only the website may post
	}
	if got := rec.Header().Get("Access-Control-Allow-Origin"); got != want {
		wt.t.Errorf("%s %s: Access-Control-Allow-Origin %q, want %q", method, path, got, want)
	}
	var out wrapReply
	if rec.Code != 204 {
		if err := json.Unmarshal(rec.Body.Bytes(), &out); err != nil {
			wt.t.Fatalf("%s %s: reply is not JSON: %q", method, path, rec.Body.String())
		}
	}
	return rec.Code, out
}

func (wt *wrapTest) ask(ip, evm, amount string) (int, wrapReply) {
	wt.t.Helper()
	return wt.call("POST", "/api/wrap/request", ip, map[string]string{"evm_address": evm, "amount": amount})
}

func (wt *wrapTest) mustAsk(ip, evm, amount string) wrapReply {
	wt.t.Helper()
	code, r := wt.ask(ip, evm, amount)
	if code != 200 {
		wt.t.Fatalf("wrap request for %s FIRC to %s: %d %s", amount, evm, code, r.Error)
	}
	return r
}

func (wt *wrapTest) register(ip, tx, evm string) (int, wrapReply) {
	wt.t.Helper()
	return wt.call("POST", "/api/wrap/pending", ip, map[string]string{"txid": tx, "evm_address": evm})
}

func (wt *wrapTest) status(id string) (int, wrapReply) {
	wt.t.Helper()
	return wt.call("GET", "/api/wrap/request?id="+id, "203.0.113.9", nil)
}

func (wt *wrapTest) pending() map[string]string {
	wt.t.Helper()
	if _, err := os.Stat(wt.set.PendingFile); os.IsNotExist(err) {
		return map[string]string{}
	}
	return readPendingFile(wt.t, wt.set.PendingFile)
}

// ---------- asking for a wrap ----------

// The deposit amount is the amount asked for (to 0.01 FIRC) plus a tag in the last six decimals.
func TestWrapRequestTagsTheAmount(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	if r.Amount != "12.50731942" || r.Sats != 1250731942 || r.EVM != victimEVM || r.Custodian != testCustodian ||
		r.Status != "waiting" || r.Expires != wt.clock.Add(24*time.Hour).Unix() || len(r.ID) != 32 ||
		r.URI != "fiercoin:"+testCustodian+"?amount=12.50731942" {
		t.Fatalf("reply %+v", r)
	}
	if code, s := wt.status(r.ID); code != 200 || s.Amount != "12.50731942" || s.Status != "waiting" || s.EVM != victimEVM {
		t.Fatalf("status %d %+v", code, s)
	}
	if runtime.GOOS != "windows" {
		if st, err := os.Stat(wt.set.RequestFile); err != nil || st.Mode().Perm() != 0o600 {
			t.Fatalf("requests file: %v %v", st, err)
		}
	}
	if b, _ := os.ReadFile(wt.set.RequestFile); !bytes.Contains(b, []byte(r.ID)) || !bytes.Contains(b, []byte("1250731942")) {
		t.Fatalf("the request isn't on disk when the answer goes out:\n%s", b)
	}

	// The same tag again: that amount is taken by the open request, so another one is used.
	wt.tags = []int64{731942, 5}
	if r2 := wt.mustAsk("198.51.100.2", victim2EVM, "12.5"); r2.Amount != "12.50000005" {
		t.Fatalf("second request got %s", r2.Amount)
	}
	// Only whole hundredths of a FIRC are kept from the amount asked for.
	wt.tags = []int64{1}
	if r3 := wt.mustAsk("198.51.100.3", victimEVM, "12.349"); r3.Amount != "12.34000001" {
		t.Fatalf("12.349 FIRC became %s", r3.Amount)
	}
	// A tag never ends in 0: a wallet that rounds the amount can't land on another request's amount.
	wt.tags = []int64{730000, 10, 0, 1_000_000, 7}
	if r4 := wt.mustAsk("198.51.100.4", victimEVM, "4"); r4.Amount != "4.00000007" {
		t.Fatalf("got %s", r4.Amount)
	}
}

// Amounts handed out are at least 0.001 FIRC apart. A payment that misses its amount by a little (a
// wallet that took the fee out of it, a wrong digit among the last five) then never lands on someone
// else's request: it isn't registered, and the operator sees it in the log. And nobody can hold more
// than a few amounts near any one amount, however many requests they make.
func TestWrapAmountsAreFarApart(t *testing.T) {
	const apart = 100_000 // 0.001 FIRC
	wt := newWrapTest(t)
	logs := captureLog(t)
	wt.tags = []int64{717842, 731942}
	other := wt.mustAsk("203.0.113.66", attackerEVM, "12.5")
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	if d := r.Sats - other.Sats; d < apart && d > -apart {
		t.Fatalf("%s and %s FIRC are only %d sats apart", r.Amount, other.Amount, d)
	}
	short := txid(0x5f)
	wt.chain.mine(payment(short, r.Sats-14_100)) // the depositor's wallet took a 0.000141 FIRC fee out of it
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 0 {
		t.Fatalf("a payment short by its fee was registered: %v", m)
	}
	if !regexp.MustCompile(`deposit ` + short + ` \(.*\) is not registered`).MatchString(logs.String()) {
		t.Errorf("not logged for the operator:\n%s", logs)
	}

	// Many requests for one amount: all far apart, at most 0.1 FIRC above the amount asked for.
	wt.w.perIP, wt.w.maxOpen = 100, 1000
	amounts := []int64{}
	for i := 0; i < 30; i++ {
		amounts = append(amounts, wt.mustAsk(fmt.Sprintf("198.51.100.%d", 10+i), victimEVM, "100").Sats)
	}
	sort.Slice(amounts, func(i, j int) bool { return amounts[i] < amounts[j] })
	for i, a := range amounts {
		if a < 100*satsPerFIRC || a >= 100*satsPerFIRC+10*wrapTagSpan {
			t.Errorf("asked for 100 FIRC, got %s", formatFIRC(a))
		}
		if i > 0 && a-amounts[i-1] < apart {
			t.Errorf("%s and %s FIRC are only %d sats apart", formatFIRC(amounts[i-1]), formatFIRC(a), a-amounts[i-1])
		}
	}
}

// Only requests still waiting for their payments keep new amounts away from theirs: otherwise a day's
// worth of requests could block an amount for the whole month the explorer keeps them. Their exact
// amounts are still never handed out again.
func TestWrapOldRequestsDoNotCrowdAnAmount(t *testing.T) {
	wt := newWrapTest(t)
	logs := captureLog(t)
	wt.w.perIP = 1000
	old := map[int64]bool{}
	for b := 0; b < wrapNextBases; b++ { // 100.00 to 100.09: every amount tried for "100"
		for k := int64(0); k < 10; k++ {
			wt.tags = []int64{1 + k*wrapApart}
			old[wt.mustAsk("203.0.113.66", attackerEVM, fmt.Sprintf("100.0%d", b)).Sats] = true
		}
	}
	if code, r := wt.ask("198.51.100.1", victimEVM, "100"); code != 503 || r.Amount != "" {
		t.Fatalf("every amount near 100 FIRC has a request waiting for its payment: %d %+v", code, r)
	}
	if !strings.Contains(logs.String(), "Wrap request refused: no free amount near 100.00000000 FIRC") {
		t.Errorf("not logged:\n%s", logs)
	}

	wt.clock = wt.clock.Add(wrapOpenFor + time.Second) // they were never paid, and are past their day
	wt.tags = []int64{1, 400_001 + 1410}               // 100.00000001 is one of theirs; the next is 0.0000141 above one
	r := wt.mustAsk("198.51.100.1", victimEVM, "100")
	if r.Sats != 100*satsPerFIRC+401_411 {
		t.Errorf("got %s FIRC, want 100.00401411", r.Amount)
	}
	if old[r.Sats] {
		t.Errorf("%s FIRC was handed out again", r.Amount)
	}
}

// A request is never given an amount that a transaction has already paid to the custodian address,
// in a block or waiting in the mempool: a deposit made without a request can't be claimed with one.
func TestWrapRequestNeverGetsAnAmountAlreadyPaid(t *testing.T) {
	wt := newWrapTest(t)
	wt.chain.mine(payment(txid(1), 1250731942))                // a deposit sent straight to the address
	wt.chain.mine(payment(txid(2), 1_200_000_000, 50_000_042)) // one transaction, two outputs: 12.50000042 in all
	wt.chain.send(payment(txid(3), 1250000005))                // still in the mempool
	wt.tags = []int64{731942, 42, 5, 99}
	if r := wt.mustAsk("198.51.100.1", attackerEVM, "12.5"); r.Amount != "12.50000099" {
		t.Fatalf("got %s, an amount already paid", r.Amount)
	}
}

func TestWrapRequestBadInput(t *testing.T) {
	wt := newWrapTest(t)
	for _, c := range []struct {
		why  string
		body interface{}
	}{
		{"not JSON", `{"evm_address":`},
		{"no address", map[string]string{"amount": "5"}},
		{"address without its checksum", map[string]string{"evm_address": strings.ToLower(victimEVM), "amount": "5"}},
		{"address with a typo", map[string]string{"evm_address": "0xa1B2c3d4E5f60718293a4B5C6d7E8F9012345679", "amount": "5"}},
		{"the WFIRC contract itself", map[string]string{"evm_address": testContract, "amount": "5"}},
		{"a FierCoin address", map[string]string{"evm_address": testCustodian, "amount": "5"}},
		{"no amount", map[string]string{"evm_address": victimEVM}},
		{"amount not a number", map[string]string{"evm_address": victimEVM, "amount": "five"}},
		{"amount with 9 decimals", map[string]string{"evm_address": victimEVM, "amount": "5.000000001"}},
		{"less than 1 FIRC", map[string]string{"evm_address": victimEVM, "amount": "0.999"}},
		{"negative", map[string]string{"evm_address": victimEVM, "amount": "-5"}},
	} {
		if code, r := wt.call("POST", "/api/wrap/request", "198.51.100.1", c.body); code != 400 || r.Error == "" {
			t.Errorf("%s: %d %+v, want 400 with a message", c.why, code, r)
		}
	}
	if code, _ := wt.call("GET", "/api/wrap/request?id="+strings.Repeat("0", 32), "198.51.100.1", nil); code != 404 {
		t.Errorf("status of an unknown request: %d", code)
	}
	if code, _ := wt.call("DELETE", "/api/wrap/request", "198.51.100.1", nil); code != 405 {
		t.Errorf("DELETE: %d", code)
	}
	if code, _ := wt.call("OPTIONS", "/api/wrap/request", "198.51.100.1", nil); code != 204 {
		t.Errorf("CORS preflight: %d", code)
	}
	if _, err := os.Stat(wt.set.RequestFile); !os.IsNotExist(err) {
		t.Error("a refused request was saved")
	}
}

func TestWrapRequestLimits(t *testing.T) {
	wt := newWrapTest(t)
	wt.w.perIP, wt.w.maxOpen = 3, 5
	for i := 0; i < 3; i++ {
		wt.mustAsk("198.51.100.1", victimEVM, "2")
	}
	if code, r := wt.ask("198.51.100.1", victimEVM, "2"); code != 429 || r.Error == "" {
		t.Fatalf("4th request from one connection: %d %+v", code, r)
	}
	wt.mustAsk("198.51.100.2", victimEVM, "2")
	wt.mustAsk("198.51.100.3", victimEVM, "2")
	if code, _ := wt.ask("198.51.100.4", victimEVM, "2"); code != 503 {
		t.Fatalf("6th open request: %d", code)
	}
	// A day later the connection may ask again; requests no longer open don't count.
	wt.clock = wt.clock.Add(25 * time.Hour)
	wt.mustAsk("198.51.100.1", victimEVM, "2")
}

// One home or phone gets a whole IPv6 /64, so its addresses count as one connection.
func TestWrapIPv6NetworkCountsAsOneConnection(t *testing.T) {
	wt := newWrapTest(t)
	wt.w.perIP = 2
	wt.mustAsk("2001:db8:aa:1::1", victimEVM, "2")
	wt.mustAsk("2001:db8:aa:1:ffff:ffff:ffff:fffe", victimEVM, "2")
	if code, _ := wt.ask("2001:db8:aa:1:1234::5", victimEVM, "2"); code != 429 {
		t.Fatalf("3rd request from one /64: %d", code)
	}
	wt.mustAsk("2001:db8:aa:2::1", victimEVM, "2") // another /64
	wt.mustAsk("198.51.100.7", victimEVM, "2")
}

// Requests from one connection that arrive together are counted before the node is asked anything
// (searching its mempool costs it work). A request the server couldn't answer doesn't count.
func TestWrapRequestLimitComesFirst(t *testing.T) {
	wt := newWrapTest(t)
	wt.w.perIP = 3
	var wg sync.WaitGroup
	var ok atomic.Int64
	for i := 0; i < 20; i++ {
		wg.Add(1)
		go func() {
			defer wg.Done()
			rec := wt.raw("POST", "/api/wrap/request", "198.51.100.1", testWebsite, map[string]string{"evm_address": victimEVM, "amount": "2"})
			switch rec.Code {
			case 200:
				ok.Add(1)
			case 429:
			default:
				t.Errorf("%d %s", rec.Code, rec.Body)
			}
		}()
	}
	wg.Wait()
	if ok.Load() != 3 {
		t.Fatalf("%d requests answered, want 3", ok.Load())
	}
	if n := wt.chain.called("getrawmempool"); n != 3 {
		t.Fatalf("the mempool was searched %d times for 3 requests", n)
	}

	wt.chain.nodeAhead = true
	for i := 0; i < 5; i++ {
		if code, _ := wt.ask("198.51.100.2", victimEVM, "2"); code != 503 {
			t.Fatalf("request while the explorer is behind: %d", code)
		}
	}
	wt.chain.nodeAhead = false
	for i := 0; i < 3; i++ {
		wt.mustAsk("198.51.100.2", victimEVM, "2")
	}
}

// Registering by txid is limited too: the explorer registers payments by itself, so the page seldom
// needs it.
func TestWrapRegistrationsAreLimited(t *testing.T) {
	wt := newWrapTest(t)
	for i := 0; i < wrapRegPerHour; i++ {
		if code, _ := wt.register("198.51.100.1", txid(0x404), victimEVM); code != 404 {
			t.Fatalf("registration %d: %d", i+1, code)
		}
	}
	if code, r := wt.register("198.51.100.1", txid(0x404), victimEVM); code != 429 || r.Error == "" {
		t.Fatalf("registration %d from one connection in an hour: %d %+v", wrapRegPerHour+1, code, r)
	}
	if code, _ := wt.register("198.51.100.2", txid(0x404), victimEVM); code != 404 {
		t.Fatalf("another connection: %d", code)
	}
	wt.clock = wt.clock.Add(61 * time.Minute)
	if code, _ := wt.register("198.51.100.1", txid(0x404), victimEVM); code != 404 {
		t.Fatalf("an hour later: %d", code)
	}
}

// A page on another website can't make its visitors' browsers ask for wraps (each visitor would be
// a connection of its own, so together they could fill the list of waiting wraps), or register
// deposits. The website's wrap page and the explorer's own copy of it can, and so can programs that
// aren't browsers (they send no Origin). Anyone may read what GET answers.
func TestWrapOnlyTheWebsiteMayPost(t *testing.T) {
	wt := newWrapTest(t)
	ask := map[string]string{"evm_address": victimEVM, "amount": "5"}
	for _, origin := range []string{"https://evil.example", "null", "https://nest4fier.github.io.evil.example", "http://nest4fier.github.io"} {
		for _, rec := range []*httptest.ResponseRecorder{
			wt.raw("POST", "/api/wrap/request", "198.51.100.1", origin, ask),
			wt.raw("POST", "/api/wrap/pending", "198.51.100.1", origin, map[string]string{"txid": txid(1), "evm_address": victimEVM}),
			wt.raw("OPTIONS", "/api/wrap/request", "198.51.100.1", origin, nil),
		} {
			if rec.Code != 403 || rec.Header().Get("Access-Control-Allow-Origin") != "" {
				t.Errorf("from %s: %d, Access-Control-Allow-Origin %q", origin, rec.Code, rec.Header().Get("Access-Control-Allow-Origin"))
			}
		}
	}
	if _, err := os.Stat(wt.set.RequestFile); !os.IsNotExist(err) {
		t.Fatal("a refused request was saved")
	}
	for i, origin := range []string{testWebsite, "https://explorer.example", "http://explorer.example", ""} {
		rec := wt.raw("POST", "/api/wrap/request", fmt.Sprintf("198.51.100.%d", 10+i), origin, ask)
		if rec.Code != 200 || rec.Header().Get("Access-Control-Allow-Origin") != origin {
			t.Errorf("from %q: %d, Access-Control-Allow-Origin %q", origin, rec.Code, rec.Header().Get("Access-Control-Allow-Origin"))
		}
	}
	pre := wt.raw("OPTIONS", "/api/wrap/pending", "198.51.100.1", testWebsite, nil)
	if pre.Code != 204 || pre.Header().Get("Access-Control-Allow-Origin") != testWebsite ||
		!strings.Contains(pre.Header().Get("Access-Control-Allow-Headers"), "Content-Type") {
		t.Errorf("preflight from the website: %d %v", pre.Code, pre.Header())
	}
	for _, path := range []string{"/api/wrap/custodian", "/api/wrap/request?id=" + strings.Repeat("0", 32)} {
		if rec := wt.raw("GET", path, "198.51.100.1", "https://evil.example", nil); rec.Code == 403 ||
			rec.Header().Get("Access-Control-Allow-Origin") != "*" {
			t.Errorf("GET %s from another website: %d %v", path, rec.Code, rec.Header())
		}
	}
}

func TestWrapSettingsFromTheEnvironment(t *testing.T) {
	t.Setenv("WFIRC_CONTRACT_ADDRESS", testContract)
	t.Setenv("CUSTODIAN_FIRC_ADDR", testCustodian)
	t.Setenv("PENDING_FILE", "/var/lib/fiercoin-wrap/wrap-pending.json")
	t.Setenv("WRAP_ORIGINS", "")
	t.Setenv("WRAP_MAX_WAITING", "")
	dir := t.TempDir()
	set := wrapSettingsFromEnv(dir)
	if set.Contract != testContract || set.Custodian != testCustodian || set.PendingFile != "/var/lib/fiercoin-wrap/wrap-pending.json" ||
		set.RequestFile != filepath.Join(dir, "wrap-requests.json") || strings.Join(set.Origins, " ") != "https://nest4fier.github.io" {
		t.Fatalf("settings %+v", set)
	}
	if w := newWrapAPI(nil, set); w.maxOpen != wrapMaxOpen {
		t.Fatalf("waiting limit %d", w.maxOpen)
	}
	t.Setenv("WRAP_ORIGINS", " https://example.org/ ,https://www.example.org,")
	t.Setenv("WRAP_MAX_WAITING", "5000")
	set = wrapSettingsFromEnv(dir)
	if strings.Join(set.Origins, " ") != "https://example.org https://www.example.org" {
		t.Fatalf("origins %q", set.Origins)
	}
	if w := newWrapAPI(nil, set); w.maxOpen != 5000 {
		t.Fatalf("waiting limit %d", w.maxOpen)
	}
	t.Setenv("WRAP_MAX_WAITING", "lots")
	if w := newWrapAPI(nil, wrapSettingsFromEnv(dir)); w.maxOpen != wrapMaxOpen {
		t.Fatalf("waiting limit %d", w.maxOpen)
	}
}

// Deposit details are only handed out when the deposit can be registered afterwards.
func TestWrapRequestIsRefusedWhenItCouldNotBeRegistered(t *testing.T) {
	wt := newWrapTest(t)
	check := func(why string, wantCode int) {
		t.Helper()
		if code, r := wt.ask("198.51.100.1", victimEVM, "5"); code != wantCode || r.Error == "" || r.Amount != "" {
			t.Errorf("%s: %d %+v, want %d and no deposit details", why, code, r, wantCode)
		}
		if _, err := os.Stat(wt.set.RequestFile); !os.IsNotExist(err) {
			t.Errorf("%s: the request was saved", why)
		}
	}
	wt.chain.nodeAhead = true
	check("the explorer has not read the newest block", 503)
	wt.chain.nodeAhead, wt.chain.nodeDown = false, true
	check("the node does not answer", 503)
	wt.chain.nodeDown, wt.chain.syncing = false, true
	check("the node is still downloading the chain", 503)
	wt.chain.syncing, wt.chain.behind = false, true
	check("the node knows of a block it hasn't got yet", 503)
	wt.chain.behind, wt.chain.peers = false, 0
	check("the node isn't connected to any other node", 503)
	wt.chain.peers = 8

	good := wt.set
	wt.set.PendingFile = filepath.Join(t.TempDir(), "no-such-folder", "wrap-pending.json")
	wt.restart()
	check("the pending file's folder is missing", 503)
	wt.set = good
	os.WriteFile(wt.set.PendingFile, []byte("{oops"), 0o600)
	wt.restart()
	check("the pending file is broken", 503)
	os.Remove(wt.set.PendingFile)

	wt.set.PendingFile = ""
	wt.restart()
	check("no PENDING_FILE", 503)
	if code, _ := wt.register("198.51.100.1", txid(1), victimEVM); code != 503 {
		t.Errorf("registration with no PENDING_FILE: %d", code)
	}
	if code, _ := wt.call("GET", "/api/wrap/custodian", "198.51.100.1", nil); code != 200 {
		t.Errorf("the custodian address is still shown: %d", code)
	}
}

// A refused request is logged at most once a minute, with how many more were refused since: while
// fiercoind is out of step, every request anyone makes would otherwise add a line to the log.
func TestWrapRefusalsAreLoggedOnceAMinute(t *testing.T) {
	wt := newWrapTest(t)
	logs := captureLog(t)
	wt.chain.peers = 0
	for i := 0; i < 50; i++ {
		if code, _ := wt.ask(fmt.Sprintf("198.51.100.%d", i), victimEVM, "5"); code != 503 {
			t.Fatalf("request %d: %d, want 503", i, code)
		}
	}
	if n := strings.Count(logs.String(), "Wrap request refused"); n != 1 {
		t.Fatalf("50 refused requests were logged %d times:\n%s", n, logs)
	}
	wt.clock = wt.clock.Add(time.Minute)
	wt.ask("198.51.100.99", victimEVM, "5")
	if n := strings.Count(logs.String(), "Wrap request refused"); n != 2 || !strings.Contains(logs.String(), "49 more") {
		t.Errorf("a minute later:\n%s", logs)
	}
}

// ---------- registering deposits ----------

func TestWrapRegistersThePaymentOfARequest(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	pay := txid(0xd1)
	wt.chain.mine(payment(pay, 1250731942))
	code, reg := wt.register("198.51.100.1", strings.ToUpper(pay), victimEVM)
	if code != 200 || reg.Txid != pay || reg.EVM != victimEVM || reg.Amount != "12.50731942" {
		t.Fatalf("register: %d %+v", code, reg)
	}
	if m := wt.pending(); len(m) != 1 || m[pay] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
	if code, s := wt.status(r.ID); code != 200 || s.Status != "registered" || s.Txid != pay || s.Confirmations != 1 {
		t.Fatalf("status %d %+v", code, s)
	}
	wt.chain.mine()
	wt.chain.mine()
	if _, s := wt.status(r.ID); s.Confirmations != 3 {
		t.Fatalf("confirmations %d, want 3", s.Confirmations)
	}
}

// A second registration of the same deposit is refused, whoever asks, and the file is not touched.
func TestWrapSecondRegistrationIsRefused(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	pay := txid(0xd1)
	wt.chain.mine(payment(pay, 1250731942))
	if code, r := wt.register("198.51.100.1", pay, victimEVM); code != 200 {
		t.Fatalf("first registration: %d %+v", code, r)
	}
	before, _ := os.ReadFile(wt.set.PendingFile)
	for _, c := range []struct{ tx, evm string }{{pay, victimEVM}, {pay, attackerEVM}, {strings.ToUpper(pay), attackerEVM}} {
		if code, r := wt.register("198.51.100.66", c.tx, c.evm); code != 409 || r.Error == "" {
			t.Errorf("second registration to %s: %d %+v, want 409", c.evm, code, r)
		}
	}
	if after, _ := os.ReadFile(wt.set.PendingFile); !bytes.Equal(before, after) {
		t.Fatalf("the pending file changed:\n%s\n->\n%s", before, after)
	}
}

// The attack: someone watching the custodian address sees a stranger's deposit and tries to register
// it to their own address before the depositor does. It must fail, and the depositor still gets it.
func TestWrapStrangerCannotClaimADeposit(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	mine := wt.mustAsk("198.51.100.1", victimEVM, "12.5") // the depositor asks first, on the website
	pay := txid(0xd1)

	wt.chain.send(payment(pay, 1250731942)) // the attacker sees it in the mempool ...
	if code, _ := wt.register("203.0.113.66", pay, attackerEVM); code == 200 {
		t.Fatal("an unconfirmed deposit was registered to the attacker")
	}
	wt.chain.mine(payment(pay, 1250731942)) // ... and again once it is in a block
	if code, r := wt.register("203.0.113.66", pay, attackerEVM); code != 403 || r.Error == "" {
		t.Fatalf("attacker's registration: %d %+v, want 403", code, r)
	}
	if m := wt.pending(); len(m) != 0 {
		t.Fatalf("the attacker's registration was written: %v", m)
	}

	// Nor can the attacker get a request of their own for that amount, or another one for it.
	wt.tags = []int64{731942, 42}
	theirs := wt.mustAsk("203.0.113.66", attackerEVM, "12.5")
	if theirs.Sats == 1250731942 {
		t.Fatal("the attacker was given the depositor's amount")
	}
	if code, _ := wt.register("203.0.113.66", pay, attackerEVM); code != 403 {
		t.Fatalf("attacker's registration with a request of their own: %d", code)
	}

	// The deposit is registered to the depositor, by the depositor or by the explorer itself.
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 1 || m[pay] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
	if _, s := wt.status(mine.ID); s.Status != "registered" || s.Txid != pay {
		t.Fatalf("depositor's request: %+v", s)
	}
	if code, _ := wt.register("203.0.113.66", pay, attackerEVM); code != 409 {
		t.Fatalf("attacker after the registration: %d", code)
	}
}

func TestWrapRefusesPaymentsThatDontMatch(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942, 5}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5") // 12.50731942
	r2 := wt.mustAsk("198.51.100.1", victim2EVM, "3")  // 3.00000005
	custodyCoin := txid(0xc1)
	wt.chain.mine(payment(custodyCoin, 2*satsPerFIRC)) // a deposit with no request (2 FIRC)

	check := func(why, tx, evm string, wantCode int) {
		t.Helper()
		if code, reply := wt.register("198.51.100.1", tx, evm); code != wantCode || reply.Error == "" {
			t.Errorf("%s: %d %+v, want %d with a message", why, code, reply, wantCode)
		}
	}
	check("bad txid", "xyz", victimEVM, 400)
	check("txid too short", strings.Repeat("a", 63), victimEVM, 400)
	check("address without checksum", custodyCoin, strings.ToLower(victimEVM), 400)
	check("unknown transaction", txid(0x404), victimEVM, 404)
	check("no request for that amount", custodyCoin, victimEVM, 404)

	// A payment out of the custodian address (a payout) whose change happens to be a requested amount.
	payout := tx{Txid: txid(0x9a), Vin: []vin{{Txid: custodyCoin, Vout: 0}},
		Vout: []vout{{Value: firc(49_268_058), N: 0, SPK: scriptPubKey{Address: "firc1quser"}},
			{Value: firc(1250731942), N: 1, SPK: scriptPubKey{Address: testCustodian}}}}
	wt.chain.mine(payout)
	check("a payout, not a deposit", payout.Txid, victimEVM, 400)

	// Mined coins sent straight to the custodian address are not a deposit either.
	wt.chain.miner = testCustodian
	coinbase := txid(0xc0b0000 + wt.chain.mine())
	wt.chain.miner = "firc1qminer"
	check("a block reward", coinbase, victimEVM, 400)

	// A payment that doesn't go to the custodian address at all.
	elsewhere := tx{Txid: txid(0xe15e), Vin: []vin{{Txid: strings.Repeat("ee", 32), Vout: 3}},
		Vout: []vout{{Value: firc(r.Sats), N: 0, SPK: scriptPubKey{Address: "firc1qsomeoneelse"}}}}
	wt.chain.mine(elsewhere)
	check("a payment to another address", elsewhere.Txid, victimEVM, 400)

	if _, s := wt.status(r2.ID); s.Status != "waiting" {
		t.Errorf("status of a request whose deposits were all refused: %+v", s)
	}

	// One request, two payments of its amount: only the first is registered.
	first, second := txid(0xf1), txid(0xf2)
	wt.chain.mine(payment(first, r.Sats))
	wt.chain.mine(payment(second, r.Sats))
	if code, reply := wt.register("198.51.100.1", first, victimEVM); code != 200 {
		t.Fatalf("first payment: %d %+v", code, reply)
	}
	check("a second payment of the same request", second, victimEVM, 409)
	if m := wt.pending(); len(m) != 1 || m[first] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
}

// A payment in a block from before the request was made isn't its payment: the explorer never hands
// out an amount already paid, so the payment is someone else's (the explorer missed it). Block times
// can be up to 2 hours off, so only a block more than 2 hours older than the request is refused.
func TestWrapRefusesADepositOlderThanItsRequest(t *testing.T) {
	wt := newWrapTest(t)
	logs := captureLog(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	old, ok := txid(0x01d), txid(0x0c)
	wt.chain.times[wt.chain.height()+1] = wt.clock.Add(-wrapGrace - time.Second).Unix()
	wt.chain.mine(payment(old, r.Sats)) // as if the explorer had missed it when it chose the amount
	if code, reply := wt.register("198.51.100.1", old, victimEVM); code != 409 || reply.Error == "" {
		t.Fatalf("register: %d %+v, want 409", code, reply)
	}
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 0 {
		t.Fatalf("pending file = %v", m)
	}
	if !regexp.MustCompile(`deposit ` + old + ` .* is not registered: .*before`).MatchString(logs.String()) {
		t.Errorf("the refused deposit wasn't logged:\n%s", logs)
	}
	wt.chain.times[wt.chain.height()+1] = wt.clock.Add(-wrapGrace).Unix()
	wt.chain.mine(payment(ok, r.Sats))
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 1 || m[ok] != victimEVM {
		t.Fatalf("a payment in a block 2 hours older than its request: pending file = %v", m)
	}
}

// A reorg can put the payment in a block at the height the explorer had reached when the request was
// made: it is still the request's payment.
func TestWrapRegistersAPaymentReorganizedIntoTheRequestsBlock(t *testing.T) {
	wt := newWrapTest(t)
	wt.chain.mine()
	tip := wt.chain.height() // the explorer is at this block when the request is made
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	pay := txid(0xd1)
	wt.chain.times[tip] = wt.clock.Unix() + 30
	wt.chain.reorg(tip, []tx{payment(pay, r.Sats)}) // that block is replaced by one with the payment
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 1 || m[pay] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
}

// A registered payment can drop out of the chain (a reorg), and a replacement for it be mined instead
// (a fee bump, or the depositor paying again). The replacement pays the same request, so it is
// registered to the same address. While a payment is in the chain, a second one is not.
func TestWrapRegistersAReplacementWhenThePaymentLeftTheChain(t *testing.T) {
	wt := newWrapTest(t)
	logs := captureLog(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	first, second, third := txid(0xf1), txid(0xf2), txid(0xf3)
	h := wt.chain.mine(payment(first, r.Sats))
	wt.w.autoRegister()
	if _, s := wt.status(r.ID); s.Status != "registered" || s.Txid != first || s.Confirmations != 1 {
		t.Fatalf("status %+v", s)
	}

	wt.chain.reorg(h, nil, nil) // the block is replaced, and the payment is gone (double-spent)
	if _, s := wt.status(r.ID); s.Status != "registered" || s.Txid != first || s.Confirmations != 0 {
		t.Fatalf("status of a payment that left the chain: %+v", s)
	}
	wt.chain.mine(payment(second, r.Sats))
	if code, _ := wt.register("203.0.113.66", second, attackerEVM); code != 403 {
		t.Fatalf("the replacement registered to someone else: %d", code)
	}
	if code, reply := wt.register("198.51.100.1", second, victimEVM); code != 200 {
		t.Fatalf("the replacement: %d %+v", code, reply)
	}
	if m := wt.pending(); len(m) != 2 || m[first] != victimEVM || m[second] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
	if _, s := wt.status(r.ID); s.Status != "registered" || s.Txid != second || s.Confirmations != 1 {
		t.Fatalf("status %+v", s)
	}
	if !strings.Contains(logs.String(), "isn't in the block chain any more") {
		t.Errorf("the replacement wasn't logged:\n%s", logs)
	}

	// The replacement is in the chain: another payment of the amount is a second payment.
	wt.chain.mine(payment(third, r.Sats))
	wt.w.autoRegister()
	if code, _ := wt.register("198.51.100.1", third, victimEVM); code != 409 {
		t.Fatalf("a second payment: %d", code)
	}
	if m := wt.pending(); len(m) != 2 {
		t.Fatalf("pending file = %v", m)
	}
}

// A replacement is only registered when the explorer has the node's newest block: while its index is
// being rebuilt, a payment missing from it may only not have been read yet.
func TestWrapNoReplacementWhileTheIndexIsBehind(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	first, second := txid(0xf1), txid(0xf2)
	h := wt.chain.mine(payment(first, r.Sats))
	wt.w.autoRegister()
	wt.chain.reorg(h, []tx{payment(second, r.Sats)})
	wt.chain.nodeAhead = true
	wt.w.autoRegister()
	if code, _ := wt.register("198.51.100.1", second, victimEVM); code != 409 {
		t.Fatalf("registration by txid while the explorer is behind the node: %d", code)
	}
	if m := wt.pending(); len(m) != 1 {
		t.Fatalf("registered while the explorer was behind the node: %v", m)
	}
	wt.chain.nodeAhead = false
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 2 || m[second] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
}

// A request is open for 24 hours, but a payment that comes later is still registered while the
// explorer keeps the request (30 days): its amount isn't handed to anyone else meanwhile.
func TestWrapRegistersALatePayment(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	wt.clock = wt.clock.Add(27 * time.Hour) // past the 24 hours, and the 2 hours block times can be off
	if _, s := wt.status(r.ID); s.Status != "expired" {
		t.Fatalf("status after 27 hours: %+v", s)
	}
	late := txid(0x1a7e)
	wt.chain.times[wt.chain.height()+1] = wt.clock.Unix()
	wt.chain.mine(payment(late, r.Sats))
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 1 || m[late] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
	if _, s := wt.status(r.ID); s.Status != "registered" || s.Txid != late {
		t.Fatalf("status %+v", s)
	}
}

// Every deposit the explorer can't register is logged, once each time the explorer starts and once
// when it comes in, so the operator can register it by hand. Payouts and block rewards aren't deposits.
func TestWrapLogsDepositsItCannotRegister(t *testing.T) {
	wt := newWrapTest(t)
	logs := captureLog(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	stray, first, second := txid(0x5a), txid(0xf1), txid(0xf2)
	wt.chain.mine(payment(stray, 3*satsPerFIRC))                   // nobody asked for 3 FIRC (the old wrap page)
	wt.chain.mine(payment(first, r.Sats), payment(second, r.Sats)) // the request paid twice
	payout := tx{Txid: txid(0x9a), Vin: []vin{{Txid: stray, Vout: 0}},
		Vout: []vout{{Value: firc(satsPerFIRC), N: 0, SPK: scriptPubKey{Address: "firc1quser"}},
			{Value: firc(199_000_000), N: 1, SPK: scriptPubKey{Address: testCustodian}}}}
	wt.chain.mine(payout)
	wt.chain.miner = testCustodian
	reward := txid(0xc0b0000 + wt.chain.mine())
	wt.chain.miner = "firc1qminer"

	notRegistered := func(id string) int {
		return len(regexp.MustCompile(`deposit `+id+` \(.*\) is not registered`).FindAllString(logs.String(), -1))
	}
	wt.w.autoRegister()
	wt.w.autoRegister()
	for _, id := range []string{stray, second} {
		if n := notRegistered(id); n != 1 {
			t.Errorf("deposit %s logged %d times:\n%s", id, n, logs)
		}
	}
	for _, id := range []string{first, payout.Txid, reward} {
		if n := notRegistered(id); n != 0 {
			t.Errorf("%s logged as a deposit not registered:\n%s", id, logs)
		}
	}

	// The operator registers one by hand: it isn't logged again. The next start logs the other again.
	if _, err := pendingAdd(wt.set.PendingFile, stray, victim2EVM); err != nil {
		t.Fatal(err)
	}
	wt.restart()
	logs.Reset()
	wt.w.autoRegister()
	if notRegistered(stray) != 0 || notRegistered(second) != 1 {
		t.Errorf("after a restart:\n%s", logs)
	}
	if len(wt.w.noted) != 1 {
		t.Errorf("noted = %v", wt.w.noted)
	}
}

// The explorer registers a request's payment by itself, so nobody has to paste a txid.
func TestWrapRegistersPaymentsOnItsOwn(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942, 5}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	r2 := wt.mustAsk("198.51.100.2", victim2EVM, "7")
	pay, stray := txid(0xd1), txid(0xd2)
	wt.chain.send(payment(pay, r.Sats))
	wt.w.autoRegister()
	if code, _ := wt.register("198.51.100.1", pay, victimEVM); code != 409 {
		t.Fatalf("the depositor's registration of a payment still in the mempool: %d", code)
	}
	if m := wt.pending(); len(m) != 0 {
		t.Fatalf("registered before its first confirmation: %v", m)
	}
	wt.chain.mine(payment(pay, r.Sats), payment(stray, 7*satsPerFIRC)) // 7.00000000 is not r2's amount
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 1 || m[pay] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
	before, _ := os.ReadFile(wt.set.PendingFile)
	wt.w.autoRegister()
	if after, _ := os.ReadFile(wt.set.PendingFile); !bytes.Equal(before, after) {
		t.Fatal("a second run changed the pending file")
	}
	if _, s := wt.status(r2.ID); s.Status != "waiting" {
		t.Fatalf("r2: %+v", s)
	}
}

// While someone holds the pending file's lock (an edit by hand), a registration waits a few seconds,
// then gives up with 503; the explorer registers the payment by itself once the lock is free.
func TestWrapRegistrationWhileTheLockIsHeld(t *testing.T) {
	if !fileLocking {
		t.Skip("no file locks on " + runtime.GOOS)
	}
	defer func(d time.Duration) { lockWait = d }(lockWait)
	lockWait = 200 * time.Millisecond
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	pay := txid(0xd1)
	wt.chain.mine(payment(pay, r.Sats))
	unlock, err := lockFile(wt.set.PendingFile + ".lock")
	if err != nil {
		t.Fatal(err)
	}
	start := time.Now()
	if code, _ := wt.register("198.51.100.1", pay, victimEVM); code != 503 || time.Since(start) > 3*time.Second {
		t.Fatalf("registration while the lock is held: %d after %v", code, time.Since(start))
	}
	if code, _ := wt.status(r.ID); code != 200 {
		t.Fatalf("status: %d", code)
	}
	wt.w.autoRegister()
	unlock()
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 1 || m[pay] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
}

// If the explorer stops between writing the pending file and saving the request, the next run sees
// the registration in the pending file and marks the request done.
func TestWrapFinishesARegistrationInterruptedByACrash(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	pay := txid(0xd1)
	wt.chain.mine(payment(pay, r.Sats))
	if _, err := pendingAdd(wt.set.PendingFile, pay, victimEVM); err != nil {
		t.Fatal(err)
	}
	wt.restart()
	wt.w.autoRegister()
	if _, s := wt.status(r.ID); s.Status != "registered" || s.Txid != pay {
		t.Fatalf("status %+v", s)
	}
}

// The same when the interrupted registration was a replacement for a payment that left the chain: the
// request takes the replacement as its payment, so a third payment of the amount isn't registered.
func TestWrapFinishesAReplacementInterruptedByACrash(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	first, second, third := txid(0xf1), txid(0xf2), txid(0xf3)
	h := wt.chain.mine(payment(first, r.Sats))
	wt.w.autoRegister()
	wt.chain.reorg(h, nil, nil)
	wt.chain.mine(payment(second, r.Sats))
	if _, err := pendingAdd(wt.set.PendingFile, second, victimEVM); err != nil { // then the explorer stopped
		t.Fatal(err)
	}
	wt.restart()
	wt.w.autoRegister()
	if _, s := wt.status(r.ID); s.Status != "registered" || s.Txid != second || s.Confirmations != 1 {
		t.Fatalf("status %+v", s)
	}
	wt.chain.mine(payment(third, r.Sats))
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 2 || m[third] != "" {
		t.Fatalf("a second payment of the request was registered: %v", m)
	}
}

// The pending file can be lost, put back from an older backup, or PENDING_FILE pointed at another
// file. The explorer writes again each registration it made that the file doesn't have (a line for a
// deposit the bridge has minted changes nothing: the bridge mints each deposit once).
func TestWrapRebuildsALostPendingFile(t *testing.T) {
	wt := newWrapTest(t)
	logs := captureLog(t)
	wt.tags = []int64{731942, 400_017}
	r1 := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	r2 := wt.mustAsk("198.51.100.2", victim2EVM, "3")
	pay1, pay2 := txid(0xd1), txid(0xd2)
	wt.chain.mine(payment(pay1, r1.Sats), payment(pay2, r2.Sats))
	if code, rep := wt.register("198.51.100.1", pay1, victimEVM); code != 200 { // from the page
		t.Fatalf("register: %d %s", code, rep.Error)
	}
	wt.w.autoRegister() // the other one, by the explorer itself
	want := fmt.Sprint(map[string]string{pay1: victimEVM, pay2: victim2EVM})
	if m := wt.pending(); fmt.Sprint(m) != want {
		t.Fatalf("pending file = %v", m)
	}
	if err := os.Remove(wt.set.PendingFile); err != nil { // lost
		t.Fatal(err)
	}
	wt.restart()
	wt.w.autoRegister()
	if m := wt.pending(); fmt.Sprint(m) != want {
		t.Fatalf("pending file after it was lost = %v, want %v", m, want)
	}
	if n := strings.Count(logs.String(), "is back in the pending file"); n != 2 {
		t.Errorf("logged %d times:\n%s", n, logs)
	}
	for _, r := range []wrapReply{r1, r2} {
		if _, s := wt.status(r.ID); s.Status != "registered" {
			t.Errorf("status %+v", s)
		}
	}
}

// To stop a registration before the bridge mints it, the bridge operator puts "stopped" in place of
// its address (the bridge skips a deposit whose address isn't one). The explorer leaves that line as
// it is, through restarts. It registers neither that deposit again nor a payment that takes its place,
// not even when the pending file is lost, and the wrap's state says it was stopped, so the page tells
// the depositor to ask the operator. Putting the address back starts it again.
func TestWrapLeavesAStoppedRegistration(t *testing.T) {
	wt := newWrapTest(t)
	logs := captureLog(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	first, second := txid(0xf1), txid(0xf2)
	h := wt.chain.mine(payment(first, r.Sats))
	wt.w.autoRegister()
	if m := wt.pending(); m[first] != victimEVM {
		t.Fatalf("pending file = %v", m)
	}
	edit := func(value string) { // the operator's edit
		t.Helper()
		body := "{}\n"
		if value != "" {
			body = `{"` + first + `": "` + value + `"}` + "\n"
		}
		if err := os.WriteFile(wt.set.PendingFile, []byte(body), 0o600); err != nil {
			t.Fatal(err)
		}
	}
	check := func(when, tx, inFile string) {
		t.Helper()
		if m := wt.pending(); m[first] != inFile || len(m) > 1 {
			t.Fatalf("%s: pending file = %v", when, m)
		}
		if _, s := wt.status(r.ID); s.Status != "stopped" || s.Txid != first {
			t.Fatalf("%s: status %+v", when, s)
		}
		if code, rep := wt.register("198.51.100.1", tx, victimEVM); code != 409 || !strings.Contains(rep.Error, "stopped") {
			t.Fatalf("%s: registering %s: %d %q", when, tx, code, rep.Error)
		}
	}
	edit("stopped")
	wt.w.autoRegister()
	check("after the operator's edit", first, "stopped")
	if !strings.Contains(logs.String(), "Wrap: deposit "+first+" (12.50731942 FIRC) was stopped or changed by hand: the pending file has \"stopped\" for it") {
		t.Errorf("the explorer doesn't say it saw the stop:\n%s", logs)
	}
	wt.restart()
	check("after a restart", first, "stopped")
	wt.w.autoRegister()
	check("after a restart and a round", first, "stopped")
	edit("") // the pending file lost (or emptied by hand): the stop stays
	wt.restart()
	wt.w.autoRegister()
	check("after the pending file was lost", first, "")
	edit("stopped")
	wt.chain.reorg(h, []tx{payment(second, r.Sats)}) // the stopped payment leaves the chain, another takes its place
	wt.w.autoRegister()
	check("after a payment took its place", second, "stopped")

	wt.chain.reorg(h, []tx{payment(first, r.Sats)})
	edit(victimEVM) // the operator puts the address back
	wt.w.autoRegister()
	if _, s := wt.status(r.ID); s.Status != "registered" || s.Txid != first {
		t.Fatalf("after the address was put back: status %+v", s)
	}
	if !strings.Contains(logs.String(), "Wrap: deposit "+first+" (12.50731942 FIRC) is registered again, to "+victimEVM+". If an older copy of the pending file was put back") {
		t.Errorf("the explorer doesn't say it saw the address put back, and what to do if that was a mistake:\n%s", logs)
	}
}

// writePendingByHand replaces the pending file with body, as the bridge operator edits it by hand.
func writePendingByHand(t *testing.T, path, body string) {
	t.Helper()
	if err := os.WriteFile(path, []byte(body+"\n"), 0o600); err != nil {
		t.Fatal(err)
	}
}

// A stop stays when an older copy of the requests file is put back, one from before the payment was
// registered (or the explorer stopped before it saved the payment): a payment of a request's amount
// that the pending file has is that request's payment, so the request is still stopped, and another
// payment of its amount isn't registered.
func TestWrapKeepsAStopWhenAnOlderRequestsFileIsPutBack(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	older, err := os.ReadFile(wt.set.RequestFile) // a backup from before the payment
	if err != nil {
		t.Fatal(err)
	}
	first, second := txid(0xf1), txid(0xf2)
	h := wt.chain.mine(payment(first, r.Sats))
	wt.w.autoRegister()
	writePendingByHand(t, wt.set.PendingFile, `{"`+first+`": "stopped"}`)
	wt.w.autoRegister()
	if err := os.WriteFile(wt.set.RequestFile, older, 0o600); err != nil {
		t.Fatal(err)
	}
	wt.restart()
	wt.w.autoRegister()
	if _, s := wt.status(r.ID); s.Status != "stopped" || s.Txid != first {
		t.Fatalf("after the older requests file was put back: status %+v", s)
	}
	wt.chain.reorg(h, []tx{payment(second, r.Sats)}) // another payment of the amount takes the stopped one's place
	if code, rep := wt.register("198.51.100.1", second, victimEVM); code != 409 || !strings.Contains(rep.Error, "by hand") {
		t.Errorf("registering the payment that took its place: %d %q", code, rep.Error)
	}
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 1 || m[first] != "stopped" {
		t.Fatalf("pending file = %v", m)
	}
}

// The page's "I paid" button sees a stop at once, not only at the explorer's next round (up to 15
// seconds later): a payment that took a stopped one's place isn't registered meanwhile.
func TestWrapSeesAStopBeforeRegisteringFromThePage(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	first, second := txid(0xf1), txid(0xf2)
	h := wt.chain.mine(payment(first, r.Sats))
	if code, rep := wt.register("198.51.100.1", first, victimEVM); code != 200 {
		t.Fatalf("register: %d %s", code, rep.Error)
	}
	writePendingByHand(t, wt.set.PendingFile, `{"`+first+`": "stopped"}`)
	wt.chain.reorg(h, []tx{payment(second, r.Sats)})
	if code, rep := wt.register("198.51.100.1", second, victimEVM); code != 409 || !strings.Contains(rep.Error, "by hand") {
		t.Fatalf("registering the payment that took the stopped one's place: %d %q", code, rep.Error)
	}
	if m := wt.pending(); len(m) != 1 || m[first] != "stopped" {
		t.Fatalf("pending file = %v", m)
	}
	if _, s := wt.status(r.ID); s.Status != "stopped" || s.Txid != first {
		t.Fatalf("status %+v", s)
	}
}

// The bridge skips a deposit whose line has no address at all: an empty one, or null. For the
// explorer that is a stop too, not a line the file has lost (which it would write again).
func TestWrapTakesAnEmptyLineForAStop(t *testing.T) {
	for _, value := range []string{`""`, `null`} {
		t.Run(value, func(t *testing.T) {
			wt := newWrapTest(t)
			wt.tags = []int64{731942}
			r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
			first := txid(0xf1)
			wt.chain.mine(payment(first, r.Sats))
			wt.w.autoRegister()
			writePendingByHand(t, wt.set.PendingFile, `{"`+first+`": `+value+`}`)
			wt.w.autoRegister()
			if _, s := wt.status(r.ID); s.Status != "stopped" || s.Txid != first {
				t.Fatalf("status %+v", s)
			}
			if b, _ := os.ReadFile(wt.set.PendingFile); !strings.Contains(string(b), `": `+value) {
				t.Fatalf("the line was changed: %s", b)
			}
			if code, rep := wt.register("198.51.100.1", first, victimEVM); code != 409 || !strings.Contains(rep.Error, "by hand") {
				t.Fatalf("the page registering it: %d %q", code, rep.Error)
			}
			// A deposit no request asked for, registered by hand and then stopped: the page is told
			// the same, not that no request asked for its amount.
			stray := txid(0xf2)
			wt.chain.mine(payment(stray, 300_000_000))
			writePendingByHand(t, wt.set.PendingFile, `{"`+first+`": `+value+`, "`+stray+`": `+value+`}`)
			if code, rep := wt.register("198.51.100.1", stray, victimEVM); code != 409 || !strings.Contains(rep.Error, "by hand") {
				t.Fatalf("the page registering a stopped deposit of no request: %d %q", code, rep.Error)
			}
		})
	}
}

// To mint a stopped deposit after all, the operator registers it by hand: -wrap-register puts an
// address in place of the stop. To the request's own address, that starts the request again. To
// another address (the depositor asked the operator for it), the request stays stopped: the bridge
// mints the deposit there, but no other payment is registered for the request, and its page sends
// the depositor to the operator.
func TestWrapAfterAStoppedDepositIsRegisteredByHand(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942, 400_017}
	r1 := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	r2 := wt.mustAsk("198.51.100.2", victimEVM, "3")
	pay1, pay2 := txid(0xd1), txid(0xd2)
	wt.chain.mine(payment(pay1, r1.Sats), payment(pay2, r2.Sats))
	wt.w.autoRegister()
	writePendingByHand(t, wt.set.PendingFile, `{"`+pay1+`": "stopped", "`+pay2+`": "stopped"}`)
	wt.w.autoRegister()
	var out bytes.Buffer
	for _, c := range []struct{ tx, to string }{{pay1, victimEVM}, {pay2, victim2EVM}} {
		out.Reset()
		if code := wrapRegisterByHand(wt.set.PendingFile, testContract, []string{c.tx, c.to}, &out); code != 0 {
			t.Fatalf("-wrap-register %s %s: exit %d\n%s", c.tx, c.to, code, &out)
		}
	}
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 2 || m[pay1] != victimEVM || m[pay2] != victim2EVM {
		t.Fatalf("pending file = %v", m)
	}
	if _, s := wt.status(r1.ID); s.Status != "registered" || s.Txid != pay1 {
		t.Errorf("registered by hand to its own address: status %+v", s)
	}
	if _, s := wt.status(r2.ID); s.Status != "stopped" || s.Txid != pay2 {
		t.Errorf("registered by hand to another address: status %+v", s)
	}
	if code, rep := wt.register("198.51.100.2", pay2, victimEVM); code != 409 || !strings.Contains(rep.Error, "by hand") {
		t.Errorf("the page registering it: %d %q", code, rep.Error)
	}
}

// A payment the operator registered by hand is taken for a request's payment only as payee would take
// it: not while the request's own payment is in the chain (the depositor paid twice, and the operator
// minted the second payment back to them by hand), nor when its block is older than the request
// (someone else's payment of the amount, which the explorer had missed).
func TestWrapTakesOnlyItsOwnPaymentFromThePendingFile(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942, 400_017}
	r1 := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	r2 := wt.mustAsk("198.51.100.2", victimEVM, "3")
	early, first, second := txid(0xe0), txid(0xf1), txid(0xf2)
	wt.chain.times[wt.chain.height()+1] = wt.clock.Add(-wrapGrace - time.Second).Unix()
	wt.chain.mine(payment(early, r1.Sats)) // from before r1 was asked for
	wt.chain.mine(payment(first, r2.Sats))
	wt.w.autoRegister()
	wt.chain.mine(payment(second, r2.Sats)) // r2 paid again
	wt.w.autoRegister()
	for _, tx := range []string{early, second} {
		if _, err := pendingAdd(wt.set.PendingFile, tx, victim2EVM); err != nil { // the operator, by hand
			t.Fatal(err)
		}
	}
	wt.w.autoRegister()
	if _, s := wt.status(r1.ID); s.Status != "waiting" || s.Txid != "" {
		t.Errorf("the request an older payment paid the amount of: status %+v", s)
	}
	if _, s := wt.status(r2.ID); s.Status != "registered" || s.Txid != first {
		t.Errorf("the request paid twice: status %+v", s)
	}
}

// While someone holds the pending file's lock, a run of autoRegister waits for it once, not once for
// each payment to register: everything else that needs the requests waits meanwhile.
func TestWrapAutoRegisterWaitsForTheLockOnce(t *testing.T) {
	if !fileLocking {
		t.Skip("no file locks on " + runtime.GOOS)
	}
	defer func(d time.Duration) { lockWait = d }(lockWait)
	lockWait = 200 * time.Millisecond
	wt := newWrapTest(t)
	var pays []tx
	for i := 0; i < 5; i++ {
		r := wt.mustAsk(fmt.Sprintf("198.51.100.%d", i+1), victimEVM, strconv.Itoa(2+i))
		pays = append(pays, payment(txid(0xd0+i), r.Sats))
	}
	wt.chain.mine(pays...)
	unlock, err := lockFile(wt.set.PendingFile + ".lock")
	if err != nil {
		t.Fatal(err)
	}
	start := time.Now()
	wt.w.autoRegister()
	if took := time.Since(start); took > 3*lockWait {
		t.Errorf("autoRegister took %v while the lock was held", took)
	}
	unlock()
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 5 {
		t.Fatalf("pending file = %v", m)
	}
}

// Requests and registrations are on disk: after a restart a registered deposit is still refused a
// second time, an open request still holds its amount, and its payment is still registered.
func TestWrapKeepsEverythingAcrossARestart(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942, 5}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	open := wt.mustAsk("198.51.100.2", victim2EVM, "3")
	pay := txid(0xd1)
	wt.chain.mine(payment(pay, r.Sats))
	if code, _ := wt.register("198.51.100.1", pay, victimEVM); code != 200 {
		t.Fatal("registration failed")
	}
	// The operator registers a deposit by hand while the explorer runs.
	manual := strings.Repeat("AB", 32)
	if _, err := pendingAdd(wt.set.PendingFile, manual, "0x27b1fdb04752bbc536007a920d24acb045561c26"); err != nil {
		t.Fatal(err)
	}

	wt.restart()
	if code, _ := wt.register("203.0.113.66", pay, attackerEVM); code != 409 {
		t.Fatalf("second registration after a restart: %d", code)
	}
	if _, s := wt.status(r.ID); s.Status != "registered" || s.Txid != pay {
		t.Fatalf("registered request after a restart: %+v", s)
	}
	if _, s := wt.status(open.ID); s.Status != "waiting" || s.Sats != open.Sats || s.EVM != victim2EVM {
		t.Fatalf("open request after a restart: %+v", s)
	}
	wt.tags = []int64{5, 6}
	if again := wt.mustAsk("198.51.100.3", attackerEVM, "3"); again.Sats == open.Sats {
		t.Fatal("an open request's amount was handed out again after a restart")
	}
	pay2 := txid(0xd2)
	wt.chain.mine(payment(pay2, open.Sats))
	wt.w.autoRegister()
	want := map[string]string{pay: victimEVM, strings.ToLower(manual): "0x27b1fdb04752bbc536007a920d24acb045561c26", pay2: victim2EVM}
	got := wt.pending()
	for k, v := range want {
		if !strings.EqualFold(got[k], v) && got[strings.ToUpper(k)] != v {
			t.Fatalf("pending file = %v\nwant %v", got, want)
		}
	}
	if len(got) != 3 {
		t.Fatalf("pending file = %v", got)
	}
}

// A requests file the explorer can't read turns wrap requests off instead of forgetting which
// amounts were handed out.
func TestWrapRequestsFileBroken(t *testing.T) {
	wt := newWrapTest(t)
	os.WriteFile(wt.set.RequestFile, []byte("[{"), 0o600)
	wt.restart()
	if code, _ := wt.ask("198.51.100.1", victimEVM, "5"); code != 503 {
		t.Fatalf("request with a broken requests file: %d", code)
	}
	if b, _ := os.ReadFile(wt.set.RequestFile); string(b) != "[{" {
		t.Fatalf("the broken file was replaced: %s", b)
	}
}

// While the requests file can't be read, the explorer doesn't know its requests, but they still exist:
// asking about one is answered 503 (try again later), never 404 (gone), which would make the page
// forget it.
func TestWrapStatusWhileTheRequestsFileIsBroken(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	good, _ := os.ReadFile(wt.set.RequestFile)
	os.WriteFile(wt.set.RequestFile, append(append([]byte{}, good...), 'x'), 0o600)
	wt.restart()
	if code, s := wt.status(r.ID); code != 503 || s.Error == "" {
		t.Fatalf("status while the requests file is broken: %d %+v", code, s)
	}
	os.WriteFile(wt.set.RequestFile, good, 0o600) // the operator fixes it and restarts the explorer
	wt.restart()
	if code, s := wt.status(r.ID); code != 200 || s.Status != "waiting" || s.Sats != r.Sats {
		t.Fatalf("status after the fix: %d %+v", code, s)
	}
}

// While wraps from the website are off (PENDING_FILE unset, say), nothing registers a payment, so a
// waiting request says "paused" instead: the page then doesn't offer its deposit details.
func TestWrapRequestIsPausedWhileWrapsAreOff(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	on := wt.set.PendingFile
	wt.set.PendingFile = ""
	wt.restart()
	if code, s := wt.status(r.ID); code != 200 || s.Status != "paused" {
		t.Fatalf("status while wraps are off: %d %+v", code, s)
	}
	wt.set.PendingFile = on
	wt.restart()
	if _, s := wt.status(r.ID); s.Status != "waiting" {
		t.Fatalf("status once wraps are on again: %+v", s)
	}
	pay := txid(0xd1)
	wt.chain.mine(payment(pay, r.Sats))
	wt.w.autoRegister()
	wt.set.PendingFile = ""
	wt.restart()
	if _, s := wt.status(r.ID); s.Status != "registered" || s.Txid != pay { // a registration stands, wraps off or on
		t.Fatalf("status of a registered request while wraps are off: %+v", s)
	}
}

// Random tags are 0.00000001 to 0.00999999 FIRC, never end in 0, and are spread out.
func TestWrapRandomTag(t *testing.T) {
	seen := map[int64]bool{}
	for i := 0; i < 10000; i++ {
		tag := wrapRandomTag()
		if tag < 1 || tag >= wrapTagSpan || tag%10 == 0 {
			t.Fatalf("bad tag %d", tag)
		}
		seen[tag] = true
	}
	if len(seen) < 9900 {
		t.Fatalf("only %d different tags in 10000", len(seen))
	}
}

// Requests made at the same moment never get the same amount (a deposit would match two addresses).
func TestWrapConcurrentRequestsGetDifferentAmounts(t *testing.T) {
	wt := newWrapTest(t)
	var n atomic.Int64
	wt.w.randTag = func() int64 { return n.Add(1)%7 + 1 } // only 7 tags: they collide unless requests take turns
	var wg sync.WaitGroup
	got := make([]int64, 7)
	for i := range got {
		wg.Add(1)
		go func(i int) {
			defer wg.Done()
			req := httptest.NewRequest("POST", "/api/wrap/request", strings.NewReader(`{"evm_address":"`+victimEVM+`","amount":"5"}`))
			req.RemoteAddr = fmt.Sprintf("198.51.100.%d:4444", i+1)
			rec := httptest.NewRecorder()
			wt.mux.ServeHTTP(rec, req)
			var r wrapReply
			json.Unmarshal(rec.Body.Bytes(), &r)
			if rec.Code != 200 {
				t.Errorf("request %d: %d %s", i, rec.Code, r.Error)
			}
			got[i] = r.Sats
		}(i)
	}
	wg.Wait()
	seen := map[int64]bool{}
	for _, a := range got {
		if seen[a] {
			t.Fatalf("two requests got %s FIRC: %v", formatFIRC(a), got)
		}
		seen[a] = true
	}
}
