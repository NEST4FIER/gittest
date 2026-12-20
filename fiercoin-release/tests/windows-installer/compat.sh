#!/bin/bash
# Does a new Windows wallet work with the nodes and wallets people already have?
#
#   ./compat.sh NEW-INSTALLER.exe
#
# The Windows node from the installer runs with Wine, next to a released Linux node ($NODE in
# env.sh: the signed 0.21.4.3 release by default, the version the server and home nodes ran
# before 0.21.4.4). The Linux node must be an older version than the new wallet: the test stops
# at once otherwise.
#   Part 1, on a private test network ("regtest"): the Linux node mines a chain, the Windows node
#     syncs it, coins go both ways, and the Linux node accepts a block the Windows node mined.
#   Part 2: each node opens a copy of the other one's wallet file and sees the same coins.
#   Part 3, with the real network's settings but no outside connection: the two nodes connect,
#     agree on the first block and stay connected.
NEW=$(realpath -e -- "${1:?usage: compat.sh NEW-INSTALLER.exe}") || exit 2
cd "$(dirname "$0")" && . ./env.sh || exit 2
need wine winepath 7z
need_linux NODE CLI
T=${WORK:?}/compat
WIN=$T/programs
export WINEPREFIX=$T/wine
unset DISPLAY
fresh_dir "$T"; mkdir -p "$T/A" "$T/W" "$T/MA" "$T/MW"
7z x -y "-o$WIN" "$NEW" >/dev/null || { echo "7z could not unpack $NEW"; exit 2; }
wine wineboot -i >/dev/null 2>&1

a()  { "$CLI" -regtest -datadir="$T/A" -rpcport=29811 "$@"; }
w()  { "$CLI" -regtest -datadir="$T/W" -rpcport=29821 "$@"; }
ma() { "$CLI" -datadir="$T/MA" -rpcport=29831 "$@"; }
mw() { "$CLI" -datadir="$T/MW" -rpcport=29841 "$@"; }
# Every node listens on 127.0.0.1 only, on its own ports. The "=onion" port is set too: without it
# a node also takes its network's default port + 1.
start_a() { "$NODE" -regtest -datadir="$T/A" -pid="$T/A.pid" -port=29810 -rpcport=29811 -bind=127.0.0.1 \
              -bind=127.0.0.1:29812=onion -listen=1 -dnsseed=0 -upnp=0 -fallbackfee=0.0001 -daemon >/dev/null; wait_rpc a; }
start_w() { (cd "$T/W" && nohup wine "$WIN/daemon/fiercoind.exe" -regtest "-datadir=$(winepath -w "$T/W")" -port=29820 \
              -rpcport=29821 -bind=127.0.0.1 -bind=127.0.0.1:29822=onion -connect=127.0.0.1:29810 -dnsseed=0 -upnp=0 \
              -fallbackfee=0.0001 -printtoconsole=0 >"$T/W.out" 2>&1 &); wait_rpc w; }
waiting() { [ -n "$2" ] && "$1" getrawmempool | grep -c "\"$2\""; }   # 1 when node $1 holds the unconfirmed payment $2
# peer_id <cli function>: the number the node gave its connection. Its first connection is number 0;
# a connection that drops and comes back gets a new number.
peer_id() { "$@" getpeerinfo 2>/dev/null | sed -n 's/^ *"id": \([0-9]*\),.*/\1/p' | head -1; }
# At the end, or when the test stops early: stop every node. A Linux node that doesn't answer its
# fiercoin-cli is stopped through the process number in its pid file.
cleanup() {
  local c p
  for c in a w ma mw; do "$c" stop >/dev/null 2>&1; done
  sleep 3
  for p in "$T/A.pid" "$T/MA.pid"; do
    [ -s "$p" ] && grep -qaF -- "$T" "/proc/$(cat "$p")/cmdline" 2>/dev/null && kill "$(cat "$p")"
  done
  wineserver -k >/dev/null 2>&1
}
trap cleanup EXIT

