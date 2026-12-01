package main

import (
	"bytes"
	"compress/gzip"
	"encoding/json"
	"net"
	"net/http"
	"net/http/httptest"
	"os"
	"path/filepath"
	"strings"
	"testing"
	"time"
)

const testGeoCSV = `0.0.0.0,0.255.255.255,ZZ
1.0.0.0,1.0.0.255,AU
5.0.0.0,5.255.255.255,DE
::,1fff:ffff:ffff:ffff:ffff:ffff:ffff:ffff,ZZ
2001:db8::,2001:db8:ffff:ffff:ffff:ffff:ffff:ffff,NL
not,a,line
`

func testGeo(t *testing.T) *geoDB {
	// Gzipped, as the installer downloads it.
	var buf bytes.Buffer
	gz := gzip.NewWriter(&buf)
	gz.Write([]byte(testGeoCSV))
	gz.Close()
	path := filepath.Join(t.TempDir(), "dbip-country-lite.csv.gz")
	os.WriteFile(path, buf.Bytes(), 0o644)
	db, err := loadGeo(path)
	if err != nil {
		t.Fatal(err)
	}
	return db
}

func TestGeo(t *testing.T) {
	db := testGeo(t)
	if len(db.v4) != 3 || len(db.v6) != 2 {
		t.Fatalf("ranges: %d %d", len(db.v4), len(db.v6))
	}
	for ip, want := range map[string]string{
		"1.0.0.7": "AU", "1.0.0.255": "AU", "1.0.1.0": "", "5.6.7.8": "DE", "0.1.2.3": "", "9.9.9.9": "",
		"2001:db8::1": "NL", "2002::1": "", "::1": "", "::ffff:5.1.2.3": "DE",
	} {
		if got := db.country(net.ParseIP(ip)); got != want {
			t.Errorf("%s: %q, want %q", ip, got, want)
		}
	}
	var none *geoDB
	if none.country(net.ParseIP("5.6.7.8")) != "" {
		t.Fatal("no list, no country")
	}
}

func TestCountPeers(t *testing.T) {
	peers := []peerInfo{
		{Addr: "5.6.7.8:29333", Network: "ipv4"},
		{Addr: "5.9.9.9:41000", Network: "ipv4"},
		{Addr: "[2001:db8::5]:29333", Network: "ipv6"},
		{Addr: "abcdefghijklmnopqrstuvwxyz234567abcdefghijklmnopqrstuvwx.onion:29333", Network: "onion"},
		{Addr: "127.0.0.1:51234", Network: "ipv4"}, // through Tor
		{Addr: "192.168.1.5:29333", Network: "ipv4"},
		{Addr: "9.9.9.9:29333", Network: "ipv4"},
	}
	c := countPeers(peers, testGeo(t))
	b, _ := json.Marshal(c)
	if c.Total != 7 || c.Countries["DE"] != 2 || c.Countries["NL"] != 1 || c.Private != 3 || c.Unknown != 1 || !c.HaveGeo {
		t.Fatalf("counts: %s", b)
	}
	if strings.Contains(string(b), "5.6.7.8") || strings.Contains(string(b), "2001:db8") {
		t.Fatalf("an address got out: %s", b)
	}
	c = countPeers(peers, nil)
	if c.HaveGeo || len(c.Countries) != 0 || c.Unknown != 4 || c.Private != 3 {
		t.Fatalf("without a country list: %+v", c)
	}
}

func TestStats(t *testing.T) {
	now := time.Date(2026, 11, 30, 12, 0, 0, 0, time.UTC)
	at := func(s string) int64 { tm, _ := time.Parse("2006-01-02 15:04", s); return tm.Unix() }
	ix := newIndex()
	ix.blocks = []blockSum{
		{Height: 0, Time: at("2026-10-01 00:00"), NTx: 1},
		{Height: 1, Time: at("2026-10-02 08:00"), NTx: 5, Miner: "old"}, // 4 payments, before the 30 days
		{Height: 2, Time: at("2026-11-25 09:00"), NTx: 1, Miner: "B"},
		{Height: 3, Time: at("2026-11-29 10:00"), NTx: 3, Miner: "A"}, // 2 payments, yesterday
		{Height: 4, Time: at("2026-11-30 11:00"), NTx: 2, Miner: "A"}, // 1 payment, today
	}
	s := &server{ix: ix, now: func() time.Time { return now }, mtp: func() int64 { return now.Unix() }}
	rec := httptest.NewRecorder()
	s.stats(rec, httptest.NewRequest("GET", "/api/stats", nil))
	var st struct {
		Height   int            `json:"height"`
		Since    int64          `json:"since"`
		Payments map[string]int `json:"payments"`
		Blocks   int            `json:"blocks_day"`
		Miners   int            `json:"miners_week"`
		Days     []dayStat      `json:"days"`
		Welcome  *int           `json:"welcome_given"`
	}
	json.Unmarshal(rec.Body.Bytes(), &st)
	if st.Height != 4 || st.Since != at("2026-10-01 00:00") || st.Payments["total"] != 7 || st.Payments["week"] != 3 || st.Payments["day"] != 1 || st.Blocks != 1 || st.Miners != 2 || st.Welcome != nil {
		t.Fatalf("stats: %s", rec.Body.String())
	}
	if len(st.Days) != 30 || st.Days[0].Day != "2026-11-01" || st.Days[29] != (dayStat{"2026-11-30", 1, 1}) || st.Days[28] != (dayStat{"2026-11-29", 2, 1}) || st.Days[24] != (dayStat{"2026-11-25", 0, 1}) {
		t.Fatalf("days: %+v", st.Days)
	}
}

