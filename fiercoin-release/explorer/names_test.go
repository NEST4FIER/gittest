package main

import (
	"bytes"
	"encoding/json"
	"fmt"
	"go/ast"
	"go/parser"
	"go/token"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"regexp"
	"strings"
	"testing"
)

// The wrapped coin was WFIRC ("wFIERC"), a BEP-20 token on BNB Smart Chain (BSC). It is now wFIER,
// on Base (chain 8453). The website's wrap page shows the explorer's messages as they are, so they
// must name the coin and the network people find in MetaMask and on BaseScan.

// oldNames matches the old coin's and network's names, as a word, in any case.
var oldNames = regexp.MustCompile(`(?i)\b(wfirc|wfierc|bscscan|bsc|bnb|bep-?20|binance)\b|smart chain`)

// Every string in the explorer's code (its messages, the operator's help, its settings' defaults)
// uses the new names. Settings and JSON fields keep their old names (WFIRC_CONTRACT_ADDRESS,
// BSC_RPC_URL, "bsc_chain_id", "wfirc"), so the server's setup and whatever reads them still work:
// "wfirc", the supply's old field, is the only string that is an old name by itself.
func TestStringsUseTheCoinsNewName(t *testing.T) {
	files, err := filepath.Glob("*.go")
	if err != nil {
		t.Fatal(err)
	}
	fset := token.NewFileSet()
	checked := 0
	for _, name := range files {
		if strings.HasSuffix(name, "_test.go") {
			continue
		}
		f, err := parser.ParseFile(fset, name, nil, 0)
		if err != nil {
			t.Fatal(err)
		}
		ast.Inspect(f, func(n ast.Node) bool {
			if lit, ok := n.(*ast.BasicLit); ok && lit.Kind == token.STRING {
				checked++
				if oldNames.MatchString(lit.Value) && lit.Value != `"wfirc"` {
					t.Errorf("%s: %s names the old coin or network: the coin is wFIER, on Base", fset.Position(lit.Pos()), lit.Value)
				}
			}
			return true
		})
	}
	if checked < 100 {
		t.Fatalf("only %d strings in %d files: the test isn't reading the explorer's code", checked, len(files))
	}
}

// The address checks' messages, which the wrap page shows as they are.
func TestEVMAddressMessagesNameBase(t *testing.T) {
	for _, c := range []struct{ in, want string }{
		{"5aAeb6053F3E94C9b9A09f33669435E7Ef1BeAed", "That isn't a Base address."},
		{"0x5aaeb6053f3e94c9b9a09f33669435e7ef1beaed", "exactly as MetaMask or BaseScan shows it"},
		{"0x0000000000000000000000000000000000000000", "That is the zero address. wFIER can't be sent there."},
	} {
		if _, err := parseEVMAddress(c.in); err == nil || !strings.Contains(err.Error(), c.want) {
			t.Errorf("parseEVMAddress(%q): %v; want a message with %q", c.in, err, c.want)
		}
	}
}

// The wrap API's messages that name the coin: a request to mint to the contract's own address, and
// a deposit registered again to the same address.
func TestWrapMessagesNameWFIER(t *testing.T) {
	wt := newWrapTest(t)
	if code, r := wt.ask("198.51.100.1", testContract, "5"); code != 400 || !strings.Contains(r.Error, "That is the wFIER contract's address, not a wallet.") {
		t.Errorf("a wrap to the contract's own address: %d %q", code, r.Error)
	}
	wt.tags = []int64{731942}
	wt.mustAsk("198.51.100.1", victimEVM, "12.5")
	pay := txid(0xd2)
	wt.chain.mine(payment(pay, 1250731942))
	if code, r := wt.register("198.51.100.1", pay, victimEVM); code != 200 {
		t.Fatalf("first registration: %d %+v", code, r)
	}
	if code, r := wt.register("198.51.100.1", pay, victimEVM); code != 409 || !strings.Contains(r.Error, "The bridge mints the wFIER once the deposit has enough confirmations.") {
		t.Errorf("the same registration again: %d %q", code, r.Error)
	}
}

