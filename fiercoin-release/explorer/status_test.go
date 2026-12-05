package main

import (
	"encoding/json"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"testing"
)

// /api/status reports the node's version, headers, IBD state and warnings next to the block count.
func TestStatusVersion(t *testing.T) {
	node := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		var req struct {
			Method string `json:"method"`
		}
		json.NewDecoder(r.Body).Decode(&req)
		switch req.Method {
		case "getblockchaininfo":
			w.Write([]byte(`{"result":{"chain":"main","blocks":5531,"headers":5531,"difficulty":0.00033,"mediantime":1796501068,"initialblockdownload":false,"warnings":""},"error":null}`))
		case "getnetworkinfo":
			w.Write([]byte(`{"result":{"version":210402,"subversion":"/FierCoinCore:0.21.4.2/","warnings":""},"error":null}`))
		case "getconnectioncount":
			w.Write([]byte(`{"result":4,"error":null}`))
		case "getnetworkhashps":
			w.Write([]byte(`{"result":5971.4,"error":null}`))
		case "getmempoolinfo":
			w.Write([]byte(`{"result":{"size":0},"error":null}`))
		default:
			w.Write([]byte(`{"result":null,"error":{"code":-32601,"message":"Method not found"}}`))
		}
	}))
	defer node.Close()
	s := &server{rpc: &rpcClient{url: node.URL + "/", http: node.Client()}, ix: newIndex()}
	s.vaults = newVaultBook(filepath.Join(t.TempDir(), "vaults.json"), "firc")
	rec := httptest.NewRecorder()
	s.status(rec, httptest.NewRequest("GET", "/api/status", nil))
	var st struct {
		Blocks   int    `json:"blocks"`
		Headers  int    `json:"headers"`
		Version  string `json:"version"`
		Warnings string `json:"warnings"`
		IBD      bool   `json:"ibd"`
	}
	if err := json.Unmarshal(rec.Body.Bytes(), &st); err != nil {
		t.Fatal(err)
	}
	if st.Blocks != 5531 || st.Headers != 5531 || st.Version != "/FierCoinCore:0.21.4.2/" || st.Warnings != "" || st.IBD {
		t.Fatalf("status: %s", rec.Body.String())
	}
}
