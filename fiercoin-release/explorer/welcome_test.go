package main

import (
	"encoding/hex"
	"encoding/json"
	"errors"
	"net/http"
	"net/http/httptest"
	"path/filepath"
	"strconv"
	"strings"
	"testing"
	"time"
)

// The same vector is checked by the phone apps' welcome.js test, so both sides agree.
func TestWelcomeHashVector(t *testing.T) {
	h := welcomeHash("1700000000.0011223344556677.0123456789abcdef0123456789abcdef",
		"firc1qxy2kgdygjrsqtzq2n0yrf2493p83kkfjhx0wlh", "12345")
	if got := hex.EncodeToString(h); got != "2b848e4780fde664f3059479a274432ff7ca68321bed05344a5d465fb8f45a2c" {
		t.Fatalf("hash %s", got)
	}
	for in, want := range map[string]int{"ff": 0, "7f": 1, "01": 7, "0080": 8, "000001": 23, "0000": 16} {
		b, _ := hex.DecodeString(in)
		if got := leadingZeroBits(b); got != want {
			t.Errorf("leadingZeroBits(%s) = %d, want %d", in, got, want)
		}
	}
}

type fakeNode struct {
	balance float64
	sent    []string
	fail    bool
}

func testWelcome(t *testing.T, node *fakeNode, clock *time.Time) *welcomeAPI {
	w := newWelcomeAPI(25, 8, filepath.Join(t.TempDir(), "welcome-claims.json"))
	w.now = func() time.Time { return *clock }
	w.valid = func(a string) bool { return strings.HasPrefix(a, "firc1q") }
	w.balance = func() (float64, error) { return node.balance, nil }
	w.send = func(a string, amt float64) (string, error) {
		if node.fail {
			return "", errors.New("node is down")
		}
		node.balance -= amt
		node.sent = append(node.sent, a)
		return strings.Repeat("ab", 32), nil
	}
	return w
}

func get(t *testing.T, w *welcomeAPI) map[string]interface{} {
	rec := httptest.NewRecorder()
	w.handle(rec, httptest.NewRequest("GET", "/api/welcome", nil))
	if rec.Header().Get("Access-Control-Allow-Origin") != "*" {
		t.Fatal("the phone apps need the CORS header")
	}
	var out map[string]interface{}
	json.Unmarshal(rec.Body.Bytes(), &out)
	return out
}

func solve(challenge, addr string, bits int) string {
	for n := 0; ; n++ {
		if leadingZeroBits(welcomeHash(challenge, addr, strconv.Itoa(n))) >= bits {
			return strconv.Itoa(n)
		}
	}
}

func post(t *testing.T, w *welcomeAPI, ip, addr, challenge, nonce string) (int, string) {
	body, _ := json.Marshal(map[string]string{"address": addr, "challenge": challenge, "nonce": nonce})
	req := httptest.NewRequest("POST", "/api/welcome", strings.NewReader(string(body)))
	req.RemoteAddr = "127.0.0.1:5555"
	req.Header.Set("X-Forwarded-For", ip)
	rec := httptest.NewRecorder()
	w.handle(rec, req)
	return rec.Code, rec.Body.String()
}

func claimOnce(t *testing.T, w *welcomeAPI, ip, addr string) (int, string) {
	c := get(t, w)["challenge"].(string)
	return post(t, w, ip, addr, c, solve(c, addr, w.bits))
}

