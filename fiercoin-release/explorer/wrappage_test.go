package main

import (
	"io/fs"
	"net/http"
	"net/http/httptest"
	"regexp"
	"strings"
	"testing"
)

// The explorer's own /wrap.html only sends people to the website's wrap page: wrapping and
// unwrapping happen there, so there is one page to keep right, with its styling.
func TestExplorerWrapPageLinksToTheWebsite(t *testing.T) {
	sub, err := fs.Sub(webFiles, "web")
	if err != nil {
		t.Fatal(err)
	}
	rec := httptest.NewRecorder()
	http.FileServer(http.FS(sub)).ServeHTTP(rec, httptest.NewRequest("GET", "/wrap.html", nil))
	if rec.Code != http.StatusOK {
		t.Fatalf("GET /wrap.html: %d", rec.Code)
	}
	page := rec.Body.String()
	const site = "https://nest4fier.github.io/gittest/fiercoin/wrap.html"
	if !strings.Contains(page, `href="`+site+`"`) {
		t.Errorf("the page doesn't link to %s", site)
	}
	// The wrapped coin is wFIER, on Base. The page used to say wFIERC on BNB Smart Chain, which would
	// send people to look for the wrong coin on the wrong network.
	for _, s := range []string{"wFIER", "Base"} {
		if !regexp.MustCompile(`\b` + s + `\b`).MatchString(page) {
			t.Errorf("the page doesn't say %s", s)
		}
	}
	for _, s := range []string{"wFIERC", "WFIRC", "BNB", "Binance", "BSC", "BEP-20"} {
		if strings.Contains(strings.ToLower(page), strings.ToLower(s)) {
			t.Errorf("the page still says %s: the wrapped coin is wFIER, on Base", s)
		}
	}
	// None of the wrap page's workings: no deposit address, no wallet calls, no scripts at all.
	for _, s := range []string{"firc1ql00f5dqvxenlrlelme62q3pglerff2yy3mncyp", "eth_sendTransaction", "/api/wrap", "<script"} {
		if strings.Contains(page, s) {
			t.Errorf("the page still has %q", s)
		}
	}
}
