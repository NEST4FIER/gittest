#!/bin/bash
# Does the new app's node join the real FierCoin network and sync the real chain?
#
#   ./live.sh NEW.apk [PUBLISHED.apk]
#
# Needs the internet. The node runs the way a phone runs it: the app's own options and seed nodes
# (read from NodeService.java and Node.java), on Android's own system files with QEMU. Here it takes
# no incoming connections (-listen=0) and it never mines. It must connect to the nodes that run
# today, sync past block 5,500, have the pinned blocks 5,000 and 5,500, refuse two fake block
# headers, and make the app's wallet with a firc1 address. Syncing takes a while on emulation:
# it waits up to 45 minutes (LIVE_WAIT=<minutes> changes that).
#
# With the PUBLISHED app too, it then tries what an update meets on a phone that is in use: the
# published app's node syncs the real chain and makes the wallet, and the new app's node takes over
# that folder. The new node gets no connection here, so all it shows comes from the old app's data.
# It does this twice: after the old node was turned off, and after it was cut off while running,
# as Android does when somebody updates without turning FierCoin off first. (upgrade.sh can't cover
# this: the pinned blocks, which the node checks when it starts, exist only on the real chain.)
NEW=$(realpath "${1:?usage: live.sh NEW.apk [PUBLISHED.apk]}") || exit 2
OLD=${2:+$(realpath "$2")} || exit 2
cd "$(dirname "$0")" && . ./env.sh
need python3 unzip; need_phone_files
T=$WORK/live
rm -rf "$T"; mkdir -p "$T"
unpack_node "$NEW" "$T/app" || { echo "Could not take the node out of $NEW"; exit 2; }
mapfile -t SEEDS < <(grep "String\[\] SEEDS" "$APP_SRC/Node.java" | grep -o '"[^"]*"' | tr -d '"')
PIN5000=d2b5156481532e868d93fa64484e5ac59d976b5cd1926fe06cee0545d0b85835
PIN5500=5fb10ac74ec498359b2bec2dbc7870ea4b22e65b8a69ecb88a5085131ea4a86f
DATA=$T/data
l() { "$CLI" -datadir="$DATA" -rpcport=29895 -rpcuser=fier -rpcpassword="$RPCPASS" "$@"; }
lw() { l -rpcwallet=phone "$@"; }
# live_node <folder with the node> <options...>: starts a node on $DATA with the app's own options.
live_node() { local d=$1; shift; start_phone "$d" "$DATA" -rpcport=29895 -rpcpassword="$RPCPASS" -listen=0 "$@"; wait_rpc l; }
ONLINE=("${SEEDS[@]/#/-addnode=}")   # the app's own seed nodes
OFFLINE=(-connect=0 -dnsseed=0)      # no connections at all
# sync_chain: waits until the node on $DATA has the whole chain. Sets n (its newest block) and peers.
sync_chain() {
  local i; n=0; peers=0
  for i in $(seq 1 $((${LIVE_WAIT:-45} * 12))); do
    n=$(l getblockcount) || { fail "the node stopped answering"; tail -5 "$DATA/debug.log"; exit 1; }
    peers=$(l getconnectioncount)
    [ $((i % 6)) = 1 ] && echo "      blocks: $n, headers: $(json headers l getblockchaininfo), connected to: $peers"
    [ "$n" -gt 5500 ] && [ "$n" -ge "$(json headers l getblockchaininfo)" ] && break
    sleep 5
  done
  if [ "$n" -le 5500 ] && [ "$peers" = 0 ]; then
    fail "no FierCoin node could be reached from here (is the seed node ${SEEDS[0]} running?). This says nothing about the app."
    exit 1
  fi
}
trap 'l stop >/dev/null 2>&1; end_phones' EXIT

echo "node: $(phone_node "$T/app" -version 2>/dev/null | head -1)"
echo "the app's seed nodes: ${SEEDS[*]}"
live_node "$T/app" "${ONLINE[@]}" || { fail "the node did not start"; tail -5 "$DATA/output.txt"; exit 1; }
pass "the node started with the app's own options and seed nodes"
l createwallet phone false false "" false false true >/dev/null   # what the app does on its first start
ADDR=$(lw getnewaddress "" bech32)
case "$ADDR" in firc1*) pass "the app's wallet made an address ($ADDR)";; *) fail "unexpected address: $ADDR";; esac
is "not mining" "$(json generating l getgenerate)" false

