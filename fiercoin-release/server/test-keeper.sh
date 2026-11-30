#!/bin/bash
# Tests fiercoin-keeper on a private test network (regtest): with no new block for a while
# it mines, at the lowest priority, into the welcome wallet; when a block comes in it stops;
# keeper.off keeps it off; it never stops mining that someone started by hand; and
# stopping the keeper stops the mining it started.
#
# Run: bash fiercoin-release/server/test-keeper.sh [folder with fiercoind and fiercoin-cli]
# (the server's libraries must be installed, as install.sh does).
set -euo pipefail
HERE=$(cd "$(dirname "$0")" && pwd)
BIN="${1:-$HERE/bin}"
KEEPER="$HERE/bin/fiercoin-keeper"
D=$(mktemp -d)

cli() { "$BIN/fiercoin-cli" -regtest -datadir="$D" "$@"; }
finish() {
  cli stop >/dev/null 2>&1 || true
  for _ in $(seq 1 30); do [ -e "$D/regtest/fiercoind.pid" ] || break; sleep 1; done
  rm -rf -- "$D"
}
trap finish EXIT
fail() {
  echo "FAIL: $*"
  exit 1
}
ok() { echo "ok - $*"; }
generating() { cli getgenerate | grep -q '"generating": true'; }
immature() { cli -rpcwallet=welcome getbalances | sed -nE 's/^ *"immature": ([0-9.]+),?$/\1/p' | head -1; }
once() { "$KEEPER" --once; }

"$BIN/fiercoind" -regtest -datadir="$D" -daemon -listen=0 -connect=0 -dnsseed=0 -fallbackfee=0.0001 >/dev/null
for _ in $(seq 1 60); do cli getblockcount >/dev/null 2>&1 && break; sleep 1; done
cli -named createwallet wallet_name=welcome >/dev/null
cli generatetoaddress 1 "$(cli -rpcwallet=welcome getnewaddress)" >/dev/null

export FIERCOIN_CLI="$BIN/fiercoin-cli" FIERCOIN_CLI_ARGS=-regtest FIERCOIN_DATA="$D" FIERCOIN_KEEPER_IDLE=3

out=$(once)
if generating; then fail "it mined right away"; fi
[ -z "$out" ] || fail "it said: $out"
ok "a block just came in: no mining"

sleep 4
before=$(immature)
out=$(once)
generating || fail "not mining after the wait. It said: $out"
grep -q 'mining into the welcome wallet' <<<"$out" || fail "it said: $out"
ok "no new block for a while: $out"

pid=$(cat "$D/regtest/fiercoind.pid")
threads=$(ps -L -o comm=,ni=,cls= -p "$pid" | grep miner) || fail "no miner thread"
grep -Eq '( IDL| 19 +TS)$' <<<"$threads" || fail "the miner's priority: $threads"
ok "the miner thread has the lowest priority: $threads"

h=$(cli getblockcount)
for _ in $(seq 1 60); do [ "$(cli getblockcount)" -gt "$h" ] && break; sleep 1; done
[ "$(cli getblockcount)" -gt "$h" ] || fail "no block was mined"
out=$(once)
if generating; then fail "still mining after a new block"; fi
grep -q 'A new block came in: stopped mining' <<<"$out" || fail "it said: $out"
ok "$out"
after=$(immature)
awk -v a="$after" -v b="$before" 'BEGIN { exit !(a > b) }' || fail "the welcome wallet got nothing ($before -> $after)"
ok "the mined coins went to the welcome wallet ($before -> $after FIRC, maturing)"

touch "$D/keeper.off"
sleep 4
once >/dev/null
if generating; then fail "it mined with keeper.off there"; fi
rm -f "$D/keeper.off"
ok "keeper.off keeps it from mining"

cli setgenerate true 1 "$(cli -rpcwallet=welcome getnewaddress)" >/dev/null
sleep 2
once >/dev/null
generating || fail "it stopped mining that was started by hand"
cli setgenerate false >/dev/null
ok "mining started by hand is left alone"

sleep 4
FIERCOIN_KEEPER_EVERY=600 "$KEEPER" >"$D/keeper.log" &
k=$!
for _ in $(seq 1 40); do generating && break; sleep 0.5; done
generating || fail "the keeper service didn't start mining: $(cat "$D/keeper.log")"
kill -TERM "$k"
wait "$k" || true
if generating; then fail "still mining after the keeper was stopped"; fi
grep -q 'Keeper stopped: stopped mining' "$D/keeper.log" || fail "it said: $(cat "$D/keeper.log")"
ok "stopping the keeper stops its mining"

echo "All keeper tests passed."
