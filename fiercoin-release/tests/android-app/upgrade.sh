#!/bin/bash
# Is it safe to update the app on a phone that already uses it?
#
#   ./upgrade.sh PUBLISHED.apk NEW.apk
#
# On a phone, an update keeps the app's data folder (files/fiercoin) and only swaps the programs.
# This does the same on this computer: the PUBLISHED app's node makes the wallet "phone" the way
# the app does (and coins, on a private test network, in the same folder), then the NEW app's
# node starts on that same folder. Everything must still be there and usable. Last, the old node
# starts once more on the folder the new one used: that shows the update changed no file format.
OLD=$(realpath "${1:?usage: upgrade.sh PUBLISHED.apk NEW.apk}") && NEW=$(realpath "${2:?}") || exit 2
cd "$(dirname "$0")" && . ./env.sh
need python3 unzip; need_phone_files
T=$WORK/upgrade
DATA=$T/files/fiercoin   # where the app keeps its node's data
rm -rf "$T"; mkdir -p "$DATA"
unpack_node "$OLD" "$T/old-app" && unpack_node "$NEW" "$T/new-app" || { echo "Could not take the nodes out of the apps"; exit 2; }
m() { "$CLI" -datadir="$DATA" -rpcport=29891 -rpcuser=fier -rpcpassword="$RPCPASS" "$@"; }            # real network's settings
r() { "$CLI" -regtest -datadir="$DATA" -rpcport=29892 -rpcuser=fier -rpcpassword="$RPCPASS" "$@"; }  # private test network
mw() { m -rpcwallet=phone "$@"; }
rw() { r -rpcwallet=phone "$@"; }
# The app's own options. No connections here: a wallet doesn't need the network.
main_node() { start_phone "$T/$1" "$DATA" -rpcport=29891 -rpcpassword="$RPCPASS" -connect=0 -listen=0 -dnsseed=0; wait_rpc m; }
test_node() { start_phone "$T/$1" "$DATA" -regtest -rpcport=29892 -rpcpassword="$RPCPASS" -connect=0 -listen=0; wait_rpc r; }
trap 'm stop >/dev/null 2>&1; r stop >/dev/null 2>&1; end_phones' EXIT

echo "== The two programs =="
echo "published app's node: $(phone_node "$T/old-app" -version 2>/dev/null | head -1)"
echo "new app's node:       $(phone_node "$T/new-app" -version 2>/dev/null | head -1)"

echo; echo "== 1. The published app makes its wallet =="
main_node old-app || { fail "the published app's node did not start"; tail -5 "$DATA/output.txt"; exit 1; }
m createwallet phone false false "" false false true >/dev/null   # what the app does on its first start
ADDR=$(mw getnewaddress "" bech32)
case "$ADDR" in firc1*) pass "the published app made the wallet 'phone' with an address ($ADDR)";; *) fail "unexpected address: $ADDR";; esac
SEED=$(json hdseedid mw getwalletinfo)
stop_node "$DATA/debug.log" m
# Coins and a history, on a private test network, in the same data folder (its "regtest" folder).
test_node old-app || { fail "the published app's node did not start (private test network)"; exit 1; }
r createwallet phone false false "" false false true >/dev/null
RADDR=$(rw getnewaddress "" bech32)
rw generatetoaddress 101 "$RADDR" >/dev/null
TX1=$(rw sendtoaddress "$(rw getnewaddress "" bech32)" 1.25)
rw generatetoaddress 1 "$RADDR" >/dev/null
TIP=$(r getbestblockhash); BAL=$(json mine.trusted rw getbalances); TXS=$(json txcount rw getwalletinfo)
awk -v b="$BAL" 'BEGIN { exit !(b > 0) }' && pass "the published app's wallet has coins ($BAL FIRC) and a history ($TXS transactions)" \
  || fail "the published app's wallet has no coins: $BAL"
stop_node "$DATA/regtest/debug.log" r

echo; echo "== 2. The update: the new app's node on the same data =="
main_node new-app || { fail "the new node did not start on the published app's data"; tail -5 "$DATA/output.txt"; exit 1; }
is "the wallet 'phone' opened by itself" "$(m listwallets | tr -d ' \n[]')" '"phone"'
is "same wallet seed" "$(json hdseedid mw getwalletinfo)" "$SEED"
is "the old address is still the wallet's own" "$(json ismine mw getaddressinfo "$ADDR")" true
NADDR=$(mw getnewaddress "" bech32)
case "$NADDR" in firc1*) pass "the wallet makes new addresses ($NADDR)";; *) fail "unexpected address: $NADDR";; esac
is "not mining until asked (as before)" "$(json generating m getgenerate)" false
stop_node "$DATA/debug.log" m
test_node new-app || { fail "the new node did not start on the published app's test chain"; exit 1; }
is "the wallet opened by itself" "$(r listwallets | tr -d ' \n[]')" '"phone"'
is "same newest block" "$(r getbestblockhash)" "$TIP"
is "same coins" "$(json mine.trusted rw getbalances)" "$BAL"
is "same history" "$(json txcount rw getwalletinfo)" "$TXS"
is "the in-app explorer finds an old transaction" "$(json txid r getrawtransaction "$TX1" true)" "$TX1"
TX2=$(rw sendtoaddress "$(rw getnewaddress "" bech32)" 2.5)
rw generatetoaddress 1 "$RADDR" >/dev/null
is "the new version can spend the old wallet's coins (payment confirmed)" "$(json confirmations rw gettransaction "$TX2")" 1
H=$(r getblockcount)
rw setgenerate true 1 "$RADDR" >/dev/null
wait_ge $((H + 2)) r getblockcount && pass "the built-in miner mines into the old wallet" || fail "the built-in miner found no block"
rw setgenerate false >/dev/null
is "the miner stops when asked" "$(json generating r getgenerate)" false
TIP2=$(r getbestblockhash); BAL2=$(json mine.trusted rw getbalances)
stop_node "$DATA/regtest/debug.log" r
test_node new-app || { fail "the new node did not start a second time"; exit 1; }
is "after a restart: same newest block" "$(r getbestblockhash)" "$TIP2"
is "after a restart: same coins" "$(json mine.trusted rw getbalances)" "$BAL2"
stop_node "$DATA/regtest/debug.log" r

echo; echo "== 3. The published app's node on data the new one used (no file format changed) =="
test_node old-app || { fail "the published app's node did not start on data the new version used"; exit 1; }
is "it reads the chain the new version wrote (same newest block)" "$(r getbestblockhash)" "$TIP2"
is "it opens the wallet the new version used (same coins)" "$(json mine.trusted rw getbalances)" "$BAL2"
stop_node "$DATA/regtest/debug.log" r
main_node old-app || { fail "the published app's node did not start on the real network's data"; exit 1; }
is "and its real-network wallet (same seed)" "$(json hdseedid mw getwalletinfo)" "$SEED"
stop_node "$DATA/debug.log" m

finish upgrade