// The custodian answer gives the network the coin is on: Base, chain 8453. The field keeps its old
// name, bsc_chain_id, for whatever reads it.
func TestWrapCustodianGivesBasesChainID(t *testing.T) {
	wt := newWrapTest(t)
	rec := wt.raw("GET", "/api/wrap/custodian", "198.51.100.1", "", nil)
	var got map[string]interface{}
	if err := json.Unmarshal(rec.Body.Bytes(), &got); rec.Code != 200 || err != nil {
		t.Fatalf("GET /api/wrap/custodian: %d %q", rec.Code, rec.Body.String())
	}
	if got["bsc_chain_id"] != "8453" || got["contract_address"] != testContract || got["fiercoin_address"] != testCustodian {
		t.Errorf("custodian answer %v; want bsc_chain_id 8453 (Base)", got)
	}
}

// The supply is read from Base: BSC_RPC_URL (its name is from when the coin was on BSC) is Base's own
// public server unless it is set. A server where the contract doesn't exist (BSC, for wFIER's
// address) answers "0x": that is an error, not a supply of 0.
func TestWrapSupplyIsReadFromBase(t *testing.T) {
	t.Setenv("BSC_RPC_URL", "")
	if got := wrapSettingsFromEnv(t.TempDir()).BSCRPC; got != "https://mainnet.base.org" {
		t.Errorf("BSC_RPC_URL unset: the supply is read from %q, want Base's https://mainnet.base.org", got)
	}
	t.Setenv("BSC_RPC_URL", "https://base.example/rpc")
	if got := wrapSettingsFromEnv(t.TempDir()).BSCRPC; got != "https://base.example/rpc" {
		t.Errorf("BSC_RPC_URL set: the supply is read from %q", got)
	}

	rpc := func(result string) string {
		srv := httptest.NewServer(http.HandlerFunc(func(rw http.ResponseWriter, r *http.Request) {
			var call struct {
				Method string        `json:"method"`
				Params []interface{} `json:"params"`
			}
			if err := json.NewDecoder(r.Body).Decode(&call); err != nil || call.Method != "eth_call" || !strings.Contains(fmt.Sprint(call.Params), testContract) {
				t.Errorf("the supply server was asked %+v (%v)", call, err)
			}
			fmt.Fprintf(rw, `{"jsonrpc":"2.0","id":1,"result":%q}`, result)
		}))
		t.Cleanup(srv.Close)
		return srv.URL
	}
	wt := newWrapTest(t)
	wt.set.BSCRPC = rpc("0x")
	wt.restart()
	if code, r := wt.call("GET", "/api/wrap/supply", "198.51.100.1", nil); code != http.StatusBadGateway || r.Error != "Base RPC error" {
		t.Errorf("no contract at the address: %d %q; want 502 Base RPC error", code, r.Error)
	}
	wt.set.BSCRPC = rpc(fmt.Sprintf("0x%064x", 150_000_000))
	wt.restart()
	rec := wt.raw("GET", "/api/wrap/supply", "198.51.100.1", "", nil)
	var got map[string]float64
	if err := json.Unmarshal(rec.Body.Bytes(), &got); rec.Code != 200 || err != nil || got["sats"] != 150_000_000 || got["firc"] != 1.5 || got["wfirc"] != 1.5 {
		t.Errorf("a supply of 1.5: %d %q", rec.Code, rec.Body.String())
	}
}

// The operator's help and refusals (fiercoin-explorer -wrap-register) name the coin and its network.
func TestWrapRegisterByHandNamesBase(t *testing.T) {
	path := filepath.Join(t.TempDir(), "wrap-pending.json")
	var out bytes.Buffer
	if code := wrapRegisterByHand(path, testContract, nil, &out); code == 0 || !strings.Contains(out.String(), "-wrap-register <deposit txid> <0x Base address>") {
		t.Errorf("usage: exit %d, %q", code, out.String())
	}
	out.Reset()
	if code := wrapRegisterByHand(path, testContract, []string{strings.Repeat("ab", 32), testContract}, &out); code == 0 ||
		!strings.Contains(out.String(), "That is the wFIER contract's own address: wFIER minted to it can't be moved.") {
		t.Errorf("the contract's own address: exit %d, %q", code, out.String())
	}
}
