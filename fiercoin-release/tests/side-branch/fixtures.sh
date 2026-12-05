#!/bin/bash
# Builds the data dirs the tests start from, with the 0.21.4.1 node ($OLD), out of a copy of the real
# chain. REPLICA must be a data dir holding the real chain to block 5001 or further, with no node
# running on it: a synced node's data dir, or one made with replica.py (see README.md).
#   R       the whole chain (the honest node in outbound.sh)
#   VB      honest blocks 0..4989          S-4988  honest blocks 0..4988
#   N       honest blocks 0..5000
#   Vnopin  VB + the 10 fake blocks 4990..4999 (more work than honest 0..5000), no checkpoint header
#   Vstuck  Vnopin + honest headers 4990..5000: the state 0.21.4.1 stays stuck in
# Also writes the honest headers and blocks 4500..5000 as hex, and the hashes the tests check for.
set -eu
BUILDING_FIXTURES=1
. "$(dirname "$0")/env.sh"
: "${REPLICA:?set REPLICA to a data dir holding the real chain to block 5001 or further}"
rm -rf "$T"; mkdir -p "$T"
cp -a "$REPLICA" "$T/R"
rm -rf "$T/R/wallets" "$T/R/wallet.dat" "$T/R/fiercoind.pid" "$T/R/.cookie" "$T/R/.lock" "$T/R/peers.dat"
node R "$OLD" 29790 -connect=0 -listen=1 -bind=127.0.0.1 -port=29791
c R 29790 getblockchaininfo >/dev/null       # leaves initial download for good before the chain is cut below
[ "$(c R 29790 getblockcount)" -ge 5001 ] || { echo "REPLICA must reach block 5001"; exit 1; }
for h in 4988 4989 4990 5000 5001; do echo "H$h=$(c R 29790 getblockhash $h)"; done > "$T/hashes"
. "$T/hashes"
[ "$H5000" = d2b5156481532e868d93fa64484e5ac59d976b5cd1926fe06cee0545d0b85835 ] || { echo "REPLICA is not the real chain"; exit 1; }
echo "honest headers and blocks 4500..5000"
for h in $(seq 4500 5000); do c R 29790 getblockheader "$(c R 29790 getblockhash $h)" false; done > "$HHDR"
for h in $(seq 4500 5000); do c R 29790 getblock "$(c R 29790 getblockhash $h)" 0; done > "$HBLK"
cut_sync() { # cut_sync <name> <hash R leaves out> <tip hash>: a new node synced from R, cut below that block
  local name=$1 cut=$2 tip=$3
  c R 29790 invalidateblock "$cut"
  node "$name" "$OLD" 29792 -connect=127.0.0.1:29791 -listen=0 -minimumchainwork=0
  waittip "$name" 29792 "$tip" 300
  stopnode "$name" 29792
  c R 29790 reconsiderblock "$cut"
}
echo "VB, S-4988, N"
cut_sync VB "$H4990" "$H4989"
cut_sync S-4988 "$H4989" "$H4988"
cut_sync N "$H5001" "$H5000"
stopnode R 29790
echo "Vnopin: VB plus the fake blocks"
cp -a "$T/VB" "$T/Vnopin"; rm -f "$T/Vnopin/.cookie" "$T/Vnopin/.lock"
node Vnopin "$OLD" 29792 -connect=0 -listen=0
while read -r hex; do r=$(c Vnopin 29792 submitblock "$hex"); [ -z "$r" ] || echo "submitblock: $r"; done < "$FAKE"
c Vnopin 29792 getbestblockhash > "$T/fake4999"
stopnode Vnopin 29792
echo "Vstuck: Vnopin plus the honest headers 4990..5000"
cp -a "$T/Vnopin" "$T/Vstuck"; rm -f "$T/Vstuck/.cookie" "$T/Vstuck/.lock"
node Vstuck "$OLD" 29792 -connect=0 -listen=0
sed -n '491,501p' "$HHDR" | while read -r h; do r=$(c Vstuck 29792 submitheader "$h" 2>&1); [ -z "$r" ] || echo "submitheader: $r"; done
[ "$(c Vstuck 29792 getbestblockhash)" = "$(cat "$T/fake4999")" ] || { echo "Vstuck: 0.21.4.1 should stay on the fake branch"; exit 1; }
stopnode Vstuck 29792
echo "fixtures done in $T"
