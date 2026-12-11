package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"runtime"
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
	t         *testing.T
	ix        *index
	start     int64         // time of block 0
	times     map[int]int64 // block times set by a test
	miner     string        // where block rewards go
	mu        sync.Mutex    // guards mempool and the switches below
	mempool   map[string]tx // unconfirmed transactions
	nodeAhead bool          // the node has a block the explorer can't read yet
	nodeDown  bool          // the node doesn't answer
}

func newTestChain(t *testing.T, clock time.Time) *testChain {
	c := &testChain{t: t, ix: newIndex(), start: clock.Unix() - 3600, times: map[int]int64{}, mempool: map[string]tx{}, miner: "firc1qminer"}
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
	h := len(c.ix.blocks)
	at := c.start + int64(h)*150
	if t, ok := c.times[h]; ok {
		at = t
	}
	cb := tx{Txid: txid(0xc0b0000 + h), Vin: []vin{{Coinbase: "01"}},
		Vout: []vout{{Value: firc(50 * satsPerFIRC), N: 0, SPK: scriptPubKey{Address: c.miner}}}}
	c.ix.addBlock(&block{Hash: txid(0xb10c000 + h), Height: h, Time: at, NTx: 1 + len(txs), Tx: append([]tx{cb}, txs...)})
	c.mu.Lock()
	for _, t := range txs {
		delete(c.mempool, t.Txid)
	}
	c.mu.Unlock()
	return h
}

func (c *testChain) send(t tx) {
	c.mu.Lock()
	c.mempool[t.Txid] = t
	c.mu.Unlock()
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
	t     *testing.T
	chain *testChain
	clock time.Time
	s     *server
	w     *wrapAPI
	mux   *http.ServeMux
	set   wrapSettings
	tags  []int64 // tags handed out next, before random ones
}

func newWrapTest(t *testing.T) *wrapTest {
	clock := time.Unix(1_800_000_000, 0)
	c := newTestChain(t, clock)
	node := c.node()
	t.Cleanup(node.Close)
	dir := t.TempDir()
	wt := &wrapTest{t: t, chain: c, clock: clock,
		s: &server{rpc: &rpcClient{url: node.URL + "/", http: node.Client()}, ix: c.ix},
		set: wrapSettings{Contract: testContract, Custodian: testCustodian,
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

func (wt *wrapTest) call(method, path, ip string, body interface{}) (int, wrapReply) {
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
	req.RemoteAddr = "127.0.0.1:4444" // behind Caddy
	req.Header.Set("X-Forwarded-For", ip)
	rec := httptest.NewRecorder()
	wt.mux.ServeHTTP(rec, req)
	if rec.Header().Get("Access-Control-Allow-Origin") != "*" {
		wt.t.Errorf("%s %s: no CORS header (the website calls this from another origin)", method, path)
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
	wt.chain.nodeDown = false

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

	// Paid after the request expired (with 2 hours' grace for block times): not matched.
	wt.chain.times[len(wt.chain.ix.blocks)] = wt.clock.Add(26*time.Hour + time.Second).Unix()
	late := txid(0x1a7e)
	wt.chain.mine(payment(late, r2.Sats))
	check("paid after the request expired", late, victim2EVM, 409)
	if _, s := wt.status(r2.ID); s.Status != "waiting" {
		t.Errorf("status of a request whose deposit was refused: %+v", s)
	}
	wt.clock = wt.clock.Add(25 * time.Hour)
	if _, s := wt.status(r2.ID); s.Status != "expired" {
		t.Errorf("status after 25 hours: %+v", s)
	}
	wt.clock = wt.clock.Add(-25 * time.Hour)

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

// A deposit already in a block when the request was made can't be matched to it, even if the
// explorer missed it when it chose the amount.
func TestWrapRefusesADepositOlderThanItsRequest(t *testing.T) {
	wt := newWrapTest(t)
	wt.tags = []int64{731942}
	r := wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	old := txid(0x01d)
	h := wt.chain.mine(payment(old, r.Sats))
	wt.w.reqMu.Lock()
	wt.w.requests[r.ID].Height = h // as if the request had been made after that block
	wt.w.reqMu.Unlock()
	if code, reply := wt.register("198.51.100.1", old, victimEVM); code != 409 || reply.Error == "" {
		t.Fatalf("register: %d %+v, want 409", code, reply)
	}
	wt.w.autoRegister()
	if m := wt.pending(); len(m) != 0 {
		t.Fatalf("pending file = %v", m)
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