func TestWelcomeClaims(t *testing.T) {
	clock := time.Unix(1_800_000_000, 0)
	node := &fakeNode{balance: 1000}
	w := testWelcome(t, node, &clock)

	st := get(t, w)
	if st["enabled"] != true || st["available"] != true || st["amount"] != 25.0 || st["bits"] != 8.0 {
		t.Fatalf("status %v", st)
	}

	// A good claim pays once.
	c := st["challenge"].(string)
	n := solve(c, "firc1qalicepppppppppppppppppp", 8)
	if code, body := post(t, w, "1.1.1.1", "firc1qalicepppppppppppppppppp", c, n); code != 200 || !strings.Contains(body, `"amount":25`) {
		t.Fatalf("claim: %d %s", code, body)
	}
	// The same challenge can't be used twice, and the same wallet can't claim twice.
	if code, body := post(t, w, "1.1.1.1", "firc1qbobpppppppppppppppppp", c, solve(c, "firc1qbobpppppppppppppppppp", 8)); code != 400 || !strings.Contains(body, "already used") {
		t.Fatalf("reused challenge: %d %s", code, body)
	}
	if code, body := claimOnce(t, w, "2.2.2.2", "firc1qalicepppppppppppppppppp"); code != 409 {
		t.Fatalf("second claim for one wallet: %d %s", code, body)
	}

	// Wrong work, a faked challenge, a stale one, and a bad address are refused.
	c = get(t, w)["challenge"].(string)
	if code, _ := post(t, w, "3.3.3.3", "firc1qcarolpppppppppppppppppp", c, "0"); code != 400 && leadingZeroBits(welcomeHash(c, "firc1qcarolpppppppppppppppppp", "0")) < 8 {
		t.Fatalf("bad proof of work accepted")
	}
	faked := strings.Split(c, ".")
	faked[2] = strings.Repeat("0", 32)
	if code, body := post(t, w, "3.3.3.3", "firc1qcarolpppppppppppppppppp", strings.Join(faked, "."), "1"); code != 400 || !strings.Contains(body, "isn't from this server") {
		t.Fatalf("faked challenge: %d %s", code, body)
	}
	old := get(t, w)["challenge"].(string)
	clock = clock.Add(16 * time.Minute)
	if code, body := post(t, w, "3.3.3.3", "firc1qcarolpppppppppppppppppp", old, solve(old, "firc1qcarolpppppppppppppppppp", 8)); code != 400 || !strings.Contains(body, "too old") {
		t.Fatalf("stale challenge: %d %s", code, body)
	}
	if code, body := claimOnce(t, w, "3.3.3.3", "hello"); code != 400 || !strings.Contains(body, "isn't a FierCoin address") {
		t.Fatalf("bad address: %d %s", code, body)
	}

	// Three claims per internet connection per day; a new day allows more.
	for _, a := range []string{"firc1qd1pppppppppppppppppp", "firc1qd2pppppppppppppppppp"} {
		if code, body := claimOnce(t, w, "1.1.1.1", a); code != 200 {
			t.Fatalf("claim %s: %d %s", a, code, body)
		}
	}
	if code, body := claimOnce(t, w, "1.1.1.1", "firc1qd3pppppppppppppppppp"); code != 429 {
		t.Fatalf("fourth claim from one connection: %d %s", code, body)
	}
	clock = clock.Add(25 * time.Hour)
	if code, body := claimOnce(t, w, "1.1.1.1", "firc1qd3pppppppppppppppppp"); code != 200 {
		t.Fatalf("next day: %d %s", code, body)
	}

	// An empty pot says so, and the node failing doesn't record a claim.
	node.balance = 10
	if get(t, w)["available"] != false {
		t.Fatal("status should say the pot is empty")
	}
	if code, body := claimOnce(t, w, "4.4.4.4", "firc1qepppppppppppppppppp"); code != 503 || !strings.Contains(body, "run out") {
		t.Fatalf("empty pot: %d %s", code, body)
	}
	node.balance, node.fail = 1000, true
	if code, _ := claimOnce(t, w, "4.4.4.4", "firc1qepppppppppppppppppp"); code != 500 {
		t.Fatalf("node failure: %d", code)
	}
	node.fail = false
	if code, body := claimOnce(t, w, "4.4.4.4", "firc1qepppppppppppppppppp"); code != 200 {
		t.Fatalf("retry after a node failure: %d %s", code, body)
	}

	// Claims survive a restart.
	again := newWelcomeAPI(25, 8, w.file)
	if _, ok := again.claims["firc1qalicepppppppppppppppppp"]; !ok || len(again.claims) != 5 {
		t.Fatalf("claims after restart: %v", again.claims)
	}
	if want := []string{"firc1qalicepppppppppppppppppp", "firc1qd1pppppppppppppppppp", "firc1qd2pppppppppppppppppp", "firc1qd3pppppppppppppppppp", "firc1qepppppppppppppppppp"}; strings.Join(node.sent, ",") != strings.Join(want, ",") {
		t.Fatalf("paid %v", node.sent)
	}
}

func TestWelcomeDailyTotal(t *testing.T) {
	clock := time.Unix(1_800_000_000, 0)
	w := testWelcome(t, &fakeNode{balance: 1e6}, &clock)
	w.perDay = 2
	for i, want := range []int{200, 200, 503} {
		if code, body := claimOnce(t, w, strconv.Itoa(i)+".0.0.1", "firc1qxpppppppppppppppppp"+strconv.Itoa(i)); code != want {
			t.Fatalf("claim %d: %d %s", i, code, body)
		}
	}
}

func TestClientIP(t *testing.T) {
	r := httptest.NewRequest("GET", "/", nil)
	r.RemoteAddr = "127.0.0.1:1234"
	r.Header.Set("X-Forwarded-For", "6.6.6.6, 5.6.7.8") // the visitor wrote the first one; Caddy added the last
	if got := clientIP(r); got != "5.6.7.8" {
		t.Fatalf("behind Caddy: %s", got)
	}
	r.RemoteAddr = "9.9.9.9:1234" // not through Caddy: the header can't be trusted
	if got := clientIP(r); got != "9.9.9.9" {
		t.Fatalf("direct: %s", got)
	}
}

func TestWelcomeOff(t *testing.T) {
	rec := httptest.NewRecorder()
	welcomeOff(rec, httptest.NewRequest("GET", "/api/welcome", nil))
	if !strings.Contains(rec.Body.String(), `"enabled":false`) || rec.Header().Get("Access-Control-Allow-Origin") != "*" {
		t.Fatalf("off: %s", rec.Body.String())
	}
	rec = httptest.NewRecorder()
	welcomeOff(rec, httptest.NewRequest("OPTIONS", "/api/welcome", nil))
	if rec.Code != http.StatusNoContent {
		t.Fatalf("preflight: %d", rec.Code)
	}
}
