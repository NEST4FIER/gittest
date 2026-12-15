// The website opens before the explorer is ready. Until it has logged in to its node and read the
// blockchain, the pages (the explorer's, the web wallet's, the Pay page) are served, and /api/
// answers 503 with what the explorer is waiting for. The explorer used to open its website only
// once it was ready, so on the server, while it waited for its node, Caddy found nothing on
// 127.0.0.1:8080 and every page, the iPhone web wallet's included, was a blank 502.
package main

import (
	"net/http"
	"strings"
	"sync/atomic"
)

type gate struct {
	pages http.Handler                  // the website's files, served from the start
	full  atomic.Pointer[http.ServeMux] // the whole website, once the explorer is ready
	why   atomic.Pointer[string]        // what the explorer is waiting for until then
}

func newGate(pages http.Handler) *gate {
	g := &gate{pages: pages}
	g.waiting("starting")
	return g
}

// waiting says what the explorer is waiting for. /api/ tells it until open.
func (g *gate) waiting(why string) { g.why.Store(&why) }

// open hands the whole website to mux.
func (g *gate) open(mux *http.ServeMux) { g.full.Store(mux) }

func (g *gate) ServeHTTP(w http.ResponseWriter, r *http.Request) {
	if mux := g.full.Load(); mux != nil {
		mux.ServeHTTP(w, r)
		return
	}
	if !strings.HasPrefix(r.URL.Path, "/api/") {
		g.pages.ServeHTTP(w, r)
		return
	}
	allowAnyOrigin(w) // the phone apps call from pages of their own: let them read why
	writeErr(w, http.StatusServiceUnavailable, "The FierCoin server is starting. Please try again in a minute. ("+*g.why.Load()+")")
}
