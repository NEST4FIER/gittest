package main

import (
	"io/fs"
	"net/http"
	"net/http/httptest"
	"net/url"
	"path"
	"regexp"
	"strings"
	"testing"
)

// getPage asks the explorer's website for one of its own files, as a browser would.
func getPage(t *testing.T, path string) *httptest.ResponseRecorder {
	t.Helper()
	sub, err := fs.Sub(webFiles, "web")
	if err != nil {
		t.Fatal(err)
	}
	rec := httptest.NewRecorder()
	http.FileServer(http.FS(sub)).ServeHTTP(rec, httptest.NewRequest("GET", path, nil))
	return rec
}

// The search box did nothing but reload the page: doSearch is async, so onsubmit="return doSearch()"
// returned a promise, never false, and the browser sent the form itself to /?#/ before the answer
// came. The form must always say false on its own, whatever doSearch gives back.
func TestSearchDoesNotReloadThePage(t *testing.T) {
	page := getPage(t, "/").Body.String()
	form := regexp.MustCompile(`<form[^>]*>`).FindString(page)
	if form == "" {
		t.Fatal("the page has no search form")
	}
	if !strings.Contains(form, `onsubmit="doSearch(); return false"`) {
		t.Errorf("the search form is %s\nwant onsubmit=\"doSearch(); return false\", or the browser reloads the page and the search is lost", form)
	}
	if strings.Contains(page, "return doSearch()") {
		t.Error("the page returns doSearch(), which is a promise and not false")
	}
}

// What the pages load: pictures, scripts, styles and icons, and the files the styles name in turn.
var (
	tagLoads  = regexp.MustCompile(`<(?:img|script|link)\b[^>]*?\s(?:src|href)="([^"]+)"`)
	codeLoads = regexp.MustCompile(`fetch\('([^'/][^']*)'\)`) // fetch('world.svg'), but not fetch('/api/...
	cssLoads  = regexp.MustCompile(`url\(["']?([^"')]+)["']?\)`)
)

// The look is in files of its own (styles, the lettering, the coin). Every file that a page names must
// be there, with the type a browser asks for (it refuses a style that isn't text/css), and it must be
// served from the start: while the server waits for its node, only the gate answers (gate.go).
func TestPagesFilesAreServed(t *testing.T) {
	sub, err := fs.Sub(webFiles, "web")
	if err != nil {
		t.Fatal(err)
	}
	pages := http.FileServer(http.FS(sub))
	opened := newGate(pages)
	mux := http.NewServeMux()
	mux.Handle("/", pages)
	opened.open(mux)
	types := map[string]string{".css": "text/css", ".js": "javascript", ".svg": "image/svg+xml", ".png": "image/png", ".woff2": "font/woff2"}

	for when, site := range map[string]http.Handler{"while the server is starting": newGate(pages), "once it is open": opened} {
		get := func(p string) *httptest.ResponseRecorder {
			rec := httptest.NewRecorder()
			site.ServeHTTP(rec, httptest.NewRequest("GET", p, nil))
			return rec
		}
		for _, page := range []string{"/", "/wrap.html", "/pay/"} {
			rec := get(page)
			if rec.Code != http.StatusOK || !strings.HasPrefix(rec.Header().Get("Content-Type"), "text/html") {
				t.Errorf("%s, %s: %d %s", when, page, rec.Code, rec.Header().Get("Content-Type"))
				continue
			}
			type load struct{ from, name string }
			var todo []load
			seen := map[string]bool{}
			body := rec.Body.String()
			for _, m := range append(tagLoads.FindAllStringSubmatch(body, -1), codeLoads.FindAllStringSubmatch(body, -1)...) {
				todo = append(todo, load{page, m[1]})
			}
			for len(todo) > 0 {
				l := todo[0]
				todo = todo[1:]
				if strings.HasPrefix(l.name, "data:") {
					continue
				}
				base, _ := url.Parse(l.from)
				u, err := base.Parse(l.name)
				if err != nil {
					t.Errorf("%s names %q: %v", l.from, l.name, err)
					continue
				}
				if u.Host != "" {
					t.Errorf("%s loads %s from another website: the explorer's pages only use their own files", l.from, u)
					continue
				}
				if seen[u.Path] {
					continue
				}
				seen[u.Path] = true
				ext := path.Ext(u.Path)
				rec := get(u.Path)
				if got := rec.Header().Get("Content-Type"); rec.Code != http.StatusOK || types[ext] == "" || !strings.Contains(got, types[ext]) {
					t.Errorf("%s: %s loads %s and gets %d %q, want 200 and %q", when, l.from, u.Path, rec.Code, got, types[ext])
				}
				if ext == ".css" {
					for _, m := range cssLoads.FindAllStringSubmatch(rec.Body.String(), -1) {
						todo = append(todo, load{u.Path, m[1]})
					}
				}
			}
			// The gold look: both styles, the lettering and the small coin are on every page.
			for _, f := range []string{"/fier-gold.css", "/explorer.css", "/fonts/cinzel-fier.woff2", "/logo-small.svg"} {
				if !seen[f] {
					t.Errorf("%s doesn't load %s", page, f)
				}
			}
			if page == "/pay/" {
				for _, f := range []string{"/wallet/qrcode.js", "/wallet/fierpay.js"} {
					if !seen[f] {
						t.Errorf("the pay page doesn't load %s: no QR code without it", f)
					}
				}
			}
		}
	}
}

// The country list and the map are free to use as long as the Network page says where they come from.
func TestNetworkPageKeepsItsCredits(t *testing.T) {
	page := getPage(t, "/").Body.String()
	for _, s := range []string{`<a href="https://db-ip.com" target="_blank" rel="noopener">IP Geolocation by DB-IP</a> list (CC BY 4.0)`, "Map shapes from Natural Earth."} {
		if !strings.Contains(page, s) {
			t.Errorf("the Network page no longer says %q", s)
		}
	}
}