sync_chain
[ "$n" -gt 5500 ] && pass "synced the real chain from the network (block $n)" || fail "connected to $peers node(s), but the chain did not sync (block $n)"
is "block 5,000 is the pinned one" "$(l getblockhash 5000)" $PIN5000
is "block 5,500 is the pinned one" "$(l getblockhash 5500)" $PIN5500
wait_is false json initialblockdownload l getblockchaininfo
is "the node no longer counts as syncing" "$(json initialblockdownload l getblockchaininfo)" false
echo "      newest block: $n, found $(date -u -d "@$(json time l getblockheader "$(l getbestblockhash)")" '+%Y-%m-%d %H:%M UTC')"
echo "      the nodes it talks to:"
l getpeerinfo | python3 -c 'import json, sys
for p in json.load(sys.stdin): print("        %s %s" % (p["addr"], p["subver"]))'
# Two fake block headers, mined locally for the home-node tests and never broadcast: a different
# block 1,000 (a pinned height) and a fork at 4,500 (below the last pin). Both must be refused.
out=$(l submitheader 000000204b1e35c16ee3f345d69e098a2ccc1d7e7c2b8b007af8c9b6aaddbdde6d6644ccbcdb4605d92e7f29b92e3a63a65a2cb3cd63e70100670e6f984c32ba6f47bef143c5136bffff0f1e3e420200 2>&1)
grep -q checkpoint-mismatch <<<"$out" && pass "a fake block 1,000 is refused (checkpoint-mismatch)" || fail "a fake block 1,000 was not refused: $out"
out=$(l submitheader 00000020125edcea67203dc0333c77aaef342d02c75838615e875cc6da4706c092c9a918659cf456f8f507a8c0f8c597daf8b254dfbb77697b970bcf905df52ca3ca818668c5136bffff0f1e49910300 2>&1)
grep -q bad-fork-prior-to-checkpoint <<<"$out" && pass "a fake fork at 4,500 is refused (bad-fork-prior-to-checkpoint)" || fail "a fake fork at 4,500 was not refused: $out"
is "the wallet sees the chain" "$(json blocks l getblockchaininfo)" "$(l getblockcount)"
stop_node "$DATA/debug.log" l

if [ -n "$OLD" ]; then
  echo; echo "== The update, on a phone that already has the real chain =="
  DATA=$T/phone-turned-off
  unpack_node "$OLD" "$T/old-app" || { echo "Could not take the node out of $OLD"; exit 2; }
  echo "published app's node: $(phone_node "$T/old-app" -version 2>/dev/null | head -1)"
  live_node "$T/old-app" "${ONLINE[@]}" || { fail "the published app's node did not start"; tail -5 "$DATA/output.txt"; exit 1; }
  l createwallet phone false false "" false false true >/dev/null
  ADDR=$(lw getnewaddress "" bech32); SEED=$(json hdseedid lw getwalletinfo)
  sync_chain
  [ "$n" -gt 5500 ] && pass "the published app's node synced the real chain (block $n)" || fail "the published app's node did not sync the real chain (block $n)"
  l setnetworkactive false >/dev/null; sleep 2   # no new block can arrive from here on
  H=$(l getblockcount); BEST=$(l getbestblockhash)
  stop_node "$DATA/debug.log" l                  # as More > Settings > Turn FierCoin off does
  cp -a "$DATA" "$T/phone-running"

  # taken_over <how the old node ended>: the new app's node starts on the old one's data.
  taken_over() {
    live_node "$T/app" "${OFFLINE[@]}" || { fail "$1: the new node did not start on the published app's data"; tail -5 "$DATA/output.txt" "$DATA/debug.log"; exit 1; }
    pass "$1: the new node starts on the published app's data, pinned blocks and all"
    is "$1: it has the same newest block" "$(l getblockcount) $(l getbestblockhash)" "$H $BEST"
    is "$1: block 5,500 is the pinned one" "$(l getblockhash 5500)" $PIN5500
    is "$1: the wallet 'phone' opened by itself" "$(l listwallets | tr -d ' \n[]')" '"phone"'
    is "$1: same wallet seed" "$(json hdseedid lw getwalletinfo)" "$SEED"
    is "$1: the published app's address is still the wallet's own" "$(json ismine lw getaddressinfo "$ADDR")" true
    stop_node "$DATA/debug.log" l
  }
  taken_over "turned off, then updated"

  DATA=$T/phone-running
  live_node "$T/old-app" "${OFFLINE[@]}" || { fail "the published app's node did not start again"; tail -5 "$DATA/output.txt"; exit 1; }
  ADDR=$(lw getnewaddress "" bech32)             # the wallet's last change, right before the cut
  kill -9 "${PHONE_PIDS[-1]}"; wait "${PHONE_PIDS[-1]}" 2>/dev/null
  taken_over "updated while running"
fi

finish live-network
