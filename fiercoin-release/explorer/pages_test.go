package main

import (
	"io/fs"
	"net/http"
	"net/http/httptest"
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