// The server's own miner used a new address for each block; it still counts as one miner.
func TestStatsOwnMiner(t *testing.T) {
	now := time.Date(2026, 11, 30, 12, 0, 0, 0, time.UTC)
	ix := newIndex()
	ix.blocks = []blockSum{{Height: 0, Time: now.Add(-60 * 24 * time.Hour).Unix(), NTx: 1}}
	for i, m := range []string{"K1", "A", "K2", "K3", "A", "B", "K1", "old"} {
		age := time.Duration(8-i) * 20 * time.Hour // the first is 160 hours old, the last 20
		if m == "old" {
			age = 8 * 24 * time.Hour // before this week
		}
		ix.blocks = append(ix.blocks, blockSum{Height: i + 1, Time: now.Add(-age).Unix(), NTx: 1, Miner: m})
	}
	keeper := map[string]bool{"K1": true, "K2": true, "K3": true, "K9": true}
	s := &server{ix: ix, now: func() time.Time { return now }, mtp: func() int64 { return now.Unix() }, own: func() map[string]bool { return keeper }}
	var st struct {
		Miners int `json:"miners_week"`
		Own    int `json:"server_blocks_week"`
	}
	rec := httptest.NewRecorder()
	s.stats(rec, httptest.NewRequest("GET", "/api/stats", nil))
	json.Unmarshal(rec.Body.Bytes(), &st)
	if st.Miners != 3 || st.Own != 4 { // A, B and this server
		t.Fatalf("with the keeper's addresses: %s", rec.Body.String())
	}
	keeper = nil // a PC, or a server whose keeper never mined
	rec = httptest.NewRecorder()
	s.stats(rec, httptest.NewRequest("GET", "/api/stats", nil))
	json.Unmarshal(rec.Body.Bytes(), &st)
	if st.Miners != 5 || st.Own != 0 {
		t.Fatalf("without: %s", rec.Body.String())
	}
}

// keeperAddrs asks the node's welcome wallet for the "keeper" addresses, at most once a minute.
func TestKeeperAddrs(t *testing.T) {
	calls, missing := 0, false
	node := httptest.NewServer(http.HandlerFunc(func(w http.ResponseWriter, r *http.Request) {
		calls++
		var req struct {
			Method string        `json:"method"`
			Params []interface{} `json:"params"`
		}
		json.NewDecoder(r.Body).Decode(&req)
		switch {
		case missing:
			w.Write([]byte(`{"result":null,"error":{"code":-18,"message":"Requested wallet does not exist or is not loaded"}}`))
		case r.URL.Path != "/wallet/welcome" || req.Method != "getaddressesbylabel" || len(req.Params) != 1 || req.Params[0] != "keeper":
			t.Errorf("asked %s %s %v", r.URL.Path, req.Method, req.Params)
			w.Write([]byte(`{"result":null,"error":{"code":-32601,"message":"Method not found"}}`))
		default:
			w.Write([]byte(`{"result":{"firc1qk1":{"purpose":"receive"},"firc1qk2":{"purpose":"receive"}},"error":null}`))
		}
	}))
	defer node.Close()
	rpc := &rpcClient{url: node.URL + "/", http: node.Client()}

	own := keeperAddrs(rpc)
	if got := own(); len(got) != 2 || !got["firc1qk1"] || !got["firc1qk2"] {
		t.Fatalf("got %v", got)
	}
	own()
	if calls != 1 {
		t.Fatalf("asked the node %d times in a minute", calls)
	}
	missing = true
	if got := keeperAddrs(rpc)(); got != nil {
		t.Fatalf("no welcome wallet, but got %v", got)
	}
}