echo "== The two programs =="
LTEXT=$("$NODE" --version | head -1)
WTEXT=$(wine "$WIN/daemon/fiercoind.exe" --version 2>/dev/null | head -1 | tr -d '\r')
echo "Linux node:   $LTEXT"
echo "Windows node: $WTEXT"
LNUM=$(vnum "$LTEXT"); WNUM=$(vnum "$WTEXT")
[ -n "$WNUM" ] || { fail "the Windows node from the installer did not say its version: is Wine working?"; exit 1; }
if older "$LNUM" "$WNUM"; then
  pass "the Linux node is an older version than the new wallet ($LNUM, the new one is $WNUM)"
else
  fail "the Linux node must be an older version than the new wallet ($WNUM), but it says '$LTEXT'"
  echo "Stopping the test here: the new wallet must be tested against a version people run today. Set NODE and CLI (README.md)."
  exit 1
fi

echo; echo "== Part 1: private test network =="
start_a || { fail "the Linux node did not answer (its log: $T/A/regtest/debug.log)"; exit 1; }
is "the Linux node that answers is that older version" "$(running_version a)" "$LNUM"
a createwallet a >/dev/null
AADDR=$(a getnewaddress)
a generatetoaddress 110 "$AADDR" >/dev/null
is "Linux node mined a chain" "$(a getblockcount)" 110
start_w || { fail "the Windows node did not start"; tail -5 "$T/W.out"; exit 1; }
is "the Windows node that answers is the new version" "$(running_version w)" "$WNUM"
wait_is 110 w getblockcount && pass "Windows node synced the chain from the Linux node (110 blocks)" || fail "Windows node did not sync: it is at block $(w getblockcount)"
is "both nodes have the same newest block" "$(w getbestblockhash)" "$(a getbestblockhash)"
is "the Windows node knows its peer is the Linux node (by the version it said in the handshake)" "$(peer_version w)" "$(running_version a)"
is "the Linux node knows its peer is the Windows node (by the version it said in the handshake)" "$(peer_version a)" "$(running_version w)"

w createwallet w >/dev/null
WADDR=$(w getnewaddress)
case "$WADDR" in rfirc1*) pass "Windows wallet made an address ($WADDR)";; *) fail "unexpected address format: $WADDR";; esac
TX1=$(a sendtoaddress "$WADDR" 10)
wait_is 1 waiting w "$TX1" \
  && pass "Windows node received the Linux wallet's payment (unconfirmed)" || fail "the payment did not reach the Windows node"
a generatetoaddress 1 "$AADDR" >/dev/null
wait_is 111 w getblockcount
is "Windows wallet balance after 1 confirmation" "$(w getbalance)" "10.00000000"

BACK=$(a getnewaddress)
TX2=$(w sendtoaddress "$BACK" 3)
wait_is 1 waiting a "$TX2" \
  && pass "Linux node received the Windows wallet's payment (unconfirmed)" || fail "the payment did not reach the Linux node"
# The Windows node mines the next block. The Linux node must accept it.
WBLOCK=$(w generatetoaddress 1 "$WADDR" | tr -d '[]" \n\r')
wait_is 112 a getblockcount
is "Linux node accepted the block the Windows node mined" "$(a getbestblockhash)" "$WBLOCK"
is "that block holds the Windows wallet's payment" "$(a gettransaction "$TX2" | grep -c '"confirmations": 1')" 1
is "Linux wallet received 3 FIRC back" "$(a getreceivedbyaddress "$BACK")" "3.00000000"
is "fiercoin-cli.exe (Windows) reads the block count" \
   "$(wine "$WIN/daemon/fiercoin-cli.exe" -regtest "-datadir=$(winepath -w "$T/W")" -rpcport=29821 getblockcount 2>/dev/null | tr -d '\r')" 112
ABAL=$(a getbalance); WBAL=$(w getbalance)

