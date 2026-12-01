package main

import (
	"bytes"
	"compress/gzip"
	"encoding/json"
	"net"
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
