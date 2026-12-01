// Numbers for the Network page.
//
//	GET /api/stats   -> payments today, this week and in all, blocks today, miners this week
//	                    (this server's own mining counts as one), payments and blocks per day
//	                    for 30 days, welcome gifts given, coins locked
//	GET /api/network -> how many computers this node is connected to, counted by country
//
// The network numbers are counts only: no IP address ever leaves this server.
package main

import (
	"encoding/json"
	"net"
	"net/http"
	"strings"
	"sync"
	"time"
)

// The server's own miner (server/bin/fiercoin-keeper) mines into the node's "welcome" wallet,
// to addresses labelled "keeper". Keepers before December 2026 took a new address for every
// block, so "miners this week" counted each of those blocks as another miner.
const keeperWallet, keeperLabel = "welcome", "keeper"

// keeperAddrs gives the keeper's addresses, asking the node at most once a minute. A node with
// no such wallet or label (a PC, or a server whose keeper never mined) has none.
func keeperAddrs(rpc *rpcClient) func() map[string]bool {
	var mu sync.Mutex
	var at time.Time
	var addrs map[string]bool
	return func() map[string]bool {
		mu.Lock()
		defer mu.Unlock()
		if !at.IsZero() && time.Since(at) < time.Minute {
			return addrs
		}
		at = time.Now()
		var got map[string]json.RawMessage
		if err := rpc.walletInto(keeperWallet, &got, "getaddressesbylabel", keeperLabel); err != nil {
			return addrs // an address that was the keeper's still is
		}
		m := make(map[string]bool, len(got))
		for a := range got {
			m[a] = true
		}
		addrs = m
		return addrs
	}
}

type dayStat struct {
	Day      string `json:"day"`
	Payments int    `json:"payments"`
	Blocks   int    `json:"blocks"`
}

const statDays = 30

func (s *server) clock() time.Time {
	if s.now != nil {
		return s.now()
	}
	return time.Now()
}

func (s *server) stats(w http.ResponseWriter, r *http.Request) {
	allowAnyOrigin(w)
	now := s.clock().UTC()
	today := time.Date(now.Year(), now.Month(), now.Day(), 0, 0, 0, 0, time.UTC)
	start := today.AddDate(0, 0, -(statDays - 1))
	series := make([]dayStat, statDays)
	var total, day, week, blocksDay, ownWeek int
	miners := map[string]bool{}
	var own map[string]bool
	if s.own != nil {
		own = s.own() // asks the node, so before taking the index's lock
	}
	s.ix.mu.RLock()
	height := len(s.ix.blocks) - 1
	var since int64
	if height >= 0 {
		since = s.ix.blocks[0].Time
	}
	for _, b := range s.ix.blocks {
		p := b.NTx - 1 // every transaction but the block's own mining reward
		if p < 0 {
			p = 0
		}
		total += p
		age := now.Unix() - b.Time
		if age < 86400 {
			day += p
			blocksDay++
		}
		if age < 7*86400 {
			week += p
			if own[b.Miner] {
				ownWeek++
			} else if b.Miner != "" {
				miners[b.Miner] = true
			}
		}
		if d := int((b.Time - start.Unix()) / 86400); b.Time >= start.Unix() && d < statDays {
			series[d].Payments += p
			series[d].Blocks++
		}
	}
	s.ix.mu.RUnlock()
	for d := range series {
		series[d].Day = start.AddDate(0, 0, d).Format("2006-01-02")
	}
	minersWeek := len(miners)
	if ownWeek > 0 {
		minersWeek++ // this server's own mining is one miner, whatever addresses it used
	}
	_, locked := s.vaultRows(s.medianTime(), "", false)
	out := map[string]interface{}{
		"height": height, "since": since,
		"payments":   map[string]int{"day": day, "week": week, "total": total},
		"blocks_day": blocksDay, "miners_week": minersWeek, "server_blocks_week": ownWeek, "days": series,
		"locked": float64(locked) / 1e8,
	}
	if s.welcome != nil {
		out["welcome_given"] = s.welcome.given()
	}
	writeJSON(w, out)
}

type peerInfo struct {
	Addr    string `json:"addr"`
	Network string `json:"network"`
}

type peerCount struct {
	Total     int            `json:"total"`
	Countries map[string]int `json:"countries"`
	Private   int            `json:"private"` // through Tor, or on a local network
	Unknown   int            `json:"unknown"` // the country list doesn't say
	HaveGeo   bool           `json:"geo"`
}

// countPeers counts connected computers by country. Their addresses are only looked up here.
func countPeers(peers []peerInfo, geo *geoDB) peerCount {
	c := peerCount{Total: len(peers), Countries: map[string]int{}, HaveGeo: geo != nil}
	for _, p := range peers {
		host := p.Addr
		if h, _, err := net.SplitHostPort(p.Addr); err == nil {
			host = h
		}
		ip := net.ParseIP(host)
		switch {
		case p.Network == "onion" || strings.HasSuffix(host, ".onion") || p.Network == "i2p":
			c.Private++
		case ip == nil:
			c.Unknown++
		case ip.IsLoopback() || ip.IsPrivate() || ip.IsLinkLocalUnicast():
			c.Private++ // Tor connections to this node's .onion arrive from 127.0.0.1
		default:
			if cc := geo.country(ip); cc != "" {
				c.Countries[cc]++
			} else {
				c.Unknown++
			}
		}
	}
	return c
}

func (s *server) network(w http.ResponseWriter, r *http.Request) {
	allowAnyOrigin(w)
	s.netMu.Lock()
	defer s.netMu.Unlock()
	if s.netBody != nil && s.clock().Sub(s.netAt) < time.Minute {
		writeJSON(w, s.netBody)
		return
	}
	var peers []peerInfo
	if err := s.rpc.into(&peers, "getpeerinfo"); err != nil {
		writeErr(w, 502, "The node didn't answer.")
		return
	}
	c := countPeers(peers, s.geo.Load())
	s.netBody, s.netAt = &c, s.clock()
	writeJSON(w, c)
}