echo; echo "== Part 2: each node opens the other one's wallet file =="
stop_node "$T/W/regtest/debug.log" w; stop_node "$T/A/regtest/debug.log" a
mkdir -p "$T/W/regtest/wallets/from-linux" "$T/A/regtest/wallets/from-windows"
cp "$T/A/regtest/wallets/a/wallet.dat" "$T/W/regtest/wallets/from-linux/"
cp "$T/W/regtest/wallets/w/wallet.dat" "$T/A/regtest/wallets/from-windows/"
start_a || { fail "the Linux node did not answer again (its log: $T/A/regtest/debug.log)"; exit 1; }
start_w || { fail "the Windows node did not start again"; exit 1; }
w loadwallet from-linux >/dev/null 2>&1
a loadwallet from-windows >/dev/null 2>&1
is "Windows node opens the Linux node's wallet file and sees its coins" "$(w -rpcwallet=from-linux getbalance 2>&1)" "$ABAL"
is "Linux node opens the Windows node's wallet file and sees its coins" "$(a -rpcwallet=from-windows getbalance 2>&1)" "$WBAL"
is "the Linux wallet's address belongs to the copy on Windows" "$(w -rpcwallet=from-linux getaddressinfo "$AADDR" | grep -c '"ismine": true')" 1
is "the Windows wallet's address belongs to the copy on Linux" "$(a -rpcwallet=from-windows getaddressinfo "$WADDR" | grep -c '"ismine": true')" 1
stop_node "$T/W/regtest/debug.log" w; stop_node "$T/A/regtest/debug.log" a

echo; echo "== Part 3: the real network's settings, on this computer only =="
"$NODE" -datadir="$T/MA" -pid="$T/MA.pid" -port=29830 -rpcport=29831 -bind=127.0.0.1 -bind=127.0.0.1:29832=onion \
  -listen=1 -connect=0 -dnsseed=0 -upnp=0 -disablewallet -daemon >/dev/null
wait_rpc ma || { fail "the Linux node did not answer with the real network's settings (its log: $T/MA/debug.log)"; exit 1; }
(cd "$T/MW" && nohup wine "$WIN/daemon/fiercoind.exe" "-datadir=$(winepath -w "$T/MW")" -port=29840 -rpcport=29841 \
  -bind=127.0.0.1 -bind=127.0.0.1:29842=onion -connect=127.0.0.1:29830 -dnsseed=0 -upnp=0 -disablewallet \
  -printtoconsole=0 >"$T/MW.out" 2>&1 &)
wait_rpc mw || { fail "the Windows node did not start with the real network's settings"; tail -5 "$T/MW.out"; exit 1; }
GENESIS=71be9b5072981f23c2eeac18ffc20d99cabc31b82ff7cf23353c9ef6cae5a2b3
is "Linux node: first block (genesis)" "$(ma getblockhash 0)" $GENESIS
is "Windows node: first block (genesis)" "$(mw getblockhash 0)" $GENESIS
is "Windows node: chain name" "$(mw getblockchaininfo | grep '"chain"' | tr -d ' ,')" '"chain":"main"'
wait_is 1 mw getconnectioncount; wait_is 1 ma getconnectioncount
is "the two nodes are connected (Windows side)" "$(mw getconnectioncount)" 1
is "the two nodes are connected (Linux side)" "$(ma getconnectioncount)" 1
LV=$(running_version ma); WV=$(running_version mw)
wait_is "$LV" peer_version mw; wait_is "$WV" peer_version ma
is "the handshake finished on the Windows side (its peer said it runs the Linux node's version)" "$(peer_version mw)" "$LV"
is "the handshake finished on the Linux side (its peer said it runs the Windows node's version)" "$(peer_version ma)" "$WV"
sleep 5
# A dropped connection comes back by itself within a second, but with a new number.
is "nobody was dropped: the Windows side still uses its first connection" "$(peer_id mw)" 0
is "nobody was dropped: the Linux side still uses its first connection" "$(peer_id ma)" 0
stop_node "$T/MW/debug.log" mw; stop_node "$T/MA/debug.log" ma

finish compatibility
