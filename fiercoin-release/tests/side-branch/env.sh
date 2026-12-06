# FierCoin side-branch tests: shared helpers, sourced by every script in this folder.
#
# Set these first (see README.md):
#   NEW   the fiercoind under test (0.21.4.2 or later)
#   OLD   a FierCoin 0.21.4.1 fiercoind: it plays the attacker and the honest nodes, and the controls
#   CLI   a fiercoin-cli
#   WORK  a folder for the fixtures and the test data dirs (default: ~/fiercoin-side-branch)
# The nodes use the ports 29700-29799 on 127.0.0.1 (outbound.sh also 11.22.33.44:29333).
HERE=$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd)
WORK=${WORK:-$HOME/fiercoin-side-branch}
T=$WORK/t
: "${NEW:?set NEW to the fiercoind under test}" "${OLD:?set OLD to a FierCoin 0.21.4.1 fiercoind}" "${CLI:?set CLI to a fiercoin-cli}"
FAKE=$HERE/fake-4990-4999.hex                   # 10 fake blocks 4990..4999 with more work than honest 0..5000
HHDR=$WORK/honest-headers-4500-5000.hex         # line n = honest header at height 4499+n (made by fixtures.sh)
HBLK=$WORK/honest-blocks-4500-5000.hex          # line n = honest block at height 4499+n (made by fixtures.sh)
COMMON="-server -disablewallet -dnsseed=0 -maxtipage=315360000 -printtoconsole=0 -listenonion=0 -upnp=0"
node() { local n=$1 b=$2 r=$3; shift 3; mkdir -p "$T/$n"; rm -f "$T/$n/fiercoind.pid"; $b -datadir="$T/$n" -rpcport=$r $COMMON -daemon "$@" || return 1; for _ in $(seq 1 240); do $CLI -datadir="$T/$n" -rpcport=$r getblockcount >/dev/null 2>&1 && return 0; sleep 0.5; done; echo "node $n did not start"; return 1; }
c() { local n=$1 r=$2; shift 2; $CLI -datadir="$T/$n" -rpcport=$r "$@"; }
stopnode() { local n=$1 r=$2; c $n $r stop >/dev/null 2>&1; for _ in $(seq 1 240); do [ -f "$T/$n/fiercoind.pid" ] || return 0; sleep 0.5; done; echo "node $n did not stop"; return 1; }
waittip() { local n=$1 r=$2 h=$3 s=${4:-120}; for _ in $(seq 1 $((s*2))); do [ "$(c $n $r getbestblockhash 2>/dev/null)" = "$h" ] && return 0; sleep 0.5; done; echo "timeout waiting for $n tip $h (have $(c $n $r getblockcount 2>/dev/null))"; return 1; }
waitcount() { local n=$1 r=$2 h=$3 s=${4:-120}; for _ in $(seq 1 $((s*2))); do [ "$(c $n $r getblockcount 2>/dev/null)" = "$h" ] && return 0; sleep 0.5; done; echo "timeout waiting for $n height $h (have $(c $n $r getblockcount 2>/dev/null))"; return 1; }
summary() { local n=$1 r=$2 tag=$3; c $n $r getblockchaininfo | python3 -I -c "import json,sys; d=json.load(sys.stdin); print('== %s: blocks=%s headers=%s best=%s ibd=%s warnings=%r' % (sys.argv[1], d['blocks'], d['headers'], d['bestblockhash'][:16], d['initialblockdownload'], d['warnings']))" "$tag"; c $n $r getchaintips | python3 -I -c "import json,sys; [print('   tip h=%d %s branchlen=%d %s' % (t['height'], t['hash'][:16], t['branchlen'], t['status'])) for t in json.load(sys.stdin)]"; }
fresh() { rm -rf "$T/$2"; cp -a "$T/$1" "$T/$2"; rm -f "$T/$2/fiercoind.pid" "$T/$2/.cookie" "$T/$2/.lock"; }
hdrhash() { python3 -I -c "import sys,hashlib; h=bytes.fromhex(sys.argv[1][:160]); print(hashlib.sha256(hashlib.sha256(h).digest()).digest()[::-1].hex())" "$1"; }
status_of() { c $1 $2 getchaintips | python3 -I -c "import json,sys; print(' '.join('%d:%s' % (t['height'], t['status']) for t in json.load(sys.stdin) if t['hash']==sys.argv[1]) or 'none')" "$3"; }
field() { c $1 $2 getblockchaininfo | python3 -I -c "import json,sys; print(json.load(sys.stdin)[sys.argv[1]])" "$3"; }
# check <label> <command...>: prints PASS or FAIL and counts failures in $FAILS
FAILS=${FAILS:-0}
check() { local label=$1; shift; if "$@"; then echo "PASS  $label"; else echo "FAIL  $label"; FAILS=$((FAILS+1)); fi; }
if [ -z "${BUILDING_FIXTURES:-}" ]; then
  [ -f "$T/hashes" ] || { echo "No fixtures in $T: run fixtures.sh first (see README.md)."; exit 1; }
  . "$T/hashes"
  F4999=$(cat "$T/fake4999")
  F4990=$(hdrhash "$(sed -n '1p' "$FAKE")")
fi
