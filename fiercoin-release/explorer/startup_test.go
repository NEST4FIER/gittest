package main

import (
	"bytes"
	"encoding/json"
	"io"
	"io/fs"
	"net"
	"net/http"
	"os"
	"os/exec"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

// TestMain lets a test run the real explorer (main) in a child process: these tests check the
// explorer's startup, and main doesn't return while the explorer runs.
func TestMain(m *testing.M) {
	if os.Getenv("FIERCOIN_EXPLORER_TEST_MAIN") == "1" {
		os.Args = append([]string{os.Args[0]}, strings.Split(os.Getenv("FIERCOIN_EXPLORER_TEST_ARGS"), "\n")...)
		main()
		os.Exit(0)
	}
	os.Exit(m.Run())
}

// freePort is a local port nothing listens on.
func freePort(t *testing.T) int {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	defer ln.Close()
	return ln.Addr().(*net.TCPAddr).Port
}

// startExplorer runs the explorer as the server's fiercoin-explorer service does (plus any extra
// options), on a free local port, and returns its website's address. It is stopped when the test ends.
func startExplorer(t *testing.T, datadir string, extra ...string) string {
	t.Helper()
	addr := "127.0.0.1:" + strconv.Itoa(freePort(t))
	args := append([]string{"-datadir=" + datadir, "-listen", addr, "-nobrowser"}, extra...)
	cmd := exec.Command(os.Args[0], "-test.run=^$")
	cmd.Env = append(os.Environ(), "FIERCOIN_EXPLORER_TEST_MAIN=1", "FIERCOIN_EXPLORER_TEST_ARGS="+strings.Join(args, "\n"))
	var out bytes.Buffer
	cmd.Stdout, cmd.Stderr = &out, &out
	if err := cmd.Start(); err != nil {
		t.Fatal(err)
	}
	t.Cleanup(func() {
		cmd.Process.Kill()
		cmd.Wait()
		if t.Failed() {
			t.Logf("the explorer printed:\n%s", out.String())
		}
	})
	return addr
}

// fetchWebsite waits up to 10 seconds for the explorer's website to answer path, and returns the answer.
func fetchWebsite(t *testing.T, addr, path string) (*http.Response, []byte) {
	t.Helper()
	c := &http.Client{Timeout: 2 * time.Second}
	var lastErr error
	for deadline := time.Now().Add(10 * time.Second); time.Now().Before(deadline); time.Sleep(100 * time.Millisecond) {
		resp, err := c.Get("http://" + addr + path)
		if err != nil {
			lastErr = err // nothing listens yet: Caddy would answer 502
			continue
		}
		body, _ := io.ReadAll(resp.Body)
		resp.Body.Close()
		return resp, body
	}
	t.Fatalf("GET %s: the website never answered (%v)", path, lastErr)
	return nil, nil
}

func embedded(t *testing.T, name string) []byte {
	t.Helper()
	b, err := fs.ReadFile(webFiles, name)
	if err != nil {
		t.Fatal(err)
	}
	return b
}

// The server's explorer used to open its website only once it had logged in to its node and read
// the whole blockchain. A node given an rpcpassword= for the wrap bridge (and no rpcuser=) makes no
// .cookie, so the explorer waited for one forever: Caddy found nothing on 127.0.0.1:8080, and every
// page, the iPhone web wallet's included, was a blank 502. The website must open at once: its pages
// load, and /api/ says what the explorer is waiting for, to the phone apps too.
func TestWebsiteOpensBeforeTheNodeLogin(t *testing.T) {
	dir := t.TempDir()
	conf := "server=1\ntxindex=1\nrpcbind=127.0.0.1\nrpcallowip=127.0.0.1\nfallbackfee=0.0001\n" +
		"rpcport=" + strconv.Itoa(freePort(t)) + "\n" // no node there, and no .cookie in dir
	if err := os.WriteFile(filepath.Join(dir, "fiercoin.conf"), []byte(conf), 0o600); err != nil {
		t.Fatal(err)
	}
	addr := startExplorer(t, dir)

	for path, file := range map[string]string{"/": "web/index.html", "/wallet/": "web/wallet/index.html"} {
		resp, body := fetchWebsite(t, addr, path)
		if resp.StatusCode != http.StatusOK || !bytes.Equal(body, embedded(t, file)) {
			t.Errorf("GET %s: %d, not the page %s", path, resp.StatusCode, file)
		}
	}

	resp, body := fetchWebsite(t, addr, "/api/status")
	var answer struct {
		Error string `json:"error"`
	}
	if resp.StatusCode != http.StatusServiceUnavailable || json.Unmarshal(body, &answer) != nil {
		t.Fatalf("GET /api/status: %d %q, want 503 with a JSON error", resp.StatusCode, body)
	}
	if !strings.Contains(answer.Error, "login cookie") {
		t.Errorf("GET /api/status: %q doesn't say the explorer is waiting for FierCoin's login cookie", answer.Error)
	}
	if resp.Header.Get("Access-Control-Allow-Origin") != "*" {
		t.Errorf("GET /api/status: the phone apps can't read the answer (Access-Control-Allow-Origin %q)", resp.Header.Get("Access-Control-Allow-Origin"))
	}
}

// Once the explorer has logged in to its node and read the blockchain, /api/ is answered from the
// node as before.
func TestAPIAnswersOnceTheNodeAnswers(t *testing.T) {
	checkAPIAnswers(t, "explorer", "rpcuser=explorer\nrpcpassword=secret\n")
}

// A node given only an rpcpassword= (for the wrap bridge, say) makes no .cookie and takes that
// password with an empty user name, as fiercoin-cli and the server's keeper send it. The explorer
// must log in the same way instead of waiting for a cookie that never comes.
func TestLogsInWithRPCPasswordAndNoRPCUser(t *testing.T) {
	checkAPIAnswers(t, "", "# for the wrap bridge\nrpcpassword=secret\n")
}

// A developer runs the explorer with -regtest against a node on FierCoin's private test network.
// Since 0.21.4.4 that node answers RPC on FierCoin's own port, 29443, not on Litecoin's 19443
// (fiercoin-regtest-ports.patch). The explorer must find it there, and log in with the cookie the
// node writes in its regtest folder.
func TestRegtestFindsTheNodeOnFierCoinsOwnPort(t *testing.T) {
	ln, err := net.Listen("tcp", "127.0.0.1:29443")
	if err != nil {
		t.Skipf("port 29443 is in use here (%v), so this test can't stand in for a test-network node", err)
	}
	serveFakeNode(t, ln, "__cookie__")

	dir := t.TempDir()
	if err := os.MkdirAll(filepath.Join(dir, "regtest"), 0o700); err != nil {
		t.Fatal(err)
	}
	if err := os.WriteFile(filepath.Join(dir, "regtest", ".cookie"), []byte("__cookie__:secret"), 0o600); err != nil {
		t.Fatal(err)
	}
	waitForAPIStatus(t, startExplorer(t, dir, "-regtest"))
}

// checkAPIAnswers runs the explorer with login (fiercoin.conf lines) against a fake node that takes
// only the user name user and the password secret, and checks that /api/status answers from it.
func checkAPIAnswers(t *testing.T, user, login string) {
	t.Helper()
	ln, err := net.Listen("tcp", "127.0.0.1:0")
	if err != nil {
		t.Fatal(err)
	}
	serveFakeNode(t, ln, user)

	dir := t.TempDir()
	conf := "server=1\ntxindex=1\n" + login + "rpcport=" + strconv.Itoa(ln.Addr().(*net.TCPAddr).Port) + "\n"
	if err := os.WriteFile(filepath.Join(dir, "fiercoin.conf"), []byte(conf), 0o600); err != nil {
		t.Fatal(err)
	}
	st := waitForAPIStatus(t, startExplorer(t, dir))
	if st.Blocks == nil || *st.Blocks != 0 || st.Indexed == nil || *st.Indexed != 0 || st.Version != "/FierCoinCore:0.21.4.3/" {
		t.Errorf("GET /api/status: blocks %v, indexed %v, version %q; want 0, 0 and the node's version", st.Blocks, st.Indexed, st.Version)
	}
}

// serveFakeNode answers on ln as a FierCoin node holding only its first block, and only to the
// user name user with the password secret. It stops when the test ends.
func serveFakeNode(t *testing.T, ln net.Listener, user string) {
	t.Helper()
	const hash = "8a5d3e8d4c1a3b1e2f9a0c7b6d5e4f3a2b1c0d9e8f7a6b5c4d3e2f1a0b9c8d7e"
	const txid = "4a5e1e4baab89f3a32518a88c31bc87f618f76673e2cc77ab2127b7afdeda33b"
	block := `{"hash":"` + hash + `","confirmations":1,"height":0,"version":1,"merkleroot":"` + txid + `",` +
		`"time":1796500000,"mediantime":1796500000,"nonce":0,"bits":"1e0ffff0","difficulty":0.000244,` +
		`"nTx":1,"size":204,"strippedsize":204,"weight":816,"tx":[{"txid":"` + txid + `","hash":"` + txid + `",` +
		`"version":1,"size":123,"vsize":123,"weight":492,"locktime":0,"vin":[{"coinbase":"04ffff001d0104","sequence":4294967295}],` +
		`"vout":[{"value":50.00000000,"n":0,"scriptPubKey":{"asm":"","hex":"","type":"witness_v0_keyhash",` +
		`"address":"firc1qz7a9rv4nw9426r4cmmv3paqsavf8ttsapc6e38"}}]}]}`
	answers := map[string]string{
		"getblockcount":      `0`,
		"getblockhash":       `"` + hash + `"`,
		"getbestblockhash":   `"` + hash + `"`,
		"getblock":           block,
		"getblockchaininfo":  `{"chain":"main","blocks":0,"headers":0,"bestblockhash":"` + hash + `","difficulty":0.000244,"mediantime":1796500000,"initialblockdownload":false,"warnings":""}`,
		"getnetworkinfo":     `{"version":210403,"subversion":"/FierCoinCore:0.21.4.3/","warnings":""}`,
		"getconnectioncount": `3`,
		"getnetworkhashps":   `120.5`,
		"getmempoolinfo":     `{"loaded":true,"size":0,"bytes":0}`,
	}
	node := &http.Server{Handler: http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		if u, p, _ := r.BasicAuth(); u != user || p != "secret" {
			w.WriteHeader(http.StatusUnauthorized) // as fiercoind answers a wrong login
			return
		}
		var req struct {
			Method string `json:"method"`
		}
		json.NewDecoder(r.Body).Decode(&req)
		if result, ok := answers[req.Method]; ok {
			io.WriteString(w, `{"result":`+result+`,"error":null,"id":"explorer"}`)
			return
		}
		w.WriteHeader(http.StatusNotFound)
		io.WriteString(w, `{"result":null,"error":{"code":-32601,"message":"Method not found"},"id":"explorer"}`)
	})}
	go node.Serve(ln)
	t.Cleanup(func() { node.Close() })
}

// apiStatus is the part of /api/status these tests read.
type apiStatus struct {
	Blocks  *int   `json:"blocks"`
	Indexed *int   `json:"indexed"`
	Version string `json:"version"`
}

// waitForAPIStatus waits up to 10 seconds for the explorer's /api/status to answer 200 (it answers
// 503 while it waits for its node), and returns the answer.
func waitForAPIStatus(t *testing.T, addr string) apiStatus {
	t.Helper()
	for deadline := time.Now().Add(10 * time.Second); ; time.Sleep(100 * time.Millisecond) {
		resp, body := fetchWebsite(t, addr, "/api/status")
		if resp.StatusCode == http.StatusOK {
			var st apiStatus
			if err := json.Unmarshal(body, &st); err != nil {
				t.Fatalf("GET /api/status: %q", body)
			}
			return st
		}
		if time.Now().After(deadline) {
			t.Fatalf("GET /api/status: still %d %q", resp.StatusCode, body)
		}
	}
}
