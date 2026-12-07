package main

// wrap.go — /api/wrap/* endpoints for the Wrapped FierCoin (wFIERC) bridge.
//
// /api/wrap/custodian   – returns the FierCoin address users send FIRC to
// /api/wrap/supply      – returns wFIERC total supply from BSC (cached 60 s)
// /api/wrap/pending     – POST: register { txid, evm_address } for the bridge
//
// WFIRC_CONTRACT_ADDRESS and BSC_RPC_URL are read from the environment.
// If they are absent the endpoints return 503 so the wrap page can warn the user.

import (
	"bytes"
	"encoding/json"
	"fmt"
	"net/http"
	"os"
	"strings"
	"sync"
	"time"
)

type wrapAPI struct {
	contractAddr  string
	custodianAddr string
	polygonRPC    string

	mu           sync.Mutex
	supplyCache  int64
	supplyCacheAt time.Time

	pendingMu sync.Mutex
	pending   map[string]string // txid -> evm address
}

func newWrapAPI() *wrapAPI {
	return &wrapAPI{
		contractAddr:  os.Getenv("WFIRC_CONTRACT_ADDRESS"),
		custodianAddr: os.Getenv("CUSTODIAN_FIRC_ADDR"),
		polygonRPC:    getEnvOrDefault("BSC_RPC_URL", "https://bsc-dataseed.binance.org/"),
		pending:       make(map[string]string),
	}
}

func getEnvOrDefault(key, def string) string {
	if v := os.Getenv(key); v != "" {
		return v
	}
	return def
}

func (w *wrapAPI) configured() bool {
	return w.contractAddr != "" && w.custodianAddr != ""
}

// fetchTotalSupply queries Polygon via eth_call and returns the uint256 value.
func (w *wrapAPI) fetchTotalSupply() (int64, error) {
	// totalSupply() selector: keccak256("totalSupply()")[0:4] = 0x18160ddd
	data := "0x18160ddd"
	payload := map[string]interface{}{
		"jsonrpc": "2.0",
		"id":      1,
		"method":  "eth_call",
		"params": []interface{}{
			map[string]string{"to": w.contractAddr, "data": data},
			"latest",
		},
	}
	body, _ := json.Marshal(payload)
	resp, err := http.Post(w.polygonRPC, "application/json", bytes.NewReader(body))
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
		http.Error(rw, `{"error":"wrap bridge not configured"}`, http.StatusServiceUnavailable)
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
			http.Error(rw, `{"error":"bsc rpc error"}`, http.StatusBadGateway)
			return
		}
		w.mu.Lock()
		w.supplyCache = sats
		w.supplyCacheAt = time.Now()
		w.mu.Unlock()
	}

	rw.Header().Set("Content-Type", "application/json")
	json.NewEncoder(rw).Encode(map[string]interface{}{
		"sats":  sats,
		"firc":  float64(sats) / 1e8,
		"wfirc": float64(sats) / 1e8,
	})
}

func (w *wrapAPI) custodian(rw http.ResponseWriter, r *http.Request) {
	if !w.configured() {
		http.Error(rw, `{"error":"wrap bridge not configured"}`, http.StatusServiceUnavailable)
		return
	}
	rw.Header().Set("Content-Type", "application/json")
	json.NewEncoder(rw).Encode(map[string]string{
		"fiercoin_address":  w.custodianAddr,
		"contract_address": w.contractAddr,
		"bsc_chain_id": "56",
	})
}

// pending: POST { "txid": "...", "evm_address": "0x..." }
// The bridge reads this to know which EVM address to mint to.
func (w *wrapAPI) registerPending(rw http.ResponseWriter, r *http.Request) {
	if r.Method != http.MethodPost {
		http.Error(rw, "POST only", http.StatusMethodNotAllowed)
		return
	}
	var req struct {
		Txid       string `json:"txid"`
		EVMAddress string `json:"evm_address"`
	}
	if err := json.NewDecoder(r.Body).Decode(&req); err != nil || req.Txid == "" || req.EVMAddress == "" {
		http.Error(rw, `{"error":"txid and evm_address required"}`, http.StatusBadRequest)
		return
	}
	w.pendingMu.Lock()
	w.pending[req.Txid] = req.EVMAddress
	w.pendingMu.Unlock()
	rw.Header().Set("Content-Type", "application/json")
	fmt.Fprintf(rw, `{"ok":true}`)
}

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

func (s *server) addWrapAPI(mux *http.ServeMux) {
	w := newWrapAPI()
	mux.HandleFunc("/api/wrap/supply",    corsJSON(w.supply))
	mux.HandleFunc("/api/wrap/custodian", corsJSON(w.custodian))
	mux.HandleFunc("/api/wrap/pending",   corsJSON(w.registerPending))
}
