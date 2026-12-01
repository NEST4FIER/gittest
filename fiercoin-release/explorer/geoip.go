// Which country an IP address is in, for the Network page's map. Uses the free DB-IP
// "IP to Country Lite" list (CC BY 4.0, https://db-ip.com), which the server installer
// downloads (start the Explorer with -geoip <file>). Lines look like "1.0.0.0,1.0.0.255,AU".
// Only counts per country are ever shown, never an address.
package main

import (
	"bufio"
	"bytes"
	"compress/gzip"
	"io"
	"net"
	"os"
	"sort"
	"strings"
)

type geoRange4 struct {
	start, end uint32
	cc         [2]byte
}

type geoRange6 struct {
	start, end [16]byte
	cc         [2]byte
}

type geoDB struct {
	v4 []geoRange4
	v6 []geoRange6
}

func loadGeo(path string) (*geoDB, error) {
	f, err := os.Open(path)
	if err != nil {
		return nil, err
	}
	defer f.Close()
	var r io.Reader = bufio.NewReaderSize(f, 1<<16)
	if strings.HasSuffix(path, ".gz") {
		gz, err := gzip.NewReader(r)
		if err != nil {
			return nil, err
		}
		defer gz.Close()
		r = gz
	}
	return readGeo(r)
}

func readGeo(r io.Reader) (*geoDB, error) {
	db := &geoDB{}
	sc := bufio.NewScanner(r)
	sc.Buffer(make([]byte, 64*1024), 1<<20)
	for sc.Scan() {
		parts := strings.Split(strings.TrimSpace(sc.Text()), ",")
		if len(parts) != 3 || len(parts[2]) != 2 {
			continue
		}
		a, b := net.ParseIP(parts[0]), net.ParseIP(parts[1])
		if a == nil || b == nil {
			continue
		}
		cc := [2]byte{parts[2][0], parts[2][1]}
		if a4, b4 := a.To4(), b.To4(); a4 != nil && b4 != nil && !strings.Contains(parts[0], ":") {
			db.v4 = append(db.v4, geoRange4{start: ip4(a4), end: ip4(b4), cc: cc})
			continue
		}
		var g geoRange6
		copy(g.start[:], a.To16())
		copy(g.end[:], b.To16())
		g.cc = cc
		db.v6 = append(db.v6, g)
	}
	if err := sc.Err(); err != nil {
		return nil, err
	}
	sort.Slice(db.v4, func(i, j int) bool { return db.v4[i].start < db.v4[j].start })
	sort.Slice(db.v6, func(i, j int) bool { return bytes.Compare(db.v6[i].start[:], db.v6[j].start[:]) < 0 })
	return db, nil
}

func ip4(b net.IP) uint32 {
	return uint32(b[0])<<24 | uint32(b[1])<<16 | uint32(b[2])<<8 | uint32(b[3])
}

// country gives the two-letter code of an address's country, or "" if it isn't known.
func (db *geoDB) country(ip net.IP) string {
	if db == nil || ip == nil {
		return ""
	}
	cc := [2]byte{}
	if v4 := ip.To4(); v4 != nil {
		x := ip4(v4)
		i := sort.Search(len(db.v4), func(i int) bool { return db.v4[i].start > x }) - 1
		if i >= 0 && x <= db.v4[i].end {
			cc = db.v4[i].cc
		}
	} else {
		var x [16]byte
		copy(x[:], ip.To16())
		i := sort.Search(len(db.v6), func(i int) bool { return bytes.Compare(db.v6[i].start[:], x[:]) > 0 }) - 1
		if i >= 0 && bytes.Compare(x[:], db.v6[i].end[:]) <= 0 {
			cc = db.v6[i].cc
		}
	}
	if cc == ([2]byte{}) || cc == [2]byte{'Z', 'Z'} {
		return ""
	}
	return string(cc[:])
}
